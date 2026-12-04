# Progress

Live status of the project: what is done, what is next, and what is blocked. Requirements and backlog items are in [spec.md](spec.md). Model decisions and benchmarks are in [SPIKE.md](SPIKE.md). Last updated: 2026-11-28.

## Next actions

1. **Listen to the designed voice** (guide example 1 and two more) for accent, emotion and volume, and fill in the test table in the guide. The machine checks passed (SPIKE.md). *Owner.*
2. **Decide on live transcription latency** (about 25–30 s to the first result on this CPU): accept it, or use a smaller model for live results only. See spec section 9, item 11. *Owner.*
3. **Listen to the streamed TTS output** (`stream=true`, WAV and MP3) on a real clip, and check the sentence breaks sound natural. *Owner.*
4. **Check the MVP 1 reference voice by ear** (`f2f_02`, Face2Face sample) for a single speaker. *Owner.*

## Status by milestone

| Milestone | Status | Evidence / notes |
|---|---|---|
| MVP 0: model spike | Done | Qwen3-TTS 1.7B Base, bf16, x-vector. Decisions in [SPIKE.md](SPIKE.md). |
| MVP 1: speak with a fixed voice | Done | `POST /v1/tts`, `GET /v1/voices`, seed command. Tests pass. End to end on the real model. |
| MVP 2: create voices from uploads | Done | `POST`/`GET`/`DELETE /v1/voices`, validation, size limit. Real-model check passed. |
| MVP 3: streaming output | Done | `stream=true` on `POST /v1/tts`, WAV and MP3, one sentence at a time. 43 tests pass. Real-model check: first sentence in about 3.7 s, 4-sentence text in about 21 s (MP3). See [spec.md](spec.md) MVP 3. |
| MVP 4: speech to text | Done, with a latency limit | `POST /v1/asr` and `WS /v1/asr/stream`, faster-whisper. Real clip: file and stream 98.9% word match. Live results take about 25–30 s on this CPU. Details in [spec.md](spec.md) MVP 4 and [SPIKE.md](SPIKE.md). |
| MVP 5: voice design | Done (machine checks); listening check pending | `POST /v1/voices/design`. Design ~41–52 s, first speech after it ~19 s. Details in [spec.md](spec.md) and [SPIKE.md](SPIKE.md). | Describe a voice in words; saved as a reference clip. See [spec.md](spec.md) MVP 5 and the [voice design guide](guides/voice-design.md). Later items: Mac Studio model switching, Vietnamese, queue, cache. |

## Tooling and docs

| Item | Status | Where |
|---|---|---|
| OpenAPI docs (`/docs`, `openapi.json`) | Done | `docs/openapi.json`, regenerate with `scripts/export_openapi.py` |
| Gradio console: Speak, Voices, Audio tool, Transcript, Design | Done | `demo/app.py`, presets in `demo/design_samples.py` |
| Browser check of the Audio tool | Done | `spike/ui_check_audio_tool.py` |
| Automated tests (78) | Done | `tests/`, run with `uv run pytest` |
| Live transcription client | Done | `scripts/asr_stream_client.py` |
| Testing guide | Done | [TESTING.md](TESTING.md) |
| README (short) | Done | `README.md` |
| Developer tools list | Done | [spec.md](spec.md), section 7a |

## Done log

Newest first. Each entry is a finished piece of work.

- **2026-12-03:** MVP 6 implemented: `POST /v1/tts/batch` (list of texts in one voice, zip of files in order). Texts go to the model in batched calls of `TTS_BATCH_SIZE` (default 4), using `qwen_tts` batch mode. D8 in spec changed to allow batching. Benchmark script `scripts/bench_batch.py` compares one-at-a-time, 4 threads and batch. 88 tests pass (10 new). Not yet measured on the real model or the Mac Studio; run the benchmark there to set `TTS_BATCH_SIZE`.

- **2026-11-28:** MVP 5 done: `POST /v1/voices/design` (instruction + sample text → reference clip, method `design`). The design model loads only while designing; the TTS model is unloaded for that time. Real check: design 41 s, first speech after it 19 s, ASR recovers the sample text. 78 tests pass (15 new).
- **2026-11-28:** MVP 4 done: `POST /v1/asr` (file, timestamps, word timestamps, language) and `WS /v1/asr/stream` (live, partial and final events). faster-whisper engine, lazy load. Live results use a 15 s rolling window, because each Whisper call takes about 12 s on this CPU and shorter windows fell behind. Client sample `scripts/asr_stream_client.py`. 63 tests pass. Real clip: file vs stream 98.9% word match.
- **2026-11-28:** MVP 3 done: `stream=true` on `POST /v1/tts`. Text is split into sentences (`app/textsplit.py`), each sentence is generated in turn, and its audio is sent at once. WAV uses a streaming header; MP3 goes through one ffmpeg pipe. Validation runs before the response starts. The lock is released when the client disconnects. 13 new tests; real-model and live-server checks passed.
- **2026-11-28:** Documentation brought up to date: spec, testing guide, README, OpenAPI description. Spec "Current" line now points here.
- **2026-11-28:** Audio tool fixed. The player's time now drives Back, Forward, and Mark start/end, through an HTML5 player. Checked with a browser test.
- **2026-11-28:** Audio tool added to the console (upload, step, mark, preview, WAV/MP3 download). Helpers `probe_duration` and `cut` added to `app/audio.py`, with tests.
- **2026-11-28:** Field descriptions and examples improved in the OpenAPI spec, especially `ref_text`.
- **2026-11-28:** Gradio console added (Speak and Voices tabs). Tested against the live API.
- **2026-11-28:** README shortened. The original vision and terms moved to `docs/VISION.md`.
- **2026-11-28:** MVP 2 done: voice creation from uploads, get, delete, validation, size limit, real-model check.
- **2026-11-28:** ASR spike done (B4.1): mlx-whisper 0.33 RTF, faster-whisper 0.41 RTF. faster-whisper gave cleaner output on the test clip.
- **2026-11-28:** MVP 1 done: TTS API with a seeded voice, WAV and MP3 output, tests, real-model check.
- **2026-11-28:** MVP 0 closed: Qwen3-TTS chosen, bf16, x-vector. Reference clip `f2f_02` chosen from ASR metrics.

