"""Audio helper tests: probing length and cutting ranges (WAV and MP3)."""

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app import audio

SR = 24000


@pytest.fixture
def source(tmp_path) -> Path:
    path = tmp_path / "source.wav"
    t = np.arange(12 * SR) / SR
    sf.write(path, 0.2 * np.sin(2 * np.pi * 200 * t), SR)
    return path


def test_probe_duration(source):
    assert audio.probe_duration(source) == pytest.approx(12.0, abs=0.05)


@pytest.mark.parametrize("ext", [".wav", ".mp3"])
def test_cut_range_length(source, tmp_path, ext):
    out = audio.cut(source, 2.0, 5.5, tmp_path / f"cut{ext}")
    assert out.exists()
    assert audio.probe_duration(out) == pytest.approx(3.5, abs=0.1)


def test_cut_rejects_unknown_extension(source, tmp_path):
    with pytest.raises(ValueError):
        audio.cut(source, 0, 1, tmp_path / "cut.flac")


def test_probe_rejects_non_audio(tmp_path):
    bad = tmp_path / "bad.mp3"
    bad.write_bytes(b"not audio")
    with pytest.raises(audio.AudioError):
        audio.probe_duration(bad)
