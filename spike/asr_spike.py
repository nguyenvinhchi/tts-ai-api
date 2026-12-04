"""MVP 4 spike: file transcription with Whisper on Apple Silicon.

Compares two engines on the same clip, with word timestamps:
  - mlx-whisper   (MLX, Apple GPU)
  - faster-whisper (CTranslate2, CPU on macOS)

Records load time, transcription time, RTF, peak RSS, and writes the full
transcript (segments + words) as JSON so timestamps can be checked by hand.

Usage (from project root):
  uv run python spike/asr_spike.py --audio "spike/clips/05 Cambridge Grammar for IELTS.mp3"
  uv run python spike/asr_spike.py --audio ... --engines mlx
"""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
import time
from datetime import datetime
from pathlib import Path

MLX_REPO = "mlx-community/whisper-large-v3-turbo"
FW_MODEL = "large-v3-turbo"


def peak_rss_gb() -> float:
    # macOS reports ru_maxrss in bytes.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9


def audio_duration(path: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(out.strip())


def run_mlx(audio: str, repeats: int) -> dict:
    import mlx_whisper  # imported here so one engine failing does not block the other

    # Download/cache happens on first transcribe call; time it with the first run.
    runs = []
    for i in range(1, repeats + 1):
        t0 = time.perf_counter()
        result = mlx_whisper.transcribe(audio, path_or_hf_repo=MLX_REPO, word_timestamps=True)
        elapsed = time.perf_counter() - t0
        runs.append({"run": i, "elapsed_s": round(elapsed, 2)})
    segments = [
        {
            "start": round(s["start"], 2),
            "end": round(s["end"], 2),
            "text": s["text"].strip(),
            "words": [
                {"start": round(w["start"], 2), "end": round(w["end"], 2), "word": w["word"]}
                for w in s.get("words", [])
            ],
        }
        for s in result["segments"]
    ]
    return {"engine": "mlx-whisper", "model": MLX_REPO, "runs": runs,
            "language": result.get("language"), "segments": segments, "peak_rss_gb": round(peak_rss_gb(), 2)}


def run_faster(audio: str, repeats: int) -> dict:
    from faster_whisper import WhisperModel

    t0 = time.perf_counter()
    model = WhisperModel(FW_MODEL, device="cpu", compute_type="int8")
    load_s = time.perf_counter() - t0

    runs = []
    segments = []
    language = None
    for i in range(1, repeats + 1):
        t1 = time.perf_counter()
        seg_iter, info = model.transcribe(audio, word_timestamps=True, beam_size=5)
        segments = [
            {
                "start": round(s.start, 2),
                "end": round(s.end, 2),
                "text": s.text.strip(),
                "words": [
                    {"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word}
                    for w in (s.words or [])
                ],
            }
            for s in seg_iter  # generator: consume it inside the timer
        ]
        language = info.language
        runs.append({"run": i, "elapsed_s": round(time.perf_counter() - t1, 2)})
    return {"engine": "faster-whisper", "model": FW_MODEL, "load_s": round(load_s, 2), "runs": runs,
            "language": language, "segments": segments, "peak_rss_gb": round(peak_rss_gb(), 2)}


def summarize(res: dict, duration: float) -> str:
    n_words = sum(len(s["words"]) for s in res["segments"])
    best = min(r["elapsed_s"] for r in res["runs"])
    return (
        f"{res['engine']}: lang={res['language']} segments={len(res['segments'])} words={n_words} "
        f"best={best:.2f}s RTF={best / duration:.3f} rss={res['peak_rss_gb']}GB runs={res['runs']}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--engines", nargs="+", default=["mlx", "faster"], choices=["mlx", "faster"])
    ap.add_argument("--repeats", type=int, default=2)
    args = ap.parse_args()

    duration = audio_duration(args.audio)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path("spike/out/asr") / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[audio] {args.audio}: {duration:.1f}s", flush=True)

    results = []
    for name in args.engines:
        print(f"[run] {name} ...", flush=True)
        try:
            res = run_mlx(args.audio, args.repeats) if name == "mlx" else run_faster(args.audio, args.repeats)
        except Exception as e:  # keep the other engine's result
            print(f"[error] {name}: {type(e).__name__}: {e}", flush=True)
            continue
        res["audio"] = args.audio
        res["audio_s"] = round(duration, 2)
        results.append(res)
        (out_dir / f"{name}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print("[result] " + summarize(res, duration), flush=True)
        print("[first segments]", flush=True)
        for s in res["segments"][:3]:
            print(f"  {s['start']:6.2f}-{s['end']:6.2f}  {s['text']}", flush=True)

    print(f"[done] {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
