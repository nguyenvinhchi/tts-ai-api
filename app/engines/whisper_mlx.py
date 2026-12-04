"""mlx-whisper adapter: Whisper on the Apple GPU (MLX). Selected with ASR_ENGINE=mlx-whisper.

Same output as the faster-whisper adapter (see whisper_fw.py), so the API does not change.
The model is an MLX conversion from the mlx-community Hugging Face repos, for example
mlx-community/whisper-large-v3-turbo. Needs the mlx-whisper package (see the spike group in
pyproject.toml). Measure it on the target Mac before switching (docs/TESTING.md).
"""

from __future__ import annotations

import numpy as np

from app.engines.asr_base import SAMPLE_RATE, Segment, Transcript, Word

MIN_AUDIO_S = 0.1  # shorter audio has nothing to transcribe; skip the model call


class MLXWhisperEngine:
    name = "mlx-whisper"

    def __init__(self, model_id: str):
        self.model_id = model_id
        self._loaded = False

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        if self._loaded:
            return
        # mlx_whisper caches the model per repo id, so one short silent call loads and warms it.
        import mlx_whisper

        mlx_whisper.transcribe(np.zeros(SAMPLE_RATE // 2, dtype=np.float32), path_or_hf_repo=self.model_id)
        self._loaded = True

    def transcribe(self, audio: np.ndarray, language: str | None, word_timestamps: bool) -> Transcript:
        if len(audio) < MIN_AUDIO_S * SAMPLE_RATE:
            return Transcript(language=language or "", segments=[])
        import mlx_whisper

        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self.model_id,
            language=language,
            word_timestamps=word_timestamps,
        )
        segments: list[Segment] = []
        for s in result.get("segments", []):
            text = (s.get("text") or "").strip()
            if not text:
                continue
            words = tuple(
                Word(round(float(w["start"]), 3), round(float(w["end"]), 3), w["word"].strip())
                for w in (s.get("words") or ())
                if w.get("word", "").strip()
            ) if word_timestamps else ()
            segments.append(Segment(round(float(s["start"]), 3), round(float(s["end"]), 3), text, words))
        return Transcript(language=result.get("language") or language or "", segments=segments)
