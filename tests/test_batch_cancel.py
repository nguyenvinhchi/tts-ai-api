"""Batch cancellation and timeouts: an abandoned batch stops, a hung engine call releases the lock.

Service-level tests with mock engines, no model and no HTTP.
"""

from __future__ import annotations

import asyncio
import time

import numpy as np
import pytest

from app.service import ClientGone, GenerationTimeout, TTSService

SR = 24000


class CountingEngine:
    """Batched engine that records calls. `delay_s` makes each call slow (to test timeouts)."""

    def __init__(self, delay_s: float = 0.0):
        self.loaded = True
        self.delay_s = delay_s
        self.batch_calls: list[list[str]] = []

    def prepare_voice(self, ref_wav_path: str):
        return {"ref": ref_wav_path}

    def synthesize(self, text: str, prompt):
        return np.zeros(10, dtype=np.float32), SR

    def synthesize_batch(self, texts, prompt):
        self.batch_calls.append(list(texts))
        if self.delay_s:
            time.sleep(self.delay_s)  # runs in a worker thread, like the real engine
        return [np.zeros(10, dtype=np.float32) for _ in texts], SR


def make_service(engine, chunk_timeout_s: float = 600.0) -> TTSService:
    service = TTSService(engine, store=None, max_text_chars=500, batch_size=2, chunk_timeout_s=chunk_timeout_s)
    service.voice_for_batch = lambda voice_id, texts: {"ref_path": "ref.wav"}  # skip the voice store
    return service


def test_normal_batch_runs_every_chunk():
    engine = CountingEngine()
    service = make_service(engine)
    results = asyncio.run(service.synthesize_batch("v", ["a", "b", "c", "d", "e"]))
    assert len(results) == 5
    assert engine.batch_calls == [["a", "b"], ["c", "d"], ["e"]]


def test_disconnect_stops_batch_after_current_chunk():
    engine = CountingEngine()
    service = make_service(engine)
    checks = {"n": 0}

    async def disconnected() -> bool:
        checks["n"] += 1
        return checks["n"] >= 2  # client is gone before the second chunk

    with pytest.raises(ClientGone):
        asyncio.run(service.synthesize_batch("v", ["a", "b", "c", "d", "e"], disconnected=disconnected))
    assert engine.batch_calls == [["a", "b"]]  # only the first chunk was generated
    assert not service._lock.locked()


def test_disconnect_before_start_generates_nothing():
    engine = CountingEngine()
    service = make_service(engine)

    async def disconnected() -> bool:
        return True

    with pytest.raises(ClientGone):
        asyncio.run(service.synthesize_batch("v", ["a", "b"], disconnected=disconnected))
    assert engine.batch_calls == []


def test_hung_engine_call_times_out_and_releases_lock():
    engine = CountingEngine(delay_s=2.0)
    service = make_service(engine, chunk_timeout_s=0.2)

    async def run() -> None:
        with pytest.raises(GenerationTimeout):
            await service.synthesize_batch("v", ["a", "b", "c"])
        # The lock must be free again, so the next request can run.
        assert not service._lock.locked()

    asyncio.run(run())
