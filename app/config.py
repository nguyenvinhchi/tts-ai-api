"""Runtime settings, read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    tts_model: str
    tts_device: str
    tts_dtype: str
    max_text_chars: int
    max_upload_mb: int = 25
    tts_batch_size: int = 4  # texts per engine call in batch speech (D8: one batched generate call at a time)
    max_batch_items: int = 100  # texts allowed in one POST /v1/tts/batch request
    tts_chunk_timeout_s: float = 600.0  # longest wait for one engine call; then the generation lock is released
    asr_engine: str = "faster-whisper"
    asr_model: str = "large-v3-turbo"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    asr_mlx_model: str = "mlx-community/whisper-large-v3-turbo"  # used when ASR_ENGINE=mlx-whisper
    asr_stream_window_s: float = 15.0  # live transcription re-runs on this much new audio (see docs/SPIKE.md)
    voice_design_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    max_instruction_chars: int = 500  # the Alibaba voice-design API also limits the description to 500 characters

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            tts_model=os.getenv("TTS_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"),
            tts_device=os.getenv("TTS_DEVICE", "mps"),
            tts_dtype=os.getenv("TTS_DTYPE", "bfloat16"),
            max_text_chars=int(os.getenv("MAX_TEXT_CHARS", "500")),
            max_upload_mb=int(os.getenv("MAX_UPLOAD_MB", "25")),
            tts_batch_size=int(os.getenv("TTS_BATCH_SIZE", "4")),
            max_batch_items=int(os.getenv("MAX_BATCH_ITEMS", "100")),
            tts_chunk_timeout_s=float(os.getenv("TTS_CHUNK_TIMEOUT_S", "600")),
            asr_engine=os.getenv("ASR_ENGINE", "faster-whisper"),
            asr_model=os.getenv("ASR_MODEL", "large-v3-turbo"),
            asr_device=os.getenv("ASR_DEVICE", "cpu"),
            asr_compute_type=os.getenv("ASR_COMPUTE_TYPE", "int8"),
            asr_mlx_model=os.getenv("ASR_MLX_MODEL", "mlx-community/whisper-large-v3-turbo"),
            asr_stream_window_s=float(os.getenv("ASR_STREAM_WINDOW_S", "15")),
            voice_design_model=os.getenv("VOICE_DESIGN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"),
            max_instruction_chars=int(os.getenv("MAX_INSTRUCTION_CHARS", "500")),
        )
