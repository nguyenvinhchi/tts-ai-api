"""MVP 1 tests: API behaviour with a mock engine (no model download)."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app import audio
from app.config import Settings
from app.main import create_app
from app.store import DuplicateVoiceName, VoiceStore

SR = 24000


class MockEngine:
    def __init__(self):
        self.loaded = False
        self.prepared: list[str] = []

    def load(self) -> None:
        self.loaded = True

    def prepare_voice(self, ref_wav_path: str):
        self.prepared.append(ref_wav_path)
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        t = np.arange(int(0.5 * SR)) / SR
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
                        tts_dtype="float32", max_text_chars=50)
    store = VoiceStore(settings.data_dir)
    engine = MockEngine()
    app = create_app(settings=settings, engine=engine, store=store)
    voice = store.add("v1", "test voice", str(ref_wav), 12.0, "unit test")
    return app, engine, voice


def test_health_and_engine_loaded(setup):
    app, engine, _ = setup
    with TestClient(app) as client:
        assert engine.loaded
        body = client.get("/health").json()
        assert body["status"] == "ok"


def test_list_voices_hides_file_path(setup):
    app, _, _ = setup
    with TestClient(app) as client:
        voices = client.get("/v1/voices").json()["voices"]
        assert [v["name"] for v in voices] == ["test voice"]
        assert "ref_path" not in voices[0]


def test_tts_wav_download(setup):
    app, engine, voice = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": voice["id"], "text": "Hello there."})
        assert r.status_code == 200
        assert r.headers["content-type"] == "audio/wav"
        assert r.content[:4] == b"RIFF"
        assert len(engine.prepared) == 1


def test_tts_mp3_download(setup):
    app, _, voice = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": voice["id"], "text": "Hello there.", "format": "mp3"})
        assert r.status_code == 200
        assert r.headers["content-type"] == "audio/mpeg"
        assert len(r.content) > 100


def test_prompt_is_cached_per_voice(setup):
    app, engine, voice = setup
    with TestClient(app) as client:
        for _ in range(2):
            client.post("/v1/tts", json={"voice_id": voice["id"], "text": "Hi."})
        assert len(engine.prepared) == 1


def test_unknown_voice_is_404(setup):
    app, _, _ = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": "nope", "text": "Hi."})
        assert r.status_code == 404


def test_text_too_long_is_413(setup):
    app, _, voice = setup
    with TestClient(app) as client:
        r = client.post("/v1/tts", json={"voice_id": voice["id"], "text": "x" * 51})
        assert r.status_code == 413


def test_duplicate_voice_name_rejected(setup):
    _, _, _ = setup
    store = VoiceStore(setup[0].state.store.data_dir)
    with pytest.raises(DuplicateVoiceName):
        store.add("v2", "test voice", "x.wav", 12.0)


def test_reference_duration_limits():
    audio.check_reference_duration(12.0)
    with pytest.raises(audio.AudioError):
        audio.check_reference_duration(5.0)
    with pytest.raises(audio.AudioError):
        audio.check_reference_duration(45.0)
