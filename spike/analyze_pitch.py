"""Estimate F0 over time to find speaker-consistent windows (rough male/female split)."""
import sys
import numpy as np
import librosa

src = sys.argv[1]
y, sr = librosa.load(src, sr=16000, mono=True)
f0, voiced, _ = librosa.pyin(y, fmin=70, fmax=400, sr=sr, frame_length=1024, hop_length=320)
times = librosa.times_like(f0, sr=sr, hop_length=320)
# per 1-second bins: median voiced F0
for s in range(int(len(y) / sr)):
    m = (times >= s) & (times < s + 1) & voiced
    v = f0[m]
    med = f"{np.median(v):6.1f}" if len(v) > 5 else "   nan"
    print(f"{s:3d}s  F0={med} Hz  voiced={m.sum():3d}")
