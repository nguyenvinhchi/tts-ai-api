"""MVP 5 tests: voice design (POST /v1/voices/design) and model switching. Mock engines, no model download."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import VoiceStore

SR = 24000


class MockTTS:
    """Records loads and unloads so tests can check the model switching order."""

    name = "mock-tts"

    def __init__(self, events: list[str]):
        self.events = events
        self.loaded = False

    def load(self) -> None:
        self.loaded = True
        self.events.append("tts.load")

    def unload(self) -> None:
        self.loaded = False
        self.events.append("tts.unload")

    def prepare_voice(self, ref_wav_path: str):
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        t = np.arange(int(0.5 * SR)) / SR
        return 0.2 * np.sin(2 * np.pi * 220 * t), SR


class MockDesign:
    """Makes a clip of `seconds` long. Records calls. Can be set to fail on load or generation."""

    name = "mock-design"

    def __init__(self, events: list[str], seconds: float = 12.0):
        self.events = events
        self.seconds = seconds
        self.loaded = False
        self.fail_load = False
        self.designs: list[tuple[str, str]] = []

    def load(self) -> None:
        self.events.append("design.load")
        if self.fail_load:
            raise RuntimeError("no such model")
        self.loaded = True

    def unload(self) -> None:
        self.loaded = False
        self.events.append("design.unload")

    def design(self, sample_text: str, instruction: str):
        self.events.append("design.run")
        self.designs.append((sample_text, instruction))
        t = np.arange(int(self.seconds * SR)) / SR
        return 0.2 * np.sin(2 * np.pi * 180 * t), SR


@pytest.fixture
def setup(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", tts_model="mock", tts_device="cpu", tts_dtype="float32",
                        max_text_chars=500, max_upload_mb=1, max_instruction_chars=120)
    events: list[str] = []
    tts = MockTTS(events)
    design = MockDesign(events)
    app = create_app(settings=settings, engine=tts, store=VoiceStore(settings.data_dir), design_engine=design)
    with TestClient(app) as client:
        client.events = events
        client.design = design
        client.tts = tts
        client.data_dir = settings.data_dir
        yield client


GOOD = {
    "name": "Calm British teacher",
    "instruction": "Female, 30s, calm and warm, British accent, medium pace, for a classroom lesson.",
    "sample_text": "Good morning, everyone. Let's look at today's lesson together. Read the first paragraph.",
}


def design(client, **overrides):
    return client.post("/v1/voices/design", json={**GOOD, **overrides})


def test_design_creates_a_voice_with_method_design(setup):
    r = design(setup)
    assert r.status_code == 201
    body = r.json()
    assert body["method"] == "design"
    assert body["design_instruction"] == GOOD["instruction"]
    assert body["duration_s"] == pytest.approx(12.0, abs=0.05)
    assert "ref_path" not in body
    # The designed voice is listed like any other.
    assert [v["name"] for v in setup.get("/v1/voices").json()["voices"]] == ["Calm British teacher"]


def test_designed_voice_speaks_like_a_cloned_voice(setup):
    voice = design(setup).json()
    r = setup.post("/v1/tts", json={"voice_id": voice["id"], "text": "Please open page twelve."})
    assert r.status_code == 200 and r.content[:4] == b"RIFF"


def test_the_sample_text_and_instruction_reach_the_model(setup):
    design(setup)
    assert setup.design.designs == [(GOOD["sample_text"], GOOD["instruction"])]


def test_model_switching_order(setup):
    """TTS unloads, VoiceDesign runs, VoiceDesign unloads, and TTS reloads on the next speech request."""
    design(setup)
    assert setup.events == ["tts.load", "tts.unload", "design.load", "design.run", "design.unload"]

    voice = setup.get("/v1/voices").json()["voices"][0]
    setup.post("/v1/tts", json={"voice_id": voice["id"], "text": "Hi."})
    assert setup.events[-1] == "tts.load"


def test_health_shows_which_model_is_loaded(setup):
    body = setup.get("/health").json()
    assert body["tts_loaded"] is True
    assert body["design_loaded"] is False
    assert body["design_engine"] == "mock-design"
    design(setup)
    assert setup.get("/health").json()["tts_loaded"] is False  # reloads only on next speech


def test_clip_outside_10_to_30_seconds_is_400_and_nothing_is_saved(setup):
    setup.design.seconds = 5.0
    r = design(setup)
    assert r.status_code == 400
    assert setup.get("/v1/voices").json()["voices"] == []


def test_duplicate_name_is_409_and_no_model_runs(setup):
    design(setup)
    setup.events.clear()
    r = design(setup)
    assert r.status_code == 409
    assert setup.events == []  # checked before generating anything


def test_sample_text_too_long_is_413(setup):
    r = design(setup, sample_text="x" * 501)
    assert r.status_code == 413


def test_instruction_too_long_is_422(setup):
    r = design(setup, instruction="x" * 121)
    assert r.status_code == 422


@pytest.mark.parametrize("field", ["name", "instruction", "sample_text"])
def test_empty_fields_are_422(setup, field):
    r = design(setup, **{field: ""})
    assert r.status_code == 422


def test_model_failure_is_503_and_tts_still_works(setup):
    setup.design.fail_load = True
    r = design(setup)
    assert r.status_code == 503
    assert setup.get("/v1/voices").json()["voices"] == []
    # The design model is released even though it failed to load, and TTS still works afterwards.
    assert "design.unload" in setup.events
    setup.design.fail_load = False
    assert design(setup).status_code == 201


def test_design_not_configured_raises_unavailable(tmp_path):
    import asyncio

    from app.service import DesignUnavailable, TTSService

    service = TTSService(MockTTS([]), VoiceStore(tmp_path / "data"), 60, design_engine=None)
    with pytest.raises(DesignUnavailable):
        asyncio.run(service.design_voice("Female.", "Hello there."))


def test_designed_clip_is_normalized_to_24k_mono(setup):
    voice = design(setup).json()
    store = VoiceStore(setup.data_dir)
    info = sf.info(store.voice_dir(voice["id"]) / "reference.wav")
    assert info.samplerate == 24000 and info.channels == 1


def test_reference_clip_can_be_downloaded(setup):
    voice = design(setup).json()
    r = setup.get(f"/v1/voices/{voice['id']}/audio")
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content[:4] == b"RIFF"
    assert setup.get("/v1/voices/nope/audio").status_code == 404