## Decisions log

| Date | Decision | Why | Where |
|---|---|---|---|
| 2026-11-28 | Qwen3-TTS 1.7B Base, bf16, x-vector | Quality judged good by owner; memory fits on the 16 GB Air | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | Speed deferred to Mac Studio | Owner accepts about 2.3× slower than real time for now | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | MLX not used for TTS now | Second runtime and quality re-check; revisit on Mac Studio | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | ICL mode deferred | Slower (3.4–4.3× real time) and needs transcripts | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | faster-whisper preferred for accuracy | Fewer repetition errors on the test clip | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | WAV is the default download and test format | Uncompressed; read directly by Whisper and the TTS pipeline | Audio tool |
| 2026-11-28 | Gradio for the console | Built-in audio upload and playback; already installed | `demo/app.py` |
| 2026-11-28 | faster-whisper is the ASR default (not mlx-whisper) | Fewer repetition errors on the spike clip; mlx is faster but repeats near the end | [SPIKE.md](SPIKE.md), spec D13 |
| 2026-11-28 | Live ASR uses a 15 s window | Each Whisper call costs about 12 s here; 3 s and 6 s windows fell behind and the connection dropped | [SPIKE.md](SPIKE.md) |
| 2026-11-28 | ASR is local only (no hosted Whisper) | Keeps audio on the machine; open decision 3 is answered for now | spec section 8, MVP 4 |

## Open decisions (owner)

- Next MVP: not decided. MVPs 0–5 are done (MVP 5 needs a listening check).
- Whether hosted Whisper (OpenAI) is allowed. Hosted sends audio to a third party.

## Known issues and risks

- **Speed:** TTS runs about 2.3× slower than real time on the M2. Accepted for now; revisit on the Mac Studio.
- **Reference voice `f2f_02`:** chosen by ASR metrics only. Single-speaker status not checked by ear.
- **Model licence:** the Qwen3-TTS licence for internal use is not yet checked on the model card.
- **Live transcription is slow to show results:** about 25–30 s to the first final, then batches about 15 s apart. Each Whisper call costs about 12 s on this CPU, whatever the length. Spec section 9, item 11.
- **Live transcription can drop trailing words:** the last few seconds may lose an outro the file endpoint returns (seen on the spike clip: "Thanks for listening.").
- **Word timestamps are slow:** the file endpoint runs at RTF about 1.0 with `word_timestamps=true`, against 0.44 without.
- **No maximum audio length for `/v1/asr`:** only the upload size limit applies.
- **Short clips can lose speech (file endpoint):** a 20 s excerpt of the spike clip lost the speech after the first segment; the full clip was fine. Not fixed. Tried a silent lead-in and VAD: neither is a safe fix. Details in [spec.md](spec.md) MVP 4.
- **Sentence splitting is not reliable.** Do not use `stream=true` for text with abbreviations, line breaks mid-sentence, unpunctuated lists, or ellipses; use `stream=false`. The gap table and the fix options are in [spec.md](spec.md), MVP 3 and section 9 (items 9–10).
- **Streaming TTS:** the engine (qwen_tts) has no true streaming generation, so streaming works per sentence. Time to first sound is about one sentence of generation (about 3.7 s measured). MVP 0 set no target for this, so the owner should decide if it is acceptable.
- **Streamed WAV length:** the header says "unknown length", so some players may not show the total duration.
- **mlx-whisper:** repeats a line and emits empty segments near the end of long audio. faster-whisper does not show this.
- **Deleting a voice mid-request:** a request already running for that voice can still finish. Acceptable for an internal tool.
- **Audio tool:** "Play from start" does not stop at the end time. Preview does.
- **Spike output folders:** many run folders under `spike/out/` are kept for reference. Clean up when space is needed.

## How to update this file

When you finish a task, do these three things:
1. Change its row in "Status by milestone" or "Tooling and docs".
2. Add one line at the top of "Done log" with the date.
3. Update "Next actions" if the next step changed.

When you make a decision, add it to "Decisions log" with the reason, and link to where the details are. Keep requirements in [spec.md](spec.md) and benchmarks in [SPIKE.md](SPIKE.md). This file only tracks status.
