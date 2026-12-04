"""TTS engine interface. Each engine adapter (Qwen3-TTS, later others) implements this."""

from __future__ import annotations

from typing import Any, Protocol

import numpy as np


class TTSEngine(Protocol):
    def load(self) -> None:
        """Load model weights. Called once at startup; must be idempotent."""

    def prepare_voice(self, ref_wav_path: str) -> Any:
        """Build an engine-specific voice prompt from a reference WAV. Cached by the service."""

    def synthesize(self, text: str, prompt: Any) -> tuple[np.ndarray, int]:
        """Return (mono float samples, sample_rate) for the text in the voice described by prompt."""

    # Optional: synthesize_batch(texts, prompt) -> (list of mono float samples, sample_rate), one model call for
    # several texts. Engines without it are called once per text by TTSService.
