"""MVP 2 tests: create voices from uploads, get, delete, validation. Mock engine, no model."""

from __future__ import annotations

import io

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app import audio
from app.config import Settings
from app.main import create_app
from app.store import VoiceStore

SR = 24000


class MockEngine:
    def __init__(self):
        self.prepared: list[str] = []

    def load(self) -> None:
        pass

    def prepare_voice(self, ref_wav_path: str):
        self.prepared.append(ref_wav_path)
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        t = np.arange(int(0.5 * SR)) / SR
        return 0.2 * np.sin(2 * np.pi * 220 * t), SR


def tone(seconds: float, freq: float = 180.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return 0.2 * np.sin(2 * np.pi * freq * t)


def wav_bytes(seconds: float) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, tone(seconds), SR, format="WAV", subtype="PCM_16")
    return buf.getvalue()


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", tts_model="mock", tts_device="cpu",
                        tts_dtype="float32", max_text_chars=50, max_upload_mb=1)
    engine = MockEngine()
    app = create_app(settings=settings, engine=engine, store=VoiceStore(settings.data_dir))
    with TestClient(app) as c:
        c.engine = engine
        c.data_dir = settings.data_dir
        yield c


def upload(client, audio_bytes: bytes, name: str = "my voice", filename: str = "clip.wav", **extra):
    data = {"name": name, **extra}
    return client.post("/v1/voices", data=data, files={"audio": (filename, audio_bytes, "application/octet-stream")})


def test_create_voice_from_wav(client):
    r = upload(client, wav_bytes(12), description="school girl", ref_text="Hello there.")
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "my voice"
    assert body["description"] == "school girl"
    assert body["ref_text"] == "Hello there."
    assert abs(body["duration_s"] - 12) < 0.1
    assert "ref_path" not in body
    assert (client.data_dir / "voices" / body["id"] / "reference.wav").exists()


def test_create_voice_from_mp3(client):
    mp3 = audio.encode(tone(12), SR, "mp3")
    r = upload(client, mp3, filename="clip.mp3")
    assert r.status_code == 201
    assert abs(r.json()["duration_s"] - 12) < 0.2


def test_ref_text_is_optional(client):
    r = upload(client, wav_bytes(12))
    assert r.status_code == 201
    assert r.json()["ref_text"] is None


def test_too_short_is_400_and_leaves_no_files(client):
    r = upload(client, wav_bytes(5))
    assert r.status_code == 400
    assert "10-30s" in r.json()["detail"]
    assert client.get("/v1/voices").json()["voices"] == []
    assert not any((client.data_dir / "voices").iterdir())


def test_too_long_is_400(client):
    # MP3 keeps the file under the 1 MB test limit, so the duration check is what rejects it.
    r = upload(client, audio.encode(tone(40), SR, "mp3"), filename="clip.mp3")
    assert r.status_code == 400


def test_undecodable_file_is_400(client):
    r = upload(client, b"this is not audio at all" * 100, filename="notes.txt")
    assert r.status_code == 400
    assert client.get("/v1/voices").json()["voices"] == []


def test_empty_file_is_400(client):
    r = upload(client, b"")
    assert r.status_code == 400


def test_duplicate_name_is_409(client):
    assert upload(client, wav_bytes(12)).status_code == 201
    r = upload(client, wav_bytes(12))
    assert r.status_code == 409
    assert len(client.get("/v1/voices").json()["voices"]) == 1


def test_upload_over_size_limit_is_413(client):
    big = wav_bytes(12) + b"\0" * (2 * 1024 * 1024)  # over the 1 MB test limit
    r = upload(client, big)
    assert r.status_code == 413
    assert client.get("/v1/voices").json()["voices"] == []


def test_name_is_required(client):
    r = client.post("/v1/voices", files={"audio": ("clip.wav", wav_bytes(12), "audio/wav")})
    assert r.status_code == 422


def test_get_voice(client):
    created = upload(client, wav_bytes(12)).json()
    r = client.get(f"/v1/voices/{created['id']}")
    assert r.status_code == 200
    assert r.json()["id"] == created["id"]


def test_get_unknown_voice_is_404(client):
    assert client.get("/v1/voices/nope").status_code == 404


def test_delete_voice_removes_metadata_files_and_cache(client):
    created = upload(client, wav_bytes(12)).json()
    vid = created["id"]
    # Use the voice once so its prompt is cached.
    assert client.post("/v1/tts", json={"voice_id": vid, "text": "Hi."}).status_code == 200

    r = client.delete(f"/v1/voices/{vid}")
    assert r.status_code == 204
    assert client.get(f"/v1/voices/{vid}").status_code == 404
    assert not (client.data_dir / "voices" / vid).exists()
    assert client.post("/v1/tts", json={"voice_id": vid, "text": "Hi."}).status_code == 404
    assert vid not in client.app.state.service._prompts


def test_delete_unknown_voice_is_404(client):
    assert client.delete("/v1/voices/nope").status_code == 404


def test_name_can_be_reused_after_delete(client):
    vid = upload(client, wav_bytes(12)).json()["id"]
    client.delete(f"/v1/voices/{vid}")
    assert upload(client, wav_bytes(12)).status_code == 201


def test_created_voice_can_be_used_for_tts(client):
    vid = upload(client, wav_bytes(12)).json()["id"]
    r = client.post("/v1/tts", json={"voice_id": vid, "text": "Hello there.", "format": "wav"})
    assert r.status_code == 200
    assert r.content[:4] == b"RIFF"
