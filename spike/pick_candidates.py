"""Pick 10-15 s speech-only windows from a transcript and cut candidate reference clips.

For each candidate it writes:
  <out-dir>/<name>.mp3   mono 24 kHz clip
  <out-dir>/<name>.txt   transcript of the words inside the window (for ICL ref_text)
  <out-dir>/candidates.json  metadata (start, end, coverage, confidence, text)

ASR tells us where speech is, not who is speaking. Listen to each candidate before using it.

Usage:
  uv run python spike/pick_candidates.py \
      --transcript spike/out/face2face/transcript.json \
      --audio "spike/clips/Face2Face_Upper-Intermediate_CD1.mp3" \
      --out-dir spike/clips/candidates/face2face --count 5
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

MIN_LEN, MAX_LEN = 10.0, 15.0
MAX_GAP_IN_WINDOW = 0.8  # seconds of silence allowed inside a window


def words_of(segments: list[dict]) -> list[dict]:
    words = []
    for s in segments:
        for w in s["words"]:
            words.append({**w, "conf": None, "seg_logprob": s["avg_logprob"], "no_speech": s["no_speech_prob"]})
    return sorted(words, key=lambda w: w["start"])


def candidate_windows(words: list[dict]) -> list[dict]:
    """Slide over words; keep windows of 10-15 s with few long gaps and confident text."""
    out = []
    n = len(words)
    i = 0
    while i < n:
        start = words[i]["start"]
        j = i
        last_end = words[i]["end"]
        gaps = 0
        best = None
        while j < n and words[j]["end"] - start <= MAX_LEN:
            gap = words[j]["start"] - last_end
            if gap > MAX_GAP_IN_WINDOW:
                gaps += 1
            last_end = words[j]["end"]
            j += 1
            if words[j - 1]["end"] - start >= MIN_LEN:
                span_words = words[i:j]
                covered = sum(w["end"] - w["start"] for w in span_words)
                dur = last_end - start
                coverage = covered / dur if dur > 0 else 0
                logprob = sum(w["seg_logprob"] for w in span_words) / len(span_words)
                no_speech = max(w["no_speech"] for w in span_words)
                score = coverage - 0.2 * gaps + 0.1 * logprob
                cand = {
                    "start": round(start, 2), "end": round(last_end, 2),
                    "duration_s": round(dur, 2), "coverage": round(coverage, 3),
                    "gaps": gaps, "avg_logprob": round(logprob, 3),
                    "max_no_speech_prob": round(no_speech, 3), "score": round(score, 3),
                    "text": " ".join(w["word"].strip() for w in span_words).strip(),
                }
                if gaps == 0 and coverage >= 0.8 and no_speech < 0.3 and logprob > -0.5:
                    if best is None or cand["score"] > best["score"]:
                        best = cand
        if best:
            out.append(best)
        i += max(1, (j - i) // 3)  # move on, overlapping windows are allowed
    return out


def pick_spread(cands: list[dict], count: int, total_s: float) -> list[dict]:
    """Greedy pick by score, but keep candidates at least 60 s apart so they come from different parts of the file."""
    chosen = []
    for c in sorted(cands, key=lambda c: c["score"], reverse=True):
        if all(abs(c["start"] - o["start"]) >= 60 for o in chosen):
            chosen.append(c)
        if len(chosen) == count:
            break
    return sorted(chosen, key=lambda c: c["start"])


def cut(audio: str, start: float, dur: float, dst: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", audio,
         "-ac", "1", "-ar", "24000", "-codec:a", "libmp3lame", "-q:a", "3", str(dst)],
        check=True,
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--transcript", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--count", type=int, default=5)
    args = ap.parse_args()

    data = json.loads(Path(args.transcript).read_text(encoding="utf-8"))
    words = words_of(data["segments"])
    cands = candidate_windows(words)
    print(f"[info] {len(words)} words, {len(cands)} clean windows found", flush=True)
    picked = pick_spread(cands, args.count, data["duration_s"])
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for k, c in enumerate(picked, 1):
        name = f"f2f_{k:02d}_{int(c['start'])}s"
        cut(args.audio, c["start"], c["duration_s"], out_dir / f"{name}.mp3")
        (out_dir / f"{name}.txt").write_text(c["text"] + "\n", encoding="utf-8")
        c["file"] = f"{name}.mp3"
        print(f"[cand] {name}: {c['start']:.1f}-{c['end']:.1f}s dur={c['duration_s']:.1f} "
              f"cov={c['coverage']} logprob={c['avg_logprob']} | {c['text'][:90]}", flush=True)

    (out_dir / "candidates.json").write_text(json.dumps(picked, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[done] {len(picked)} candidates in {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
