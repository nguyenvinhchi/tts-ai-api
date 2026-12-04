"""Speech-to-text engine interface. Each adapter (faster-whisper now, others later) implements this.

Audio is always mono float32 at 16 kHz (`SAMPLE_RATE`). Timestamps are seconds from the start of the audio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

SAMPLE_RATE = 16000


@dataclass(frozen=True)
class Word:
    start: float
    end: float
    word: str


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    words: tuple[Word, ...] = field(default=())


@dataclass(frozen=True)
class Transcript:
    language: str
    segments: list[Segment]


class ASREngine(Protocol):
    def load(self) -> None:
        """Load model weights. Must be idempotent."""

    def transcribe(self, audio: np.ndarray, language: str | None, word_timestamps: bool) -> Transcript:
        """Transcribe mono float32 audio at 16 kHz. language=None means auto-detect."""
