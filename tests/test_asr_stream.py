"""MVP 4 streaming logic (B4.5): StreamTranscriber with a fake transcriber. No model, no HTTP."""

from __future__ import annotations

import numpy as np

from app.asr_stream import StreamTranscriber
from app.engines.asr_base import SAMPLE_RATE, Segment, Transcript

SR = SAMPLE_RATE


def one_second_segments(audio: np.ndarray) -> Transcript:
    """Fake Whisper: a 1-second segment per second of buffered audio."""
    dur = len(audio) / SR
    segs, t = [], 0.0
    while t < dur - 1e-6:
        end = min(t + 1.0, dur)
        segs.append(Segment(round(t, 3), round(end, 3), f"s{int(t)}"))
        t = end
    return Transcript("en", segs)


def one_big_segment(audio: np.ndarray) -> Transcript:
    """Fake Whisper that never splits: one segment covering the whole buffer (worst case for the buffer)."""
    dur = len(audio) / SR
    return Transcript("en", [Segment(0.0, round(dur, 3), "long")])


def feed_in(st: StreamTranscriber, seconds: float, chunk_s: float) -> list[dict]:
    events: list[dict] = []
    total = int(seconds * SR)
    step = int(chunk_s * SR)
    for i in range(0, total, step):
        events += st.feed(np.zeros(min(step, total - i), dtype=np.float32))
    return events


def test_no_events_before_first_window():
    st = StreamTranscriber(one_second_segments)
    assert feed_in(st, 2.0, 0.5) == []


def test_stable_segments_are_final_and_the_tail_is_partial():
    st = StreamTranscriber(one_second_segments)  # window 3 s, margin 1.5 s
    events = feed_in(st, 3.0, 0.5)
    # Window ready at 3 s: [0,1] ends before 1.5 s, so it is final; [1,2] and [2,3] are partial.
    assert [e["type"] for e in events] == ["final", "partial", "partial"]
    assert events[0]["text"] == "s0" and events[0]["end"] == 1.0
    assert [e["text"] for e in events[1:]] == ["s1", "s2"]


def test_full_stream_finals_are_contiguous_with_no_repeats():
    st = StreamTranscriber(one_second_segments)
    events = feed_in(st, 12.0, 0.37) + st.finish()  # odd chunk size on purpose
    finals = [e for e in events if e["type"] == "final"]
    # The fake labels segments by buffer-relative time, so check absolute timestamps, not text.
    assert len(finals) == 12
    assert finals[0]["start"] == 0.0
    for a, b in zip(finals, finals[1:]):
        assert a["end"] == b["start"]
    assert finals[-1]["end"] == 12.0


def test_finish_commits_everything_left():
    st = StreamTranscriber(one_second_segments)
    feed_in(st, 4.0, 0.5)
    tail = st.finish()
    assert tail and all(e["type"] == "final" for e in tail)


def test_finish_on_empty_stream_gives_nothing():
    assert StreamTranscriber(one_second_segments).finish() == []


def test_buffer_is_capped_when_no_segment_ends_early():
    st = StreamTranscriber(one_big_segment, max_buffer_s=30.0)
    events = feed_in(st, 40.0, 1.0)
    finals = [e for e in events if e["type"] == "final"]
    assert finals, "audio must be committed once the buffer passes the cap"
    assert len(st._buf) / SR < 30.0 + 3.0  # the buffer stays near the cap


def test_words_are_absolute_times_when_requested():
    def with_words(audio: np.ndarray) -> Transcript:
        from app.engines.asr_base import Word
        dur = len(audio) / SR
        return Transcript("en", [Segment(0.0, 1.0, "a", (Word(0.0, 0.5, "a"),)),
                                 Segment(1.0, round(dur, 3), "b", (Word(1.0, 1.5, "b"),))])

    st = StreamTranscriber(with_words, include_words=True)
    events = feed_in(st, 3.0, 1.0)
    final = [e for e in events if e["type"] == "final"][0]
    assert final["words"] == [{"start": 0.0, "end": 0.5, "word": "a"}]
