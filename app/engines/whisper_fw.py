"""faster-whisper adapter (CTranslate2, CPU on macOS). Chosen in the MVP 4 spike (docs/SPIKE.md).

Segments with no text are dropped. Whisper sometimes emits empty segments near the end of audio.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from app.engines.asr_base import SAMPLE_RATE, Segment, Transcript, Word

MIN_AUDIO_S = 0.1  # shorter audio has nothing to transcribe; skip the model call


class FasterWhisperEngine:
    name = "faster-whisper"

    def __init__(self, model_id: str, device: str, compute_type: str):
        self.model_id = model_id
        self.device = device
        self.compute_type = compute_type
        self.model: Any = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if self.model is not None:
            return
        from faster_whisper import WhisperModel

        self.model = WhisperModel(self.model_id, device=self.device, compute_type=self.compute_type)

    def transcribe(self, audio: np.ndarray, language: str | None, word_timestamps: bool) -> Transcript:
        if len(audio) < MIN_AUDIO_S * SAMPLE_RATE:
            return Transcript(language=language or "", segments=[])
        seg_iter, info = self.model.transcribe(
            audio, language=language, word_timestamps=word_timestamps,
        )
        segments: list[Segment] = []
        for s in seg_iter:  # generation happens here, lazily
            text = s.text.strip()
            if not text:
                continue
            words = tuple(
                Word(round(w.start, 3), round(w.end, 3), w.word.strip())
                for w in (s.words or ())
                if w.word.strip()
            ) if word_timestamps else ()
            segments.append(Segment(round(s.start, 3), round(s.end, 3), text, words))
        return Transcript(language=info.language, segments=segments)
