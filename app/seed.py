"""Add a reference clip as a voice (MVP 1 seed; the upload endpoint comes in MVP 2).

Usage:
  uv run python -m app.seed --audio spike/clips/candidates/face2face/f2f_02_2265s.mp3 \
      --name "Face2Face sample" --description "Male/female? see docs/SPIKE.md"
"""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path

from app import audio
from app.config import Settings
from app.store import DuplicateVoiceName, VoiceStore


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True, type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--description", default="")
    args = ap.parse_args()

    settings = Settings.from_env()
    store = VoiceStore(settings.data_dir)
    voice_id = str(uuid.uuid4())
    ref_path = store.voice_dir(voice_id) / "reference.wav"
    try:
        duration = audio.normalize_reference(args.audio, ref_path)
        audio.check_reference_duration(duration)
        voice = store.add(voice_id, args.name, str(ref_path), duration, args.description)
    except (audio.AudioError, DuplicateVoiceName) as e:
        if ref_path.exists():
            ref_path.unlink()
        print(f"error: {e}")
        return 1
    print(f"created voice {voice['id']} '{voice['name']}' ({duration:.1f}s) -> {ref_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
