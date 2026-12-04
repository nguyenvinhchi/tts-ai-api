"""VoiceDesign adapter: make a voice from a text instruction (MVP 5).

Uses Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign, a different checkpoint from the Base model used for cloning.
The output is a reference clip; the service saves it as a normal voice (see docs/spec.md, MVP 5).
"""

from __future__ import annotations

from typing import Any

import numpy as np


class QwenVoiceDesignEngine:
    name = "qwen3-tts-voicedesign"

    def __init__(self, model_id: str, device: str, dtype_name: str, language: str = "English"):
        self.model_id = model_id
        self.device = device
        self.dtype_name = dtype_name
        self.language = language
        self.model: Any = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if self.model is not None:
            return
        import torch
        from qwen_tts import Qwen3TTSModel

        self.model = Qwen3TTSModel.from_pretrained(
            self.model_id, device_map=self.device, dtype=getattr(torch, self.dtype_name)
        )

    def unload(self) -> None:
        from app.engines.memory import release_device_memory

        self.model = None
        release_device_memory()

    def design(self, sample_text: str, instruction: str) -> tuple[np.ndarray, int]:
        """Speak sample_text in the voice described by instruction. Returns (mono float samples, sample rate)."""
        wavs, sr = self.model.generate_voice_design(
            text=sample_text, instruct=instruction, language=self.language
        )
        return np.asarray(wavs[0]).squeeze(), int(sr)
