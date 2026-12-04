"""MVP 4 tests: speech to text from a file (POST /v1/asr) and live (WS /v1/asr/stream). Mock engine, no model."""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.engines.asr_base import SAMPLE_RATE, Segment, Transcript, Word
from app.main import create_app
from app.store import VoiceStore

SR = SAMPLE_RATE


class MockASR:
    """Makes one 1-second segment per second of audio, with one word each. Silence gives no segments."""

    name = "mock-asr"

    def __init__(self):
        self.loaded = False
        self.calls: list[tuple[int, str | None, bool]] = []

    def load(self) -> None:
        self.loaded = True

    def transcribe(self, audio: np.ndarray, language, word_timestamps: bool) -> Transcript:
        if language == "xx":
            raise ValueError("unsupported language")
        self.calls.append((len(audio), language, word_timestamps))
        dur = len(audio) / SR
        lang = language or "en"
        if dur < 0.5:
            return Transcript(lang, [])
        segments, t = [], 0.0
        while t < dur - 1e-6:
            end = min(t + 1.0, dur)
            segments.append(Segment(round(t, 3), round(end, 3), f"segment {int(t)}",
                                    (Word(round(t, 3), round(end, 3), f"word{int(t)}"),)))
            t = end
        return Transcript(lang, segments)


def wav_bytes(seconds: float) -> bytes:
    t = np.arange(int(seconds * SR)) / SR
    buf = io.BytesIO()
    sf.write(buf, 0.2 * np.sin(2 * np.pi * 200 * t), SR, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def pcm_bytes(seconds: float) -> bytes:
    t = np.arange(int(seconds * SR)) / SR
    return (0.2 * np.sin(2 * np.pi * 200 * t) * 32767).astype("<i2").tobytes()


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", tts_model="mock", tts_device="cpu",
                        tts_dtype="float32", max_text_chars=50, max_upload_mb=1,
                        asr_stream_window_s=3.0)
    asr = MockASR()

    class _TTS:
        def load(self):
            pass

    app = create_app(settings=settings, engine=_TTS(), store=VoiceStore(settings.data_dir), asr_engine=asr)
    with TestClient(app) as c:
        c.asr = asr
        yield c


def upload(client, data: bytes, **form):
    return client.post("/v1/asr", files={"audio": ("clip.wav", data, "audio/wav")}, data=form)


# ---- file endpoint ----------------------------------------------------------

def test_file_transcript_has_monotonic_timestamps(client):
    r = upload(client, wav_bytes(3.0))
    assert r.status_code == 200
    body = r.json()
    assert body["duration_s"] == pytest.approx(3.0, abs=0.01)
    segs = body["segments"]
    assert [s["text"] for s in segs] == ["segment 0", "segment 1", "segment 2"]
    prev_end = 0.0
    for s in segs:
        assert s["start"] >= prev_end and s["end"] > s["start"]
        prev_end = s["end"]


def test_words_only_when_requested(client):
    assert upload(client, wav_bytes(2.0)).json()["segments"][0]["words"] == []
    words = upload(client, wav_bytes(2.0), word_timestamps="true").json()["segments"][0]["words"]
    assert words == [{"start": 0.0, "end": 1.0, "word": "word0"}]


def test_language_is_passed_to_engine(client):
    body = upload(client, wav_bytes(2.0), language="de").json()
    assert body["language"] == "de"
    assert client.asr.calls[-1][1] == "de"


def test_unsupported_language_is_422(client):
    assert upload(client, wav_bytes(2.0), language="xx").status_code == 422


def test_silence_or_tiny_audio_gives_no_segments(client):
    body = upload(client, wav_bytes(0.2)).json()
    assert body["segments"] == []


def test_empty_upload_is_400(client):
    assert upload(client, b"").status_code == 400


def test_not_audio_is_400(client):
    assert upload(client, b"this is not audio" * 10).status_code == 400


def test_upload_too_big_is_413(client):
    assert upload(client, b"0" * (2 * 1024 * 1024)).status_code == 413


def test_model_loads_once_on_first_request(client):
    assert client.get("/health").json()["asr_loaded"] is False
    upload(client, wav_bytes(1.0))
    upload(client, wav_bytes(1.0))
    body = client.get("/health").json()
    assert body["asr_loaded"] is True and body["asr_engine"] == "mock-asr"


# ---- WebSocket --------------------------------------------------------------

def collect_stream(client, chunks: list[bytes], query: str = "") -> list[dict]:
    events: list[dict] = []
    with client.websocket_connect(f"/v1/asr/stream{query}") as ws:
        for c in chunks:
            ws.send_bytes(c)
        ws.send_text(json.dumps({"type": "end"}))
        try:
            while True:
                events.append(ws.receive_json())
        except WebSocketDisconnect:
            pass
    return events


def test_stream_finals_cover_the_audio_in_order(client):
    pcm = pcm_bytes(10.0)
    step = int(0.5 * SR) * 2  # 0.5 s chunks
    chunks = [pcm[i:i + step] for i in range(0, len(pcm), step)]
    events = collect_stream(client, chunks)
    finals = [e for e in events if e["type"] == "final"]
    assert events and all(e["type"] in ("partial", "final") for e in events)
    assert len(finals) == 10
    assert finals[0]["start"] == 0.0
    for a, b in zip(finals, finals[1:]):
        assert a["end"] == pytest.approx(b["start"], abs=1e-6)  # contiguous: no gaps, no repeats
    assert finals[-1]["end"] == pytest.approx(10.0, abs=0.01)
    assert any(e["type"] == "partial" for e in events)  # partials were shown before they became final
    assert finals[0]["words"] == []  # word_timestamps not requested


def test_stream_words_when_requested(client):
    events = collect_stream(client, [pcm_bytes(4.0)], query="?word_timestamps=true")
    finals = [e for e in events if e["type"] == "final"]
    assert finals[0]["words"] == [{"start": 0.0, "end": 1.0, "word": "word0"}]


def test_stream_bad_control_message_gets_error(client):
    with client.websocket_connect("/v1/asr/stream") as ws:
        ws.send_text("hello")
        event = ws.receive_json()
        assert event["type"] == "error"


def test_stream_odd_byte_frame_gets_error(client):
    with client.websocket_connect("/v1/asr/stream") as ws:
        ws.send_bytes(b"\x01\x02\x03")
        event = ws.receive_json()
        assert event["type"] == "error" and "odd" in event["message"]
