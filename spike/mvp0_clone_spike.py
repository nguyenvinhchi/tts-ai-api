"""MVP 0 spike: zero-shot voice cloning with Qwen3-TTS on Apple Silicon.

Measures, per reference clip and per cloning mode (icl / xvec):
  - voice-clone prompt build time
  - generation time, audio duration, real-time factor (RTF = gen / audio)
  - peak process RSS and MPS driver memory

Usage (from project root):
  uv run python spike/mvp0_clone_spike.py --refs spike/clips/a.mp3 spike/clips/b.mp3

Reference clips: 10-30 s, any format ffmpeg can read. For ICL mode, put the exact
transcript of each clip in a sibling .txt file (same name, e.g. a.txt). Without it,
only xvec mode runs for that clip.

Outputs go to spike/out/<timestamp>/ as WAV files plus results.json.
"""

from __future__ import annotations

import argparse
import json
import resource
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

DEFAULT_TEXT = (
    "Hi, I'm testing how this voice sounds. "
    "We have a sprint planning meeting at ten o'clock, so please check your tickets before then."
)


def normalize_ref(src: Path, dst: Path) -> float:
    """Decode any input to mono 24 kHz WAV and return its duration in seconds."""
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "24000", str(dst)],
        check=True,
    )
    return sf.info(str(dst)).duration


def peak_rss_gb() -> float:
    # macOS reports ru_maxrss in bytes.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e9


def mps_mem_gb() -> float | None:
    if torch.backends.mps.is_available() and hasattr(torch.mps, "driver_allocated_memory"):
        return torch.mps.driver_allocated_memory() / 1e9
    return None


def sync(device: str) -> None:
    if device == "mps":
        torch.mps.synchronize()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refs", nargs="+", required=True, help="reference audio files")
    ap.add_argument("--model", default="Qwen/Qwen3-TTS-12Hz-1.7B-Base")
    ap.add_argument("--device", default="mps", choices=["mps", "cpu"])
    ap.add_argument("--dtype", default="float32", choices=["float32", "float16", "bfloat16"],
                    help="float32 is the safe default on MPS; try bfloat16 later for speed/memory")
    ap.add_argument("--text", default=DEFAULT_TEXT)
    ap.add_argument("--language", default="English")
    ap.add_argument("--repeats", type=int, default=2, help="runs per clip/mode; run 1 includes warm-up")
    ap.add_argument("--modes", nargs="+", default=["icl", "xvec"], choices=["icl", "xvec"])
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out_dir or f"spike/out/{stamp}")
    out_dir.mkdir(parents=True, exist_ok=True)
    dtype = getattr(torch, args.dtype)

    print(f"[load] model={args.model} device={args.device} dtype={args.dtype}", flush=True)
    t0 = time.perf_counter()
    model = Qwen3TTSModel.from_pretrained(args.model, device_map=args.device, dtype=dtype)
    load_s = time.perf_counter() - t0
    print(f"[load] done in {load_s:.1f}s, rss={peak_rss_gb():.2f} GB, mps={mps_mem_gb()} GB", flush=True)

    results = {
        "started": stamp,
        "model": args.model,
        "device": args.device,
        "dtype": args.dtype,
        "language": args.language,
        "text": args.text,
        "load_s": round(load_s, 2),
        "runs": [],
    }

    for ref_in in args.refs:
        ref_in_path = Path(ref_in)
        ref_wav = out_dir / f"ref_{ref_in_path.stem}.wav"
        ref_dur = normalize_ref(ref_in_path, ref_wav)
        transcript_file = ref_in_path.with_suffix(".txt")
        ref_text = transcript_file.read_text(encoding="utf-8").strip() if transcript_file.exists() else None
        print(f"\n[ref] {ref_in_path.name}: {ref_dur:.1f}s, transcript={'yes' if ref_text else 'no'}", flush=True)
        if not 10 <= ref_dur <= 30:
            print(f"[ref] warning: duration {ref_dur:.1f}s is outside the 10-30 s target", flush=True)

        for mode in args.modes:
            if mode == "icl" and not ref_text:
                print(f"[skip] icl for {ref_in_path.name}: no .txt transcript", flush=True)
                continue
            xvec = mode == "xvec"

            t1 = time.perf_counter()
            prompt = model.create_voice_clone_prompt(
                ref_audio=str(ref_wav),
                ref_text=None if xvec else ref_text,
                x_vector_only_mode=xvec,
            )
            sync(args.device)
            prompt_s = time.perf_counter() - t1
            print(f"[prompt] {ref_in_path.name} mode={mode} built in {prompt_s:.2f}s", flush=True)

            for rep in range(1, args.repeats + 1):
                t2 = time.perf_counter()
                wavs, sr = model.generate_voice_clone(
                    text=args.text,
                    language=args.language,
                    voice_clone_prompt=prompt,
                )
                sync(args.device)
                gen_s = time.perf_counter() - t2

                audio = np.asarray(wavs[0]).squeeze()
                audio_s = len(audio) / sr
                rtf = gen_s / audio_s if audio_s > 0 else float("nan")
                out_wav = out_dir / f"{ref_in_path.stem}__{mode}__run{rep}.wav"
                sf.write(str(out_wav), audio, sr)

                run = {
                    "ref": ref_in_path.name,
                    "ref_duration_s": round(ref_dur, 2),
                    "mode": mode,
                    "run": rep,
                    "prompt_s": round(prompt_s, 3),
                    "gen_s": round(gen_s, 3),
                    "audio_s": round(audio_s, 3),
                    "rtf": round(rtf, 3),
                    "peak_rss_gb": round(peak_rss_gb(), 2),
                    "mps_mem_gb": None if mps_mem_gb() is None else round(mps_mem_gb(), 2),
                    "wav": str(out_wav),
                }
                results["runs"].append(run)
                print(
                    f"[gen] {ref_in_path.name} {mode} run{rep}: gen={gen_s:.2f}s audio={audio_s:.2f}s "
                    f"RTF={rtf:.2f} rss={run['peak_rss_gb']}GB mps={run['mps_mem_gb']}GB -> {out_wav.name}",
                    flush=True,
                )

    results_path = out_dir / "results.json"
    results_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[done] results: {results_path}", flush=True)
    print("[next] listen to the WAVs and score clarity and similarity 1-5 in spike/out/<run>/scores.md", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
