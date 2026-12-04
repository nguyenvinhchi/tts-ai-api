# MVP 0 — Model spike results

Status: **decided for MVP 1** — engine `Qwen/Qwen3-TTS-12Hz-1.7B-Base`, bfloat16, x-vector cloning. Quality approved by the owner on real clips. Speed is a known gap, deferred to the Mac Studio move (see Decision).
Machine: Apple M2, 16 GB, macOS 24.6. Python 3.13.2, torch 2.15.0 (MPS), qwen-tts 0.1.1.

## What was run

- Script: `spike/mvp0_clone_spike.py`
- Model: `Qwen/Qwen3-TTS-12Hz-1.7B-Base` (zero-shot cloning)
- Reference clip: synthetic macOS `say` voice, 8.7 s, with exact transcript (`spike/clips/smoke_say.mp3`). This is only a pipeline smoke test. It is **not** a valid clone-quality test: the clip is under the 10 s target and is not a real speaker.
- Target text: 2 sentences, about 8 s of audio.

## Results

| Dtype | Mode | Load | Gen time | Audio | RTF | Peak MPS mem | Peak RSS |
|---|---|---|---|---|---|---|---|
| float32 | icl | 384 s (first download) | 21.4 s | 7.1 s | 3.00 | 11.0 GB | 2.1 GB |
| float32 | xvec | — | 19.6 s | 7.8 s | 2.52 | 11.0 GB | 2.1 GB |
| bfloat16 | xvec, run 1 | 9.2 s | 23.6 s | 8.6 s | 2.73 | 5.2 GB | 1.3 GB |
| bfloat16 | xvec, run 2 | — | 20.3 s | 8.5 s | 2.39 | 5.2 GB | 1.3 GB |

RTF = generation time / audio duration. Lower is better; under 1.0 means faster than real time.

## Gate check

| Criterion | Target | Result | Pass? |
|---|---|---|---|
| Memory | under ~10 GB | 5.2 GB (bf16), 11 GB (fp32) | Pass with bf16 |
| Speed (RTF) | under ~1.0 | 2.4–3.0 | **Fail** |
| Clone quality | score 4+ | not scored yet | Pending |
| Streaming | first-chunk time | not tested | Pending |
| License | internal use OK | Apache 2.0 for the Qwen3-TTS package (per web search, verify on the model card) | Pending check |

## Interpretation

- Memory fits comfortably on the 16 GB Air with bf16.
- Speed is the blocker. At RTF about 2.5, a 30 s reply would take about 75 s to generate. That's too slow for interactive use on this setup.
- Changing dtype barely moved speed, so the bottleneck is likely the autoregressive generation running on PyTorch MPS, not memory bandwidth.
- Timings come from one clip and one text, with 1–2 runs each, so they are rough.

## Conclusion (MVP 0 closed)

| Question | Decision | Basis |
|---|---|---|
| Engine | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Output quality judged good by the owner on real clips |
| Precision | bfloat16 on MPS | 5.2–6.4 GB peak, half the float32 memory, same quality |
| Cloning mode | **x-vector** | About 2.3 RTF vs 3.4–4.3 for ICL, no transcript needed for upload. Owner judged overall quality good. |
| Reference (MVP 1) | `f2f_02_2265s` from `Face2Face_Upper-Intermediate_CD1.mp3`, 2265.3–2275.7 s | Chosen from ASR metrics, not by ear (see below) |
| Speed | Deferred to Mac Studio | Owner accepted about 2.3× slower than real time |
| MLX | Not adopted now | Revisit on Mac Studio |

**Why `f2f_02`:** of the five candidates, it has the highest Whisper confidence (average log-probability −0.11) and near-full speech coverage (0.98), and it starts on a clean sentence. Other candidates were close, so this is a reasonable pick, not a proven best. **Speaker purity is still unverified by ear.** The MVP 1 reference can be swapped at any time with `python -m app.seed`.

**Not yet verified:** formal clone-quality score (4+ target), streaming first-chunk time, and the model license for internal use (check the model card).

**ICL vs x-vector:** ICL is deferred. We can revisit it once the transcript pipeline is stable, and compare on the same clip.

Outputs: `spike/out/f2f_bf16/` (all five candidates, both modes).

## MVP 1 status

- Built: `/health`, `GET /v1/voices`, `POST /v1/tts` (WAV or MP3 download), seed script, SQLite voice store, single-flight generation, prompt cache per voice.
- Tests: 10 at MVP 1 (`uv run pytest`, mock engine). The count is now 31; see `docs/TESTING.md`.
- End to end with the real model: seeded `Face2Face sample`, one sentence, 200 response with a 5.5 s MP3 in about 15 s.

## Reference clips

### Face2Face candidates (`spike/clips/candidates/face2face/`)

