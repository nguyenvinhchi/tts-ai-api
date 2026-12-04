"""Streaming transcription by re-transcribing a rolling window (MVP 4, B4.5).

Whisper is not streaming. This class keeps a buffer of audio that has not been committed yet:
- Every `window_s` seconds of new audio, it transcribes the buffer.
- Segments that end at least `margin_s` before the buffer's end are stable: they are sent as "final"
  and their audio is dropped from the buffer.
- The remaining segments are sent as "partial". They may change on the next run.
- When the buffer grows past `max_buffer_s`, the margin is dropped so audio cannot pile up forever.
- `finish()` transcribes what is left and commits everything.

Event shapes follow FR-9 in docs/spec.md. All times are seconds from the start of the stream.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from app.engines.asr_base import SAMPLE_RATE, Segment, Transcript


@dataclass
class StreamTranscriber:
    transcribe: Callable[[np.ndarray], Transcript]
    window_s: float = 3.0
    margin_s: float = 1.5
    max_buffer_s: float = 30.0
    include_words: bool = False
    _buf: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32), init=False)
    _buf_start: float = field(default=0.0, init=False)   # absolute time of _buf[0]
    _new_samples: int = field(default=0, init=False)     # samples added since the last run

    def feed(self, samples: np.ndarray) -> list[dict]:
        """Add audio. Returns events if a window is ready, otherwise []."""
        self._buf = np.concatenate([self._buf, samples.astype(np.float32, copy=False)])
        self._new_samples += len(samples)
        if self._new_samples / SAMPLE_RATE >= self.window_s:
            return self._run(final=False)
        return []

    def finish(self) -> list[dict]:
        """End of stream: commit everything still in the buffer."""
        return self._run(final=True)

    def _run(self, final: bool) -> list[dict]:
        self._new_samples = 0
        if len(self._buf) == 0:
            return []
        dur = len(self._buf) / SAMPLE_RATE
        segments = self.transcribe(self._buf).segments
        if final:
            stable, unstable = segments, []
        else:
            margin = 0.0 if dur > self.max_buffer_s else self.margin_s
            stable, unstable = _split_stable(segments, dur - margin)

        events = [self._final_event(s) for s in stable]
        events += [self._partial_event(s) for s in unstable]

        if final:
            self._buf_start += dur
            self._buf = np.zeros(0, dtype=np.float32)
        elif stable:
            cut = stable[-1].end
            self._buf_start += cut
            self._buf = self._buf[int(round(cut * SAMPLE_RATE)):]
        return events

    def _absolute(self, t: float) -> float:
        return round(self._buf_start + t, 3)

    def _final_event(self, s: Segment) -> dict:
        return {
            "type": "final",
            "start": self._absolute(s.start),
            "end": self._absolute(s.end),
            "text": s.text,
            "words": [{"start": self._absolute(w.start), "end": self._absolute(w.end), "word": w.word}
                      for w in s.words] if self.include_words else [],
        }

    def _partial_event(self, s: Segment) -> dict:
        return {"type": "partial", "text": s.text, "start": self._absolute(s.start), "end": self._absolute(s.end)}


def _split_stable(segments: list[Segment], limit: float) -> tuple[list[Segment], list[Segment]]:
    """Leading segments that end at or before `limit`. Stops at the first one that does not, so order holds."""
    for i, s in enumerate(segments):
        if s.end > limit:
            return segments[:i], segments[i:]
    return list(segments), []
