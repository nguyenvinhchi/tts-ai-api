"""ASRService: one transcription at a time (shares the single-flight rule with TTS, D8), lazy model load."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, TypeVar

import numpy as np

from app.engines.asr_base import SAMPLE_RATE, ASREngine, Transcript

log = logging.getLogger("asr")
T = TypeVar("T")


class ASRService:
    def __init__(self, engine: ASREngine):
        self.engine = engine
        self._lock = asyncio.Lock()
        self._loaded = False

    @property
    def locked(self) -> bool:
        return self._lock.locked()

    @property
    def loaded(self) -> bool:
        return self._loaded

    async def run(self, fn: Callable[..., T], *args: Any) -> T:
        """Run a blocking call (model work) one at a time, loading the model first if needed."""
        async with self._lock:
            if not self._loaded:
                await asyncio.to_thread(self.engine.load)
                self._loaded = True
            return await asyncio.to_thread(fn, *args)

    async def transcribe(self, audio: np.ndarray, language: str | None, word_timestamps: bool) -> Transcript:
        started = time.perf_counter()
        result = await self.run(self.engine.transcribe, audio, language, word_timestamps)
        elapsed = time.perf_counter() - started
        duration = len(audio) / SAMPLE_RATE
        log.info("transcribe duration_s=%.2f elapsed_s=%.2f rtf=%.2f segments=%d language=%s",
                 duration, elapsed, elapsed / duration if duration else 0.0, len(result.segments), result.language)
        return result