| Clip | Time in source | Length | Whisper avg log-prob | Speech coverage |
|---|---|---|---|---|
| `f2f_01_175s` | 175.3–188.5 s | 13.2 s | −0.13 | 0.99 (starts "No, I don't.", may be a reply in dialogue) |
| `f2f_02_2265s` | 2265.3–2275.7 s | 10.3 s | −0.11 | 0.98 (**MVP 1 reference**) |
| `f2f_03_2378s` | 2378.1–2388.4 s | 10.3 s | −0.18 | 0.99 |
| `f2f_04_2832s` | 2832.6–2842.6 s | 10.0 s | −0.13 | 1.00 (starts mid-sentence) |
| `f2f_05_2941s` | 2941.0–2951.2 s | 10.1 s | −0.18 | 0.99 |


| Clip file (in `spike/clips/`) | Source | Range | Contains speech? | Notes |
|---|---|---|---|---|
| `05 Cambridge Grammar for IELTS.mp3` | original file (69.4 s) | full | yes, except 1.2–30 s | Source for the three clips below |
| `cg_a_16-28s.mp3` | `05 Cambridge…` | 16–28 s | **no speech detected** (ASR) | Owner heard good TTS output, but the clip may be music or non-speech. Check by ear. |
| `cg_b_29-41s.mp3` | `05 Cambridge…` | 29–41 s | yes | Speaker purity not verified |
| `cg_c_53-65s.mp3` | `05 Cambridge…` | 53–65 s | yes | Speaker purity not verified |
| `smoke_say.mp3` | macOS `say` synthetic | 8.7 s | yes (synthetic) | Pipeline test only, under 10 s |

Ranges are in seconds from the start of the source file. `cg_a`, `cg_b`, `cg_c` are only names for these three cuts; they aren't speaker or topic labels.

## Real-clip run (decision basis)

- Source: `spike/clips/05 Cambridge Grammar for IELTS.mp3`. Three 12 s candidate clips were cut (`cg_a_16-28s`, `cg_b_29-41s`, `cg_c_53-65s`). Speaker purity was not verified automatically; the owner judged the output quality good.
- Mode: x-vector only (no transcripts yet), bfloat16, 2 runs per clip.
- RTF 2.38–2.42 on all three clips, peak MPS memory 5.2–5.3 GB, peak RSS 1.1 GB.
- Output: `spike/out/cg_xvec_bf16/`.

## Decision

1. **Quality: pass** (owner judgement on real clips).
2. **Memory: pass** on the 16 GB Air with bf16.
3. **Speed: deferred.** RTF about 2.4 is too slow for real-time use, but the owner accepts this for now and will revisit on the Mac Studio. The MVP 1 design must not depend on speed, and the spec should note that generation is slower than real time.
4. **MLX: not adopted now.** Adding MLX means a second runtime and re-checking quality on converted weights. Revisit with the Mac Studio. (Whisper may still use MLX; see the ASR proposal in `docs/spec.md`.)
5. **ICL mode:** later, once transcripts exist. ICL may improve quality; compare against x-vector before switching.

## Next steps (updated)

1. Build MVP 1 with bf16 x-vector cloning.
2. Add transcripts to the clips and compare ICL vs x-vector quality.
3. Later: F5-TTS or another engine comparison, and streaming support check (needed for MVP 3).

## Model storage

Models are cached in `~/.cache/huggingface/hub`. See the "Model storage" section in `docs/spec.md` for sizes and how to reuse them.

## MVP 4 ASR spike (file transcription)

- Script: `spike/asr_spike.py`. Clip: `spike/clips/05 Cambridge Grammar for IELTS.mp3` (69.4 s).
- Engines: mlx-whisper (`mlx-community/whisper-large-v3-turbo`) and faster-whisper (`large-v3-turbo`, int8 on CPU).
- Word timestamps on. Language auto-detected (en).

| Engine | First run | Warm run | RTF (warm) | Peak RSS | Segments / words |
|---|---|---|---|---|---|
| mlx-whisper | 24.4 s (plus model download) | 23.1 s | 0.33 | 2.0 GB | 21 / 126 |
| faster-whisper | 28.2 s | 28.4 s | 0.41 | 3.4 GB | 13 / 107 |

Transcript quality:
- Both engines agree on almost all speech. Spot-checked lines are word-for-word the same, apart from punctuation and capitalization.
- **mlx-whisper** shows a repetition artifact near the end (about 63–69 s): "I'm going to read the book." repeats and there are empty segments. faster-whisper does not.
- Raw outputs: `spike/out/asr/20261128-123706/mlx.json` and `faster.json`.

