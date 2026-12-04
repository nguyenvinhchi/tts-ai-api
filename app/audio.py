"""Audio helpers: normalize reference clips and encode TTS output (WAV / MP3) via ffmpeg."""

from __future__ import annotations

import asyncio
import contextlib
import io
import struct
import subprocess
from pathlib import Path
from typing import AsyncIterator

import numpy as np
import soundfile as sf

REF_SAMPLE_RATE = 24000
MIN_REF_S, MAX_REF_S = 10.0, 30.0


class AudioError(Exception):
    """The input audio could not be decoded or is not usable as a reference."""


def normalize_reference(src: Path, dst: Path) -> float:
    """Decode any ffmpeg-readable file to mono 24 kHz WAV at dst. Returns the duration in seconds."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(REF_SAMPLE_RATE), str(dst)],
        capture_output=True,
    )
    if proc.returncode != 0 or not dst.exists():
        raise AudioError(f"cannot decode audio: {proc.stderr.decode(errors='replace').strip()}")
    return sf.info(str(dst)).duration


def probe_duration(path: Path | str) -> float:
    """Length of any ffmpeg-readable file, in seconds."""
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise AudioError("cannot read audio length")
    return float(proc.stdout.strip())


def cut(src: Path | str, start: float, end: float, dst: Path) -> Path:
    """Cut [start, end) seconds from src into dst. Format follows dst's extension (.wav or .mp3).

    Output is mono 24 kHz, the same as voice references. -ss/-to come after -i for frame-accurate cuts.
    """
    if dst.suffix.lower() not in (".wav", ".mp3"):
        raise ValueError("dst must end in .wav or .mp3")
    codec = ["-codec:a", "libmp3lame", "-q:a", "4"] if dst.suffix.lower() == ".mp3" else ["-codec:a", "pcm_s16le"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
         "-ac", "1", "-ar", str(REF_SAMPLE_RATE), *codec, str(dst)],
        capture_output=True,
    )
    if proc.returncode != 0 or not dst.exists():
        raise AudioError(f"cannot cut audio: {proc.stderr.decode(errors='replace').strip()}")
    return dst


def write_wav(samples: np.ndarray, sample_rate: int, dst: Path) -> Path:
    """Write mono float samples to a 16-bit WAV file. Used for generated clips before normalizing them."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    sf.write(dst, np.asarray(samples, dtype=np.float32).squeeze(), sample_rate, subtype="PCM_16")
    return dst


def decode_pcm16k(src: Path | str) -> np.ndarray:
    """Decode any ffmpeg-readable file to mono float32 samples at 16 kHz (the ASR input format)."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-f", "f32le", "-ac", "1", "-ar", "16000", "pipe:1"],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise AudioError(f"cannot decode audio: {proc.stderr.decode(errors='replace').strip()}")
    return np.frombuffer(proc.stdout, dtype="<f4").copy()


def pcm16_to_float(data: bytes) -> np.ndarray:
    """Raw little-endian 16-bit PCM bytes to float32 samples in [-1, 1)."""
    if len(data) % 2:
        raise AudioError("PCM frame has an odd number of bytes; expected 16-bit samples")
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def check_reference_duration(duration_s: float) -> None:
    if not MIN_REF_S <= duration_s <= MAX_REF_S:
        raise AudioError(f"reference must be {MIN_REF_S:.0f}-{MAX_REF_S:.0f}s, got {duration_s:.1f}s")


def encode(samples: np.ndarray, sample_rate: int, fmt: str) -> bytes:
    """Encode mono float samples to 'wav' or 'mp3' bytes."""
    buf = io.BytesIO()
    sf.write(buf, np.asarray(samples, dtype=np.float32).squeeze(), sample_rate, format="WAV", subtype="PCM_16")
    wav_bytes = buf.getvalue()
    if fmt == "wav":
        return wav_bytes
    if fmt == "mp3":
        proc = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
             "-codec:a", "libmp3lame", "-q:a", "4", "-f", "mp3", "pipe:1"],
            input=wav_bytes, capture_output=True,
        )
        if proc.returncode != 0:
            raise AudioError(f"mp3 encode failed: {proc.stderr.decode(errors='replace').strip()}")
        return proc.stdout
    raise ValueError(f"unsupported format: {fmt}")


# ---- streaming --------------------------------------------------------------

READ_BLOCK = 16384  # bytes per read from ffmpeg's stdout


def _pcm16(samples: np.ndarray) -> bytes:
    """Float samples in [-1, 1] to little-endian 16-bit PCM bytes."""
    x = np.clip(np.asarray(samples, dtype=np.float32).squeeze(), -1.0, 1.0)
    return (x * 32767).astype("<i2").tobytes()


def wav_stream_header(sample_rate: int) -> bytes:
    """44-byte WAV header for mono 16-bit PCM with unknown length.

    Sizes are set to 0xFFFFFFFF, the usual "length unknown" marker for streamed WAV. Players read until the
    connection closes. Sample rate is fixed by the first sentence.
    """
    block_align = 2
    return struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 0xFFFFFFFF, b"WAVE",
        b"fmt ", 16, 1, 1, sample_rate, sample_rate * block_align, block_align, 16,
        b"data", 0xFFFFFFFF,
    )


async def stream_audio(chunks: AsyncIterator[tuple[np.ndarray, int]], fmt: str) -> AsyncIterator[bytes]:
    """Turn (samples, sample_rate) pieces into a byte stream in format fmt ('wav' or 'mp3').

    WAV is written piece by piece. MP3 goes through one ffmpeg process, so the encoder state carries across
    sentences. Audio is sent as soon as ffmpeg emits it. If generation fails after the first byte, the
    response stops early (the HTTP status is already sent); the error is raised here and logged.
    """
    try:
        if fmt == "wav":
            header_sent = False
            async for samples, sr in chunks:
                if not header_sent:
                    yield wav_stream_header(sr)
                    header_sent = True
                yield _pcm16(samples)
            return
        if fmt != "mp3":
            raise ValueError(f"unsupported format: {fmt}")
        async for piece in _mp3_stream(chunks):
            yield piece
    finally:
        # Releases the generation lock even when the client disconnects mid-stream.
        await chunks.aclose()


async def _mp3_stream(chunks: AsyncIterator[tuple[np.ndarray, int]]) -> AsyncIterator[bytes]:
    first_samples, sr = await chunks.__anext__()
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "pipe:0",
        "-codec:a", "libmp3lame", "-q:a", "4", "-f", "mp3", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )

    async def feed() -> None:
        try:
            proc.stdin.write(_pcm16(first_samples))
            await proc.stdin.drain()
            async for samples, _ in chunks:
                proc.stdin.write(_pcm16(samples))
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass  # ffmpeg exited; the reader reports its error
        finally:
            with contextlib.suppress(Exception):
                proc.stdin.close()

    writer = asyncio.create_task(feed())
    try:
        while block := await proc.stdout.read(READ_BLOCK):
            yield block
        await writer
        rc = await proc.wait()
        if rc != 0:
            err = (await proc.stderr.read()).decode(errors="replace").strip()
            raise AudioError(f"mp3 stream failed: {err}")
    finally:
        if not writer.done():
            writer.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await writer
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
