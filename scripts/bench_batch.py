"""Compare three ways to ask for N sentences: one at a time, 4 parallel threads, and one batch request.

Usage (API already running):
    uv run python scripts/bench_batch.py --voice-id <id> [--url http://localhost:8000] [--count 8]

Uses only the standard library. Prints the wall time of each mode and the audio seconds produced.
Run it on the real server (Mac Studio) and compare with the TTS_BATCH_SIZE you set.
"""

from __future__ import annotations

import argparse
import io
import json
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor

SENTENCES = [
    "Good morning, everyone. Let's review the sprint goals before the standup.",
    "The deployment is planned for Friday, so please finish your pull requests today.",
    "Can you check the failing test in the payment module? It started after yesterday's merge.",
    "I will update the design document and share it with the team this afternoon.",
    "We need two more reviewers for the API change, and the deadline is next Tuesday.",
    "The client asked for a faster response time, so we will look at caching first.",
    "Please remember to log your hours in the tracker before you leave the office.",
    "Our new voice model sounds natural, but the long sentences still need a short pause.",
    "Let's meet at ten tomorrow to decide the scope for the next release.",
    "The bug was caused by a missing timeout, and the fix is already in review.",
    "Thanks for the feedback, I have added the missing examples to the guide.",
    "Before we start, does anyone have questions about the new onboarding process?",
    "The monitoring dashboard shows a small spike in errors every night at midnight.",
    "Our team will present the results at the all-hands meeting on Thursday afternoon.",
    "Please keep the meeting notes short, and put the action items at the top.",
    "The test environment is down for maintenance until noon, so plan your work around it.",
]


def post(url: str, body: dict) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=3600) as resp:
        return resp.read()


def audio_seconds(wav_bytes: bytes) -> float:
    with wave.open(io.BytesIO(wav_bytes)) as w:
        return w.getnframes() / w.getframerate()


def run_single(base: str, voice: str, texts: list[str]) -> float:
    total = 0.0
    for t in texts:
        total += audio_seconds(post(f"{base}/v1/tts", {"voice_id": voice, "text": t, "format": "wav"}))
    return total


def run_threads(base: str, voice: str, texts: list[str], workers: int = 4) -> float:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = pool.map(lambda t: post(f"{base}/v1/tts", {"voice_id": voice, "text": t, "format": "wav"}), texts)
        return sum(audio_seconds(r) for r in results)


def run_batch(base: str, voice: str, texts: list[str]) -> float:
    import zipfile

    data = post(f"{base}/v1/tts/batch", {"voice_id": voice, "texts": texts, "format": "wav"})
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return sum(audio_seconds(zf.read(name)) for name in zf.namelist())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--voice-id", required=True)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--count", type=int, default=8, help="number of sentences (max 16 in this script)")
    args = parser.parse_args()
    texts = SENTENCES[: min(args.count, len(SENTENCES))]

    modes = [
        ("one at a time", lambda: run_single(args.url, args.voice_id, texts)),
        ("4 parallel threads", lambda: run_threads(args.url, args.voice_id, texts)),
        ("one batch request", lambda: run_batch(args.url, args.voice_id, texts)),
    ]
    print(f"{len(texts)} sentences per mode, server {args.url}")
    for name, fn in modes:
        start = time.perf_counter()
        audio_s = fn()
        wall = time.perf_counter() - start
        print(f"{name:20s} wall {wall:7.1f} s   audio {audio_s:6.1f} s   wall/audio {wall / audio_s:4.2f}")


if __name__ == "__main__":
    main()
