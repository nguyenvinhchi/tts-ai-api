"""MVP 3 tests: streaming output (stream=true), sentence splitting, stream lifecycle. Mock engine, no model."""

from __future__ import annotations

import asyncio
import struct

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.service import TTSService
from app.store import VoiceStore
from app.textsplit import split_sentences

SR = 24000
SENTENCE_S = 0.5  # every mock sentence is this long


class RecordingEngine:
    """Mock engine that records each synthesize call, so tests can see generation order."""

    def __init__(self):
        self.calls: list[str] = []

    def load(self) -> None:
        pass

    def prepare_voice(self, ref_wav_path: str):
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        self.calls.append(text)
        t = np.arange(int(SENTENCE_S * SR)) / SR
        return 0.2 * np.sin(2 * np.pi * 220 * t), SR


@pytest.fixture
def ref_wav(tmp_path):
    path = tmp_path / "ref.wav"
    t = np.arange(int(12 * SR)) / SR
    sf.write(path, 0.2 * np.sin(2 * np.pi * 180 * t), SR)
    return path


@pytest.fixture
def setup(tmp_path, ref_wav):
    settings = Settings(data_dir=tmp_path / "data", tts_model="mock", tts_device="cpu",
                        tts_dtype="float32", max_text_chars=200)
    store = VoiceStore(settings.data_dir)
    engine = RecordingEngine()
    app = create_app(settings=settings, engine=engine, store=store)
    voice = store.add("v1", "test voice", str(ref_wav), 12.0, "unit test")
    return app, engine, voice, store


TEXT = "First sentence here. Second one follows! And a third?"  # 3 sentences


# ---- splitting --------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Hello there. How are you?", ["Hello there.", "How are you?"]),
    ("One line\nTwo line", ["One line", "Two line"]),
    ("No punctuation at all", ["No punctuation at all"]),
    ("  spaced   out.   Next  ", ["spaced   out.", "Next"]),
    ("Wait... what?! Yes.", ["Wait...", "what?!", "Yes."]),
])
def test_split_sentences(text, expected):
    assert split_sentences(text) == expected


# ---- WAV stream over HTTP ---------------------------------------------------

def test_wav_stream_has_header_and_all_audio(setup):
    app, engine, voice, _ = setup
    with TestClient(app) as client:
        with client.stream("POST", "/v1/tts",
                           json={"voice_id": voice["id"], "text": TEXT, "stream": True}) as r:
            assert r.status_code == 200
            assert r.headers["content-type"] == "audio/wav"
            body = b"".join(r.iter_bytes())

    assert body[:4] == b"RIFF" and body[8:12] == b"WAVE"
    # Header says length unknown (0xFFFFFFFF), and the sample rate is correct.
    assert struct.unpack("<I", body[4:8])[0] == 0xFFFFFFFF
    assert struct.unpack("<I", body[24:28])[0] == SR
    pcm = body[44:]
    assert len(pcm) == 3 * int(SENTENCE_S * SR) * 2  # 3 sentences, 16-bit mono
    assert engine.calls == ["First sentence here.", "Second one follows!", "And a third?"]


def test_wav_stream_readable_by_soundfile(setup, tmp_path):
    app, _, voice, _ = setup
    with TestClient(app) as client:
        with client.stream("POST", "/v1/tts",
                           json={"voice_id": voice["id"], "text": TEXT, "stream": True}) as r:
            body = b"".join(r.iter_bytes())
    out = tmp_path / "streamed.wav"
    out.write_bytes(body)
    data, sr = sf.read(out)
    assert sr == SR
    assert len(data) == pytest.approx(3 * SENTENCE_S * SR, abs=2)


# ---- MP3 stream over HTTP ---------------------------------------------------

def test_mp3_stream(setup):
    app, engine, voice, _ = setup
    with TestClient(app) as client:
        with client.stream("POST", "/v1/tts",
                           json={"voice_id": voice["id"], "text": TEXT, "format": "mp3", "stream": True}) as r:
            assert r.status_code == 200
            assert r.headers["content-type"] == "audio/mpeg"
            body = b"".join(r.iter_bytes())
    assert len(body) > 500
    # MP3 starts with an ID3 tag or an MPEG frame sync word (0xFFEx).
    assert body[:3] == b"ID3" or (body[0] == 0xFF and body[1] & 0xE0 == 0xE0)
    assert len(engine.calls) == 3


# ---- validation happens before the stream starts ----------------------------

def test_stream_unknown_voice_is_404(setup):
    app, engine, _, _ = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": "nope", "text": "Hi.", "stream": True})
        assert r.status_code == 404
        assert engine.calls == []


def test_stream_text_too_long_is_413(setup):
    app, engine, voice, _ = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": voice["id"], "text": "x" * 201, "stream": True})
        assert r.status_code == 413
        assert engine.calls == []


# ---- service level: order, laziness, lock release ---------------------------

def _service(tmp_path, ref_wav):
    store = VoiceStore(tmp_path / "data")
    engine = RecordingEngine()
    store.add("v1", "test voice", str(ref_wav), 12.0)
    return TTSService(engine, store, max_text_chars=500), engine


def test_stream_yields_first_sentence_before_generating_the_rest(tmp_path, ref_wav):
    service, engine = _service(tmp_path, ref_wav)

    async def run():
        gen = service.stream("v1", TEXT)
        await gen.__anext__()
        generated_so_far = len(engine.calls)
        await gen.aclose()
        return generated_so_far

    assert asyncio.run(run()) == 1  # only the first sentence was generated when it was sent


def test_closing_stream_early_releases_the_lock(tmp_path, ref_wav):
    service, engine = _service(tmp_path, ref_wav)

    async def run():
        gen = service.stream("v1", TEXT)
        await gen.__anext__()
        await gen.aclose()  # client went away
        assert not service._lock.locked()
        # A normal request can now run without waiting.
        return await asyncio.wait_for(service.synthesize("v1", "Quick check."), timeout=5)

    samples, sr = asyncio.run(run())
    assert sr == SR and len(samples) > 0


def test_stream_unknown_voice_raises_before_lock(tmp_path, ref_wav):
    from app.service import VoiceNotFound

    service, _ = _service(tmp_path, ref_wav)

    async def run():
        with pytest.raises(VoiceNotFound):
            service.check("nope", "Hi.")
        assert not service._lock.locked()

    asyncio.run(run())