Problem found: **no speech is detected from 1.2 s to 30 s**, in either engine, with or without VAD. The audio is at a normal level there (about -20 dB mean), so it's probably music, a non-speech section, or something Whisper skips. Its content hasn't been identified.
- This affects candidate clip `cg_a_16-28s.mp3`, which falls entirely inside that stretch. **Its contents need checking by ear.** The earlier TTS output from this clip sounded good to the owner, but that doesn't tell us whether the reference contains speech.
- Candidates `cg_b_29-41s.mp3` and `cg_c_53-65s.mp3` are in the speech region.

Decision: faster-whisper is more reliable on this clip, while mlx-whisper is faster. Engine choice to be settled with the streaming spike (B4.5) on longer, real clips.

## Previous next steps (superseded for speed)

1. **Try the MLX route** (`mlx-audio` with a quantized Qwen3-TTS build). A third-party README reports a large speed gain on a 16 GB M1, but that's unverified here.
2. **Try the 0.6B model**, if a Base variant exists, to compare speed against quality.
3. **Score clone quality** by listening to `spike/out/smoke_bf16/*.wav` and `spike/out/smoke/*.wav`, once real 10–30 s English-learning clips replace the synthetic one.
4. **Repeat the spike with F5-TTS and one more engine** (CosyVoice or Chatterbox), using the same script pattern, so we compare engines with the same clips and text.
5. **Check streaming support** in the engine API, which the MVP 3 plan depends on.

## Open items

- Real reference clips needed: 10–30 s, English, with exact transcripts. Put them in `spike/clips/` with matching `.txt` files.
- Listening scores go in `spike/out/<run>/scores.md` (not created yet).

## MVP 4 streaming and file checks (2026-11-28)

Measured on the M2, CPU, faster-whisper `large-v3-turbo`, int8. Scripts were in-process, with the model already cached.

**Cost per call does not depend on input length.** Whisper always encodes a 30 s window, so short inputs cost as much as long ones:

| Input | Time | RTF | Note |
|---|---|---|---|
| 3 s buffer | 12.5 s | 4.2 | first run after load |
| 6 s buffer | 12.5 s | 2.1 | same cost as 3 s |
| 69 s file, no word timestamps | 30.4 s | 0.44 | about 10 s per 30 s window |
| 69 s file, word timestamps | 69.4 s | 1.01 | word alignment adds about 2.3× |

Model load: about 2 s from cache.

**Live streaming.** Re-transcribing every 3 s, or 6 s, falls behind real time and the WebSocket dropped with a keepalive timeout. A 15 s window keeps up. The window is set by `ASR_STREAM_WINDOW_S`.

**Quality** (spike clip `05 Cambridge Grammar for IELTS.mp3`, 69.4 s, streamed in real time with a 15 s window, word timestamps on):
- Word-level match with the file transcript: 98.9%. No overlapping finals.
- First final at about 28 s wall time, then batches about 15 s apart.
- The stream ends at 63.8 s. The file run also has "Thanks for listening." (63.7–68.6 s) and "You" (68.6 s). The streaming call did not produce them. Both look like outro hallucinations on trailing audio, so the file run may be the one that is wrong.

**Short-clip problem (found while building the Transcript tab):** the first 20 s of the spike clip gave only "Recording 3" from the file endpoint. The full file transcribes the same speech. Tests: a 1 s silent lead-in did not help; VAD (`vad_filter=True`) recovered the excerpt but dropped 1–33 s of the full clip, so it was rejected. Whisper may be skipping a 30 s window. The spike's note "no speech from 1.2 to 30 s" is probably this bug, not missing speech.

**Open:** a smaller model for live results only would cut the latency. Not tested, because it needs a new model download. Decision in spec section 9, item 11.

Raw outputs: `spike/out/` is not used for these; the run logs are in the session scratchpad.

## MVP 5 voice design check (2026-11-28)

Model: `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` (Apache-2.0), bf16 on MPS. Instruction and sample from [guides/voice-design.md](guides/voice-design.md): "Female, 30s, calm and warm, British accent, medium pace, for a classroom lesson." with sample S1 (31 words).

| Step | Result |
|---|---|
| Design (POST /v1/voices/design) | 201, clip 12.08 s, 41 s wall time |
| Health during/after | TTS unloaded after design (`tts_loaded: false`), VoiceDesign unloaded (`design_loaded: false`) |
| First TTS after design | 200, 19 s (includes TTS reload) |
| Duplicate name | 409 |
| ASR on designed clip | Sample text recovered almost word for word |
| ASR on TTS output | "Please open page 12 and read it aloud." |
| Median pitch, designed clip | 182 Hz (p25 154, p75 206) |
| Median pitch, TTS output | 200 Hz (p25 171, p75 213) |

Not checked: accent, emotion, volume (need listening). Pitch fits "female", but one clip is not a test of the instruction words.
