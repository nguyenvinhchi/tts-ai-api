"""Qwen3-TTS adapter: zero-shot cloning in x-vector mode (no reference transcript needed).

Settings chosen in MVP 0 (docs/SPIKE.md): Qwen3-TTS-12Hz-1.7B-Base, bfloat16, x-vector mode, device mps.
"""

from __future__ import annotations

from typing import Any

import numpy as np


class QwenTTSEngine:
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
        """Free the model's memory (used when the VoiceDesign model needs the space). Load again when needed."""
        from app.engines.memory import release_device_memory

        self.model = None
        release_device_memory()

    def prepare_voice(self, ref_wav_path: str) -> Any:
        return self.model.create_voice_clone_prompt(
            ref_audio=ref_wav_path, ref_text=None, x_vector_only_mode=True
        )

    def synthesize(self, text: str, prompt: Any) -> tuple[np.ndarray, int]:
        wavs, sr = self.model.generate_voice_clone(
            text=text, language=self.language, voice_clone_prompt=prompt
        )
        return np.asarray(wavs[0]).squeeze(), int(sr)

    def synthesize_batch(self, texts: list[str], prompt: Any) -> tuple[list[np.ndarray], int]:
        """One generate call for several texts (qwen_tts batch mode). The single prompt is shared by all texts."""
        wavs, sr = self.model.generate_voice_clone(
            text=list(texts), language=self.language, voice_clone_prompt=prompt
        )
        return [np.asarray(w).squeeze() for w in wavs], int(sr)
