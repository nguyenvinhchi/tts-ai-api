"""TTSService: one inference at a time, with a per-voice prompt cache."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator

import numpy as np

from app.engines.base import TTSEngine
from app.store import VoiceStore
from app.textsplit import split_sentences

log = logging.getLogger("tts")


class VoiceNotFound(Exception):
    pass


class DesignUnavailable(Exception):
    """Voice design is not configured, or its model failed to load."""


class TextTooLong(Exception):
    def __init__(self, limit: int):
        super().__init__(f"text exceeds {limit} characters")
        self.limit = limit


class ClientGone(Exception):
    """The client disconnected during a batch, so the rest of the batch was not generated."""


class GenerationTimeout(Exception):
    """One engine call took longer than the chunk timeout. Its lock was released; the call may still run in its thread."""


class TTSService:
    def __init__(self, engine: TTSEngine, store: VoiceStore, max_text_chars: int, design_engine=None,
                 batch_size: int = 4, chunk_timeout_s: float = 600.0):
        self.engine = engine
        self.design_engine = design_engine  # VoiceDesign model, loaded only while designing (one model at a time)
        self.store = store
        self.max_text_chars = max_text_chars
        self.batch_size = max(1, batch_size)  # texts per engine call in synthesize_batch
        self.chunk_timeout_s = chunk_timeout_s  # longest wait for one engine call before the lock is released
        self._lock = asyncio.Lock()  # single-flight: one generation at a time (D8)
        self._prompts: dict[str, Any] = {}

    def forget(self, voice_id: str) -> None:
        """Drop the cached prompt for a deleted voice."""
        self._prompts.pop(voice_id, None)

    def check(self, voice_id: str, text: str) -> dict:
        """Validate a request before any audio is generated. Raises VoiceNotFound or TextTooLong."""
        voice = self.store.get(voice_id)
        if voice is None:
            raise VoiceNotFound(voice_id)
        if len(text) > self.max_text_chars:
            raise TextTooLong(self.max_text_chars)
        return voice

    async def _ensure_tts(self) -> None:
        """Reload the TTS model if a voice design unloaded it. Engines without a `loaded` flag count as loaded."""
        if not getattr(self.engine, "loaded", True):
            await asyncio.to_thread(self.engine.load)

    async def _prompt(self, voice_id: str, voice: dict) -> Any:
        prompt = self._prompts.get(voice_id)
        if prompt is None:
            prompt = await asyncio.to_thread(self.engine.prepare_voice, voice["ref_path"])
            self._prompts[voice_id] = prompt
        return prompt

    async def _run(self, fn, arg, prompt, voice_id: str, start: int):
        """Run one engine call in a thread, with a time limit. On timeout the caller gets GenerationTimeout,
        so the generation lock is released instead of staying held by a hung call."""
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn, arg, prompt), timeout=self.chunk_timeout_s)
        except asyncio.TimeoutError:
            log.error("batch generation timed out voice=%s after text %d: lock released, engine call may still run",
                      voice_id, start + 1)
            raise GenerationTimeout(f"generation timed out after {self.chunk_timeout_s:.0f} s") from None

    async def synthesize(self, voice_id: str, text: str) -> tuple[np.ndarray, int]:
        voice = self.check(voice_id, text)
        async with self._lock:
            await self._ensure_tts()
            prompt = await self._prompt(voice_id, voice)
            return await asyncio.to_thread(self.engine.synthesize, text, prompt)

    async def synthesize_batch(self, voice_id: str, texts: list[str],
                               disconnected=None) -> list[tuple[np.ndarray, int]]:
        """Generate several texts in one voice, in order. Returns one (samples, sample_rate) per text.

        The texts go to the engine in chunks of `batch_size`, using one batched call per chunk when the engine
        has `synthesize_batch`, otherwise one call per text. The lock is taken per chunk, so a single-text
        request can run between chunks instead of waiting for the whole batch.

        ``disconnected`` is an optional async callable that returns True when the client has gone. It is checked
        before each chunk, so an abandoned batch stops after at most one more chunk and does not hold the lock.
        Raises ClientGone in that case, and GenerationTimeout when one engine call takes longer than chunk_timeout_s.
        """
        voice = self.voice_for_batch(voice_id, texts)
        results: list[tuple[np.ndarray, int]] = []
        started = time.perf_counter()
        batched = hasattr(self.engine, "synthesize_batch")
        for start in range(0, len(texts), self.batch_size):
            if disconnected is not None and await disconnected():
                log.info("batch stopped voice=%s done=%d of %d: client disconnected", voice_id, start, len(texts))
                raise ClientGone()
            chunk = texts[start:start + self.batch_size]
            waited_from = time.perf_counter()
            async with self._lock:
                log.info("batch chunk start voice=%s texts=%d-%d lock_wait_s=%.2f", voice_id, start + 1,
                         start + len(chunk), time.perf_counter() - waited_from)
                chunk_started = time.perf_counter()
                await self._ensure_tts()
                prompt = await self._prompt(voice_id, voice)
                if batched:
                    samples, sr = await self._run(self.engine.synthesize_batch, chunk, prompt, voice_id, start)
                    results.extend((s, sr) for s in samples)
                else:
                    for text in chunk:
                        results.append(await self._run(self.engine.synthesize, text, prompt, voice_id, start))
                log.info("batch chunk done voice=%s texts=%d-%d gen_s=%.2f", voice_id, start + 1,
                         start + len(chunk), time.perf_counter() - chunk_started)
        log.info("batch voice=%s texts=%d chunk=%d total_s=%.2f chars=%d",
                 voice_id, len(texts), self.batch_size, time.perf_counter() - started,
                 sum(len(t) for t in texts))
        return results

    def voice_for_batch(self, voice_id: str, texts: list[str]) -> dict:
        """Validate a batch request before any audio is generated. Raises VoiceNotFound or TextTooLong."""
        voice = self.store.get(voice_id)
        if voice is None:
            raise VoiceNotFound(voice_id)
        for text in texts:
            if len(text) > self.max_text_chars:
                raise TextTooLong(self.max_text_chars)
        return voice

    async def design_voice(self, instruction: str, sample_text: str) -> tuple[np.ndarray, int]:
        """Make the reference clip for a designed voice.

        Model switching (one model at a time): the TTS model is unloaded, the VoiceDesign model is loaded,
        the clip is generated, and VoiceDesign is unloaded again. The TTS model reloads on the next request,
        which takes about as long as the first start. Holds the generation lock, so TTS waits.
        """
        if self.design_engine is None:
            raise DesignUnavailable("voice design is not configured")
        if len(sample_text) > self.max_text_chars:
            raise TextTooLong(self.max_text_chars)
        async with self._lock:
            if getattr(self.engine, "loaded", False) and hasattr(self.engine, "unload"):
                await asyncio.to_thread(self.engine.unload)
            self._prompts.clear()  # prompts belong to the TTS model instance that was unloaded
            try:
                await asyncio.to_thread(self.design_engine.load)
                return await asyncio.to_thread(self.design_engine.design, sample_text, instruction)
            finally:
                await asyncio.to_thread(self.design_engine.unload)

    async def stream(self, voice_id: str, text: str) -> AsyncIterator[tuple[np.ndarray, int]]:
        """Yield (samples, sample_rate) one sentence at a time, in order.

        Call check() first, so bad input is reported before the response starts. The lock is held until
        the last sentence is yielded or the caller stops iterating (the finally block releases it).
        """
        voice = self.check(voice_id, text)
        sentences = split_sentences(text)
        started = time.perf_counter()
        async with self._lock:
            await self._ensure_tts()
            prompt = await self._prompt(voice_id, voice)
            for i, sentence in enumerate(sentences):
                samples, sr = await asyncio.to_thread(self.engine.synthesize, sentence, prompt)
                if i == 0:
                    log.info("stream voice=%s first_sentence_s=%.2f", voice_id, time.perf_counter() - started)
                yield samples, sr
        log.info("stream voice=%s sentences=%d total_s=%.2f chars=%d",
                 voice_id, len(sentences), time.perf_counter() - started, len(text))
