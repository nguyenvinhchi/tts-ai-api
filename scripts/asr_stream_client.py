"""Sample client for live transcription (B4.8): streams a local audio file to /v1/asr/stream and prints events.

It converts the file to 16 kHz mono 16-bit PCM with ffmpeg, sends it in chunks, then sends {"type": "end"}.
Use --realtime to pace the audio at its real speed, as a microphone would.

Usage (API running on port 8000):
  uv run python scripts/asr_stream_client.py path/to/clip.mp3
  uv run python scripts/asr_stream_client.py clip.mp3 --url ws://localhost:8000 --word-timestamps --realtime
  uv run python scripts/asr_stream_client.py clip.mp3 --json-out finals.json

Requires ffmpeg and the `websockets` package (in the project dependencies).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import time
from pathlib import Path

import websockets

SAMPLE_RATE = 16000
CHUNK_S = 0.5  # send 0.5 s of audio per frame


def to_pcm16(path: Path) -> bytes:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


async def run(args: argparse.Namespace) -> list[dict]:
    pcm = to_pcm16(Path(args.audio))
    step = int(CHUNK_S * SAMPLE_RATE) * 2  # bytes per chunk (2 bytes per sample)
    query = f"?word_timestamps={'true' if args.word_timestamps else 'false'}"
    if args.language:
        query += f"&language={args.language}"

    finals: list[dict] = []
    started = time.perf_counter()
    async with websockets.connect(f"{args.url}/v1/asr/stream{query}", max_size=None) as ws:
        async def sender() -> None:
            for i in range(0, len(pcm), step):
                await ws.send(pcm[i:i + step])
                if args.realtime:
                    await asyncio.sleep(CHUNK_S)
            await ws.send(json.dumps({"type": "end"}))

        send_task = asyncio.create_task(sender())
        async for raw in ws:
            event = json.loads(raw)
            elapsed = time.perf_counter() - started
            if event["type"] == "final":
                finals.append(event)
                print(f"[{elapsed:6.1f}s] FINAL   {event['start']:7.2f}-{event['end']:7.2f}  {event['text']}")
            elif event["type"] == "partial":
                print(f"[{elapsed:6.1f}s] partial {event['start']:7.2f}-{event['end']:7.2f}  {event['text']}")
            elif event["type"] == "error":
                print(f"[{elapsed:6.1f}s] ERROR   {event.get('message')}")
        await send_task
    return finals


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("audio", help="Audio file to stream (any format ffmpeg reads)")
    p.add_argument("--url", default="ws://localhost:8000", help="API base URL, ws:// or wss://")
    p.add_argument("--language", default=None, help="Language code, e.g. en. Default: auto-detect")
    p.add_argument("--word-timestamps", action="store_true", help="Ask for per-word times in final events")
    p.add_argument("--realtime", action="store_true", help="Send audio at its real speed")
    p.add_argument("--json-out", default=None, help="Write the final events to this JSON file")
    args = p.parse_args()

    finals = asyncio.run(run(args))
    text = " ".join(f["text"] for f in finals)
    print(f"\n{len(finals)} final segments. Transcript:\n{text}")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(finals, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {args.json_out}")


if __name__ == "__main__":
    main()
