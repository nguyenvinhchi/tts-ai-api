"""Transcribe a long audio file with faster-whisper and save segments + word timestamps as JSON.

Used to find speech-only windows for voice-clone reference clips.

Usage:
  uv run python spike/transcribe_long.py "spike/clips/Face2Face_Upper-Intermediate_CD1.mp3" \
      --out spike/out/face2face/transcript.json
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from faster_whisper import WhisperModel


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="large-v3-turbo")
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    t0 = time.perf_counter()
    seg_iter, info = model.transcribe(args.audio, word_timestamps=True, beam_size=5, vad_filter=True)
    print(f"[info] language={info.language} duration={info.duration:.1f}s", flush=True)

    segments = []
    for i, s in enumerate(seg_iter, 1):
        segments.append({
            "start": round(s.start, 2),
            "end": round(s.end, 2),
            "text": s.text.strip(),
            "avg_logprob": round(s.avg_logprob, 3),
            "no_speech_prob": round(s.no_speech_prob, 3),
            "words": [{"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word,
                       "prob": round(w.probability, 3)} for w in (s.words or [])],
        })
        if i % 100 == 0:
            print(f"[progress] {i} segments, at {s.end:.0f}s, elapsed {time.perf_counter() - t0:.0f}s", flush=True)

    out.write_text(json.dumps({"audio": args.audio, "language": info.language,
                               "duration_s": round(info.duration, 2), "segments": segments},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"[done] {len(segments)} segments in {time.perf_counter() - t0:.0f}s -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
