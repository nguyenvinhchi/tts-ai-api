"""Batch speech tests (POST /v1/tts/batch): order, chunking, fallback, errors. Mock engines, no model."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import VoiceStore

SR = 24000


def clip_for(text: str) -> np.ndarray:
    """A tone whose length encodes the text length, so tests can check which text produced which file."""
    n = int(len(text) * 0.01 * SR)  # 0.01 s per character
    return 0.2 * np.sin(2 * np.pi * 220 * np.arange(n) / SR)


class BatchEngine:
    """Records each engine call. Has synthesize_batch, so the service uses one call per chunk."""

    def __init__(self):
        self.loaded = False
        self.batch_calls: list[list[str]] = []
        self.single_calls: list[str] = []

    def load(self) -> None:
        self.loaded = True

    def prepare_voice(self, ref_wav_path: str):
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        self.single_calls.append(text)
        return clip_for(text), SR

    def synthesize_batch(self, texts, prompt):
        self.batch_calls.append(list(texts))
        return [clip_for(t) for t in texts], SR


class SingleOnlyEngine:
    """No synthesize_batch: the service must fall back to one call per text."""

    def __init__(self):
        self.loaded = False
        self.single_calls: list[str] = []
        self.batch_calls: list[list[str]] = []  # stays empty; kept so tests can check it

    def load(self) -> None:
        self.loaded = True

    def prepare_voice(self, ref_wav_path: str):
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        self.single_calls.append(text)
        return clip_for(text), SR


@pytest.fixture
def ref_wav(tmp_path):
    path = tmp_path / "ref.wav"
    t = np.arange(int(12 * SR)) / SR
    sf.write(path, 0.2 * np.sin(2 * np.pi * 180 * t), SR)
    return path


def make_client(tmp_path, ref_wav, engine, batch_size=4, max_text_chars=50, max_batch_items=100):
    settings = Settings(data_dir=tmp_path / "data", tts_model="mock", tts_device="cpu", tts_dtype="float32",
                        max_text_chars=max_text_chars, tts_batch_size=batch_size, max_batch_items=max_batch_items)
    store = VoiceStore(settings.data_dir)
    app = create_app(settings=settings, engine=engine, store=store)
    voice = store.add("v1", "test voice", str(ref_wav), 12.0, "unit test")
    return app, voice


def read_zip(content: bytes) -> list[tuple[str, np.ndarray]]:
    out = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        for name in zf.namelist():
            samples, _ = sf.read(io.BytesIO(zf.read(name)))
            out.append((name, samples))
    return out


def test_batch_returns_one_file_per_text_in_order(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine, batch_size=4)
    texts = ["One.", "Two two.", "Three three three.", "Four.", "Five five five five five."]
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": texts})
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/zip"
        files = read_zip(r.content)
    assert [name for name, _ in files] == ["001.wav", "002.wav", "003.wav", "004.wav", "005.wav"]
    for (_, samples), text in zip(files, texts):
        # the file for each text is as long as that text's tone, so the order is checked by length
        assert len(samples) == pytest.approx(len(clip_for(text)), abs=2)


def test_batch_chunks_by_batch_size(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine, batch_size=2)
    texts = [f"text {i}" for i in range(5)]
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": texts})
        assert r.status_code == 200
    assert engine.batch_calls == [texts[0:2], texts[2:4], texts[4:5]]
    assert engine.single_calls == []


def test_engine_without_batch_falls_back_to_one_call_per_text(tmp_path, ref_wav):
    engine = SingleOnlyEngine()
    app, voice = make_client(tmp_path, ref_wav, engine, batch_size=4)
    texts = ["Alpha.", "Beta beta."]
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": texts})
        assert r.status_code == 200
        assert len(read_zip(r.content)) == 2
    assert engine.single_calls == texts
    assert engine.batch_calls == []


def test_batch_mp3_format(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine)
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch",
                        json={"voice_id": voice["id"], "texts": ["Hello.", "Bye."], "format": "mp3"})
        assert r.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            assert zf.namelist() == ["001.mp3", "002.mp3"]
            assert zf.read("001.mp3")[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


def test_batch_unknown_voice_is_404(tmp_path, ref_wav):
    app, _ = make_client(tmp_path, ref_wav, BatchEngine())
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": "nope", "texts": ["Hi."]})
        assert r.status_code == 404


def test_batch_text_too_long_is_413_and_generates_nothing(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine, max_text_chars=10)
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch",
                        json={"voice_id": voice["id"], "texts": ["Short.", "This one is far too long."]})
        assert r.status_code == 413
    assert engine.batch_calls == [] and engine.single_calls == []


def test_batch_too_many_items_is_413(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine, max_batch_items=3)
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": ["a", "b", "c", "d"]})
        assert r.status_code == 413
        assert engine.batch_calls == []


def test_batch_empty_list_is_422(tmp_path, ref_wav):
    app, voice = make_client(tmp_path, ref_wav, BatchEngine())
    with TestClient(app) as client:
        r = client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": []})
        assert r.status_code == 422


def test_single_request_works_after_batch_and_lock_is_released(tmp_path, ref_wav):
    engine = BatchEngine()
    app, voice = make_client(tmp_path, ref_wav, engine)
    with TestClient(app) as client:
        assert client.post("/v1/tts/batch", json={"voice_id": voice["id"], "texts": ["A.", "B."]}).status_code == 200
        assert client.get("/health").json()["queue_locked"] is False
        r = client.post("/v1/tts", json={"voice_id": voice["id"], "text": "Single one."})
        assert r.status_code == 200
    assert engine.single_calls == ["Single one."]
