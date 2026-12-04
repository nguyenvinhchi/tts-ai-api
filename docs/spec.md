# TTS AI API — Spec, Backlog and MVPs

Status: draft v0.2 · Scope: internal use only, no auth · Source vision: [VISION.md](VISION.md)

**Live status:** see [PROGRESS.md](PROGRESS.md) for what is done, what is next, and the open decisions. This spec holds the requirements and plan.

## 1. Goal

An internal HTTP API that turns text into speech in a chosen voice. Voices come from:
- **Zero-shot cloning (first):** a client uploads a 10–30 s clip (mostly English-learning or movie clips in MP3).
- **Voice design from text (later):** the voice is described in text, no audio needed.
- **Stored voice (later, combined with design):** a designed voice is saved and reused like a cloned one.

Output is a WAV or MP3 file to download, or an audio stream for clients that don't want to manage temp files.

## 2. Decisions

| # | Topic | Decision |
|---|---|---|
| D1 | Voice method (MVP) | Zero-shot cloning from an uploaded clip |
| D2 | Language (MVP) | English only. Vietnamese is a later milestone. |
| D3 | Clip length | 10 s to 30 s. Reject shorter or longer clips with 400. |
| D4 | Input quality | The API does no denoising. It only decodes, resamples to mono and checks duration. |
| D5 | Input formats | MP3, WAV, M4A, FLAC, decoded with ffmpeg. |
| D6 | Output | `format=wav` or `format=mp3`, either as a download or as a stream (`stream=true`). |
| D7 | Reference transcript | Optional `ref_text`. If missing, use auto-transcription (Whisper), added in MVP 2 if the model needs it for quality. |
| D8 | Concurrency | One model, one inference call at a time, others queue. A call may carry several texts (batch speech, MVP 6): the texts of a batch go to the model in chunks of `TTS_BATCH_SIZE`, one batched call per chunk. No parallel GPU/MPS jobs across calls. Lock is taken per chunk. |
| D9 | Stack | Python 3.11+, FastAPI, uvicorn, SQLite for metadata, files on disk for audio. ffmpeg for conversion. |
| D10 | Model | Behind a `TTSEngine` interface. Qwen3-TTS is the first adapter. Others are tested in the spike. |
| D11 | Consent | Only clone voices you have permission to use. Internal policy, not enforced by code. |
| D12 | Speed (TTS) | Not a gate for the MVP. Qwen3-TTS bf16 runs slower than real time on the M2 (RTF about 2.4). Revisit on the Mac Studio. |
| D13 | Speech to text (ASR) | Whisper family behind an `ASREngine` interface. **Default: faster-whisper** (chosen in the MVP 4 spike: mlx-whisper was faster but repeated a line near the end of the clip; see `docs/SPIKE.md`). mlx-whisper can be added later as another adapter. |
| D14 | Streaming ASR | Whisper is not natively streaming. The server buffers incoming audio into windows, emits partial results and then final segments. Expect a few seconds of latency. |
| D15 | ASR output | Segments with start/end in seconds, and optional word-level timestamps. Language auto-detected unless the client sets it. |

### Reference clip requirements (for cloning)

- **Length:** 10–30 s (D3). Shorter clips are rejected; the 12 s clips used in the spike are within range.
- **Speech:** one speaker, speaking English, for the whole clip. Music, laughter, applause, or a second voice in the clip reduce clone quality.
- **Audio:** any ffmpeg-readable format (D5). Noise is not removed (D4), so pick the cleanest clip you can. Compressed MP3 from study material is fine.
- **Transcript:** needed for ICL mode (`ref_text`). The exact words spoken. Not needed for x-vector mode.
- **Checks before use:** run ASR on the clip (e.g. `spike/asr_spike.py`). If it finds no speech, reject the clip.

## 3. Functional requirements

**FR-1 Voice list.** `GET /v1/voices` returns id, name, description, language, method, created_at, duration.

**FR-2 Create voice.** `POST /v1/voices` (multipart): `audio` (file), `name` (required), `description` (optional, free text), `ref_text` (optional). Returns 201 with the voice. The audio is normalized and stored with the metadata. Validation: duration 10–30 s, decodable audio, unique name.

**FR-3 Get and delete voice.** `GET /v1/voices/{id}`, `DELETE /v1/voices/{id}`.

**FR-4 Text to speech.** `POST /v1/tts` with JSON `{voice_id, text, format: "wav"|"mp3", stream: false}`.
- `stream=false`: return the full file with the right `Content-Type` and `Content-Disposition`.
- `stream=true`: return a chunked audio response that starts before generation finishes, if the engine supports it. Otherwise stream after generation.

**FR-5 Health.** `GET /health` reports model loaded, device, and queue length.

**FR-6 Errors.** JSON errors with a code and message: 400 bad audio, 404 unknown voice, 413 text too long, 422 invalid request, 503 model not loaded.

**FR-7 Configuration.** Environment variables: `TTS_ENGINE`, `TTS_DEVICE` (mps/cpu), `ASR_ENGINE`, `ASR_MODEL`, `DATA_DIR`, `MAX_TEXT_CHARS`.

**FR-8 Speech to text (file).** `POST /v1/asr` (multipart): `audio` (file, any format ffmpeg reads), `language` (optional, e.g. `en`), `word_timestamps` (optional, default false). Returns JSON:
```json
{"language": "en", "duration_s": 12.0,
 "segments": [{"start": 0.0, "end": 3.2, "text": "...",
               "words": [{"start": 0.0, "end": 0.4, "word": "Good"}]}]}
```

**FR-9 Speech to text (streaming).** `WS /v1/asr/stream`. The client sends binary chunks of 16 kHz mono 16-bit PCM (raw audio, no header). The server sends JSON events:
- `{"type": "partial", "text": "...", "start": 3.0, "end": 5.1}`: may change; for display only.
- `{"type": "final", "start": 0.0, "end": 3.2, "text": "...", "words": [...]}`: stable; safe to store.
- `{"type": "error", ...}` on bad input.
The client sends `{"type": "end"}` (text frame) to flush and receives remaining finals, then the socket closes. Timestamps are measured from the start of the stream.

Streaming is a best-effort approach on top of Whisper, so it is less accurate than the file endpoint. The owner should check quality on real clips.

## 4. Non-functional requirements

- Runs on a MacBook Air M2 16GB with one model loaded at a time.
- Same code runs on a Mac Studio M2 64GB. Only config changes, such as a larger model name.
- Output sample rate and format are the same across engines.
- Clear, short logs for each request: voice id, text length, generation time, real-time factor.
- No cloud dependency at runtime. Models are downloaded once. See "Model storage" below.

## 4a. Model storage

All models are fetched through Hugging Face Hub and cached on disk. They are downloaded once and reused.

- **Location:** `~/.cache/huggingface/hub` (Hugging Face default). Override with the `HF_HOME` environment variable.
- **Current models:**

| Model | Used for | Size on disk |
|---|---|---|
| `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | TTS (voice cloning) | about 4.2 GB |
| `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` | Voice design (MVP 5), loaded only while designing | about 4.2 GB |
| `mlx-community/whisper-large-v3-turbo` | ASR on MLX | about 1.5 GB |
| `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | ASR on CTranslate2 (faster-whisper's `large-v3-turbo` alias) | about 1.5 GB |

- **Reuse:** a model is only downloaded if its cache is missing. To run offline later, set `HF_HUB_OFFLINE=1`; loading then fails fast if a model is missing instead of trying the network.
- **Moving to the Mac Studio:** copy `~/.cache/huggingface/hub` to the same path on the new machine, or set `HF_HOME` to a shared location. Otherwise the first start downloads about 7 GB.
- **Cleanup:** delete a model's `models--<org>--<name>` folder to free space. It will re-download the next time it's needed.
- **Config:** the app should log the resolved cache path and model names on startup, so the location is always visible.

## 5. API sketch

```
GET    /health
GET    /v1/voices
POST   /v1/voices                 multipart: audio, name, description?, ref_text?
GET    /v1/voices/{id}
GET    /v1/voices/{id}/audio            the reference clip (WAV); for a designed voice, the clip of sample_text
DELETE /v1/voices/{id}
POST   /v1/tts                    json: voice_id, text, format, stream
POST   /v1/tts/batch              (MVP 6) json: voice_id, texts[], format; returns a zip, 001.wav, 002.wav, ... in order
POST   /v1/voices/design          (MVP 5) json: name, instruction, sample_text
POST   /v1/asr                    multipart: audio, language?, word_timestamps?
WS     /v1/asr/stream             binary PCM in, JSON partial/final events out
```

## 6. Data model

```
voices
  id           text (uuid)
  name         text, unique
  description  text
  language     text ("en")
  method       text ("clone" | "design")
  design_instruction text, nullable (the instruction, for method "design")
  ref_text     text, nullable
  ref_path     text (data/voices/{id}/reference.wav)
  duration_s   real
  created_at   text (ISO 8601)
```

Files: `DATA_DIR/voices/{id}/reference.wav` (mono, 24 kHz, normalized).

## 7. Architecture

```
client ──HTTP──> FastAPI routes
                   │
                   ├── VoiceStore (SQLite + files)
                   ├── AudioIO (ffmpeg: decode/normalize, probe length, cut ranges, encode WAV/MP3)
                   ├── TTSService (asyncio lock, queue, per-voice prompt cache)
                   │      └── TTSEngine (interface)
                   │            ├── QwenTTSEngine   (first)
                   │            └── other engines   (spike)
                   └── ASRService (asyncio lock, stream buffer)
                          └── ASREngine (interface)
                                ├── WhisperEngine   (mlx-whisper on Mac, faster-whisper fallback)
                                └── StreamBuffer    (windowing, partial/final logic)

Clients of the API:
  Gradio console (demo/app.py) ──HTTP──> same API (Speak, Voices tabs)
  Gradio console Audio tool ──────────> local ffmpeg helpers (no API call)
  Browser check (spike/ui_check_audio_tool.py) ──> console, Playwright
```

## 7a. Developer tools and docs (built)

| What | Where | How to use |
|---|---|---|
| API reference (Swagger UI) | `/docs`, `/redoc` on the running API | Open in a browser |
| OpenAPI file for sharing | `docs/openapi.json` | Regenerate with `uv run python scripts/export_openapi.py` after endpoint changes |
| Test console | `demo/app.py` (Gradio, port 7860) | `uv run python demo/app.py`. Tabs: Speak, Voices, Audio tool, Transcript |
| Audio tool | Console tab "Audio tool" | Upload, move the player, mark start and end, preview, download WAV or MP3 |
| Design tab | Console tab "Design" | Pick a preset sample (10 worked examples and 8 A/B pairs from the guide), or build an instruction from dropdowns. Design a voice and hear a preview. Presets: `demo/design_samples.py` |
| Transcript tab | Console tab "Transcript" | Upload audio, pick a language, get the transcript, segment table and `.srt` (calls `POST /v1/asr`). Live streaming is not in the console yet |
| Browser check | `spike/ui_check_audio_tool.py` | Needs the API and console running; drives headless Chromium |
| Automated tests | `tests/` (78 tests, mock engines) | `uv run pytest` |
| Live transcription client | `scripts/asr_stream_client.py` | `uv run python scripts/asr_stream_client.py clip.mp3 --realtime` (API running) |
| Testing guide | `docs/TESTING.md` | Manual checks, console checklist, model checks, listening rubric |
| Model spike scripts | `spike/mvp0_clone_spike.py`, `spike/asr_spike.py`, `spike/transcribe_long.py`, `spike/pick_candidates.py` | See `docs/TESTING.md` section 4 |
| Vision and terms | `docs/VISION.md` | Original project vision, zero-shot and fine-tuning terms |

## 8. MVPs

### MVP 0 — Model spike (1–2 days, gate for everything else)

Goal: pick the engine by measurement, not by reputation.

Tasks:
- S0.1 Set up Python env on the M2 (PyTorch with MPS, or MLX if the model supports it).
- S0.2 Load Qwen3-TTS. Record peak memory, load time, and real-time factor for a 2-sentence English text.
- S0.3 Zero-shot clone 3 reference clips (10 s, 20 s, 30 s; one MP3 from English-learning material, one movie clip). Listen and score similarity and clarity 1–5.
- S0.4 Repeat S0.2–S0.3 with F5-TTS and one of CosyVoice / Chatterbox.
- S0.5 Check whether the engine supports streaming output. Record time to first chunk.
- S0.6 Check each model's license for internal use.

Exit criteria: one engine is chosen, with memory under about 10 GB, RTF under about 1.0, and a score of 4 or more on clarity. Write the result in `docs/SPIKE.md`.

### MVP 1 — Speak with a fixed voice

**Status: done.** Built and tested (10 tests pass). End to end verified with the real model: see `docs/SPIKE.md` (MVP 1 status). Run it with `uv run uvicorn app.main:app`, after seeding a voice with `uv run python -m app.seed --audio <clip> --name <name>`.

Goal: an end-to-end call that returns audio. One reference voice is seeded from a file.

Backlog:
- B1.1 Project skeleton: FastAPI app, config, logging, `/health`.
- B1.2 `TTSEngine` interface and the chosen engine adapter (from MVP 0).
- B1.3 AudioIO: ffmpeg wrapper to convert output to WAV and MP3.
- B1.4 `TTSService` with a single-flight lock.
- B1.5 `POST /v1/tts` with `format`, `stream=false` only.
- B1.6 Seed script: put one reference clip into the voices table.
- B1.7 `GET /v1/voices` (returns the seeded voice).
- B1.8 Tests: TTS happy path with a mock engine, 404 on unknown voice, 413 on long text.

Done when: `curl` gets a playable WAV and MP3 from a seeded voice on the M2.

### MVP 2 — Create voices from uploaded audio

**Status: done.** 31 tests pass (MVP 1 and 2 API tests plus audio helpers). Real-model check: upload an MP3, generate speech, delete the voice, and a too-short clip is rejected (400). Notes:
- `ref_text` is stored but not used yet. The engine runs x-vector mode, so it doesn't need a transcript. ICL can use it later (see `docs/SPIKE.md`).
- Auto-transcription (B2.7) was not needed, so it's not built.
- Upload size is capped by `MAX_UPLOAD_MB` (default 25), returning 413.
- A voice deleted while a request for it is in flight can still finish that request.

Goal: clients can clone a voice and reuse it.

Backlog:
- [x] B2.1 `VoiceStore` with SQLite schema.
- [x] B2.2 AudioIO: decode any supported format, mono, 24 kHz, normalize, measure duration.
- [x] B2.3 `POST /v1/voices` with validation (duration 10–30 s, unique name, decodable, size limit).
- [x] B2.4 `GET /v1/voices/{id}` and `DELETE /v1/voices/{id}`. Delete removes the files and the cached prompt.
- [x] B2.5 `POST /v1/tts` accepts `voice_id` for any stored voice.
- [x] B2.6 Optional `ref_text`, stored only.
- [-] B2.7 Whisper auto-transcription: skipped (not needed for x-vector mode).
- [x] B2.8 Tests: MP3 and WAV upload, too short, too long, bad file, empty file, duplicate name, size limit.
- [x] B2.9 Quality check: uploaded clip used end to end on the real model. Listening check still with the owner.

Done when: upload a 15 s movie clip as MP3, then generate WAV and MP3 with it, and delete the voice cleanly.

### MVP 3 — Streaming output

**Status: done.** `stream=true` on `POST /v1/tts`, for WAV and MP3. 43 tests pass (13 new in `tests/test_stream.py`). Notes:
- The engine has no true streaming generation (`qwen_tts` only simulates streamed text input). B3.2 therefore uses sentence-level streaming: each sentence is generated in turn and sent when ready.
- **Use `stream=true` only for text whose sentences split correctly.** The splitter is not yet reliable enough for general text. Known gaps are listed below. Until they are fixed, do not use streaming for text that contains them.

**Known gaps in sentence splitting (MVP 3, to fix later).** Checked by running `split_sentences` on each case:

| Case | Example input | Current output | Effect |
|---|---|---|---|
| Abbreviations | `Dr. Lee joins at 3 p.m. today.` | `Dr.` / `Lee joins at 3 p.m.` / `today.` | Fragments are generated alone; prosody and meaning suffer |
| Line wraps inside a sentence | `The release is planned for\nthursday.` | split at the newline | A sentence is cut mid-thought |
| Text with no end punctuation (lists, notes, titles) | `buy milk\nwash car` | one piece per line | Short, unnatural pieces |
| No punctuation at all | `Let me check the logs and then get back` | one piece, no streaming gain | Time to first audio equals the full generation |
| Ellipses | `Well... I think so.` | `Well...` / `I think so.` | Fragment too short to carry intonation |
| Closing quote or bracket after the stop | `She said "Stop." Then she left.` | not split after `"Stop."` | Two sentences generated as one |
| Non-English text | any | unknown | Not tested; the spec is English only (D2) |

Each sentence is generated on its own, so intonation and loudness may reset at each seam. Pauses between sentences are not added. Neither has been measured by ear.
- Real-model check: first sentence about 3.7 s after the request (MP3, voice already cached); the first request for a voice also builds its prompt (about 7 s more). A 4-sentence text took about 21 s in total.
- Target time to first audio: none was set in MVP 0, so the owner should judge the 3.7 s figure by listening.
- Errors after the first byte cannot change the HTTP status. The stream stops early and the error is logged.
- Non-streaming `stream=false` is unchanged (one generation over the whole text).

Goal: clients can stream audio instead of downloading files.

Backlog:
- [x] B3.1 `stream=true` on `POST /v1/tts` returns a chunked response.
- [x] B3.2 Engine streaming path: not available in `qwen_tts`, so sentence-level streaming is used (see notes).
- [x] B3.3 MP3 streaming via an ffmpeg pipe. WAV streaming with a streaming header (length marked unknown).
- [x] B3.4 Long text: split into sentences, generate in order, and send each one. The text limit still applies.
- [x] B3.5 Test with a client that reads the stream without saving a file (`test_wav_stream_has_header_and_all_audio` reads the body in memory; the live check saved a file only to verify it).

Done when: a client plays audio while it is still being generated, and the first audio arrives in an acceptable time (target set in MVP 0).

### MVP 4 — Speech to text

**Status: done, with a known limit on live latency.** File and live transcription both work. 63 tests pass (21 new: `tests/test_asr.py`, `tests/test_asr_stream.py`). Notes:
- Engine: faster-whisper `large-v3-turbo`, int8, CPU. Loads on the first request (about 2 s once the files are cached). Config: `ASR_ENGINE`, `ASR_MODEL`, `ASR_DEVICE`, `ASR_COMPUTE_TYPE`, `ASR_STREAM_WINDOW_S`.
- **Live latency is high on this machine.** Each Whisper call costs about 10–12 s on the M2 CPU, whatever the input length, because the encoder always works on a 30 s window. So live results come in batches about 15 s of audio apart, and the first batch arrives about 25–30 s after speaking starts. Small windows (3 s, 6 s) fall behind real time and the connection drops, so the window is 15 s (`ASR_STREAM_WINDOW_S`). This is a limit of the model and hardware, not a bug. A smaller model for streaming only would cut it, but that needs an owner decision and a new model download.
- Real-model check on the 69 s spike clip (`spike/clips/05 Cambridge Grammar for IELTS.mp3`), streamed in real time: word-level match with the file transcript 98.9%, final segments contiguous, no overlaps. The stream ends about 5 s early because Whisper, given only the last 13 s, drops the outro "Thanks for listening." that the file run produced. That phrase is probably a hallucination on trailing audio.
- Word timestamps are costly: the file call with `word_timestamps=true` ran at RTF 1.01 (69 s in 69 s). Without them it ran at RTF 0.44. Plan for this when using word timestamps on long files.
- Unknown language codes give 422 for files. Over WebSocket they give a generic `transcription failed` error (the language is not validated before the stream starts).
- No maximum audio length for `/v1/asr` yet (only `MAX_UPLOAD_MB`). Long files will take a long time.

Goal: transcribe audio with timestamps, from files first, then from a live stream. Independent of TTS, so it can run after MVP 2 if you want it earlier.

Backlog:
- [x] B4.1 ASR spike: run mlx-whisper and faster-whisper on the M2 with a 60 s English clip. Record RTF, memory, word-timestamp output. Pick the default engine. (Spike done; faster-whisper chosen.)
- [x] B4.2 `ASREngine` interface (`app/engines/asr_base.py`) and the faster-whisper adapter (`app/engines/whisper_fw.py`).
- [x] B4.3 `POST /v1/asr` (FR-8) with `word_timestamps` and language options.
- [x] B4.4 Tests: segment timestamps monotonic, empty and silent audio, non-English language passed through, unsupported language 422.
- [x] B4.5 Streaming spike: rolling window instead of overlapping 2–5 s windows (`app/asr_stream.py`). Stable segments become final and their audio is dropped; the rest stay partial. Window 15 s (see notes: short windows cannot keep up).
- [x] B4.6 `WS /v1/asr/stream` (FR-9) with partial and final events and the `end` flush. Query parameters: `language`, `word_timestamps`.
- [x] B4.7 Tests: stream a file with a test client and check contiguous finals (mock engine). Real-model comparison with the file endpoint: see notes (98.9% word match).
- [x] B4.8 Client sample: `scripts/asr_stream_client.py` streams a local file in 0.5 s frames (`--realtime` to pace it) and prints events.

Done when: a local MP3 gets a timestamped transcript from `/v1/asr`, and the same audio streamed over WebSocket produces final segments with timestamps close to the file result. **Met**, with the latency and outro limits above.

Known limits to fix later (see also section 9):
- Live latency: about 25–30 s to the first final on this CPU. A smaller streaming model or a faster device would help.
- Word timestamps make file transcription about 2.3× slower.
- No maximum audio length for uploads.
- **Short clips can lose speech.** On a 20 s excerpt of the spike clip, the file endpoint returned only "Recording 3" and dropped the speech that follows (4.66–20 s). The same samples inside the full 69 s file were transcribed. A 1 s silent lead-in did not fix it. VAD fixed the excerpt but dropped 1–33 s of the full clip (word match 69%), so it is not used. The likely cause is Whisper skipping a 30 s window after a short first segment. Fixing it needs decode-option tests (e.g. `no_speech_threshold`, `condition_on_previous_text`) on several labelled clips.
- Language errors on the WebSocket are not specific.
- Hosted Whisper (open decision 3) was not used: all transcription is local.

### MVP 5 — Voice design

**Status: done.** 78 tests pass (mock engines). Real-model check passed on 2026-11-28 (Apache-2.0 model, downloaded 4.2 GB). Measured on the M2:
- Design request: 41–52 s (loads VoiceDesign, generates a 12–15 s clip, unloads it).
- First speech request after a design: 19–20 s (includes reloading the TTS model, about 13 s).
- Designed clip "Female, 30s, calm and warm, British accent…": median pitch 182 Hz (female range). The TTS output from that voice: 200 Hz. ASR on the clip recovers the sample text almost word for word.
- Accent and emotion were not checked (needs listening).
- Notes:
- Model switching: one model at a time. A design request unloads the TTS model, loads VoiceDesign, generates the clip, unloads VoiceDesign. The TTS model reloads on the next speech request. Design requests and speech requests wait for each other (same lock).
- The ASR model (CPU) is not unloaded; it is a separate model.
- Config: `VOICE_DESIGN_MODEL`, `MAX_INSTRUCTION_CHARS` (500).

**In one line:** you describe a voice in words, and the server makes a voice you can use with `/v1/tts`. No recording is needed.

**Who this is for:** you want a new voice (for example a teacher or a guide) and have no clip of anyone to clone.

#### How it works

1. The client sends three things: a `name`, an `instruction` (how the voice should sound) and a `sample_text` (words the new voice will speak once, to make the reference clip).
2. The **VoiceDesign** model (`Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign`) speaks `sample_text` in the described voice. This is a different model from the Base model we use for cloning now. Its output is a reference clip.
3. The server checks the clip is 10–30 s long (the same rule as uploads) and saves it as a normal voice with `method: "design"`. The instruction is stored with it.
4. From then on, `POST /v1/tts` uses the saved clip like any cloned voice (Base model, x-vector). Nothing else changes for the client.

**Why save the clip instead of describing the voice on every request?** The design model samples its output, so the same instruction gives a slightly different voice each time. Saving the clip makes the voice the same every time you use it. The instruction is kept only as a note, so you can see how the voice was made.

**Length matters.** The clip must be 10–30 s, so `sample_text` needs enough words (roughly 25–40 words at a normal pace). The server rejects a clip outside that range, the same as an upload. The guide lists sample texts with word counts.

#### Writing instructions and samples

Good results depend on the instruction and the sample text. [docs/guides/voice-design.md](guides/voice-design.md) has the word lists for gender, age, pace, emotion, volume and context, a sample-text library with word counts, ten worked examples, and a test procedure. Start there before you design a voice.

#### API (planned)

```
POST /v1/voices/design     json: name, instruction, sample_text   → 201 voice (method "design")
```

Example:

```bash
# 1. Make the voice (takes a while: it generates the reference clip)
curl -X POST localhost:8000/v1/voices/design -H 'Content-Type: application/json' -d '{
  "name": "Calm British teacher",
  "instruction": "Female, 30s, calm and warm, British accent, medium pace, clear words",
  "sample_text": "Good morning, everyone. Let'\''s look at today'\''s lesson together. Read the first paragraph, then tell me the main idea in one sentence. Take your time, and ask if anything is unclear."
}'

# 2. Use it like any other voice
curl -X POST localhost:8000/v1/tts -H 'Content-Type: application/json' \
  -d '{"voice_id": "<id from step 1>", "text": "Please open page twelve.", "format": "mp3"}' -o teacher.mp3
```

Responses: 201 (voice made, with `duration_s` of the reference clip); 400 (generated clip is not 10–30 s, so change `sample_text`); 409 (name already used); 413 (`sample_text` too long); 422 (missing or empty fields, or instruction too long); 503 (VoiceDesign model not available or failed).

#### Open points

- **Licence:** `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` is Apache-2.0 on its model card (checked). The Base model is also Apache-2.0.
- **Speed:** each design request loads a 4 GB model and reloads the TTS model afterwards. Expect tens of seconds per design. Measure on the real model.
- **Quality:** a designed voice is cloned again from its own clip. Check by ear that the saved voice keeps the instruction (accent, age, pace) through `/v1/tts`. Method: [docs/guides/voice-design.md](guides/voice-design.md), section 7.
- **Schema:** the voices table has a nullable `design_instruction` column (section 6). Existing databases are migrated on start.

#### Later (not scheduled)

- Keep both models loaded on the Mac Studio 64 GB (config switch, so no reload is needed).
- Vietnamese voices and text.
- Request queue with a visible length and timeout.
- Cache of generated audio by (voice, text, format).

### MVP 6 — Batch speech

Goal: generate many sentences in one voice (for example, the audio for a list of English learning cards) faster than one request per sentence.

Why not parallel client threads: the server runs one inference at a time (D8). Four client threads only queue, so they give no speedup. The speedup comes from one model call for several texts. `qwen_tts` `generate_voice_clone` takes a list of texts and one shared voice prompt (batch mode), so the GPU works on several texts in one pass.

Design:
- `POST /v1/tts/batch`: JSON `voice_id`, `texts` (1 to `MAX_BATCH_ITEMS`, default 100), `format` (`wav` or `mp3`). Returns a zip with `001.<fmt>`, `002.<fmt>`, ... in the order of `texts`.
- Each text must be within `MAX_TEXT_CHARS` (default 500). Validation runs before any audio is made, so a bad text gives 413 and nothing is generated.
- Texts are split into chunks of `TTS_BATCH_SIZE` (default 4). Each chunk is one engine call. The generation lock is taken per chunk, so a single `/v1/tts` request can run between chunks.
- Engines without `synthesize_batch` are called once per text. The mock engine in the tests and any future adapter still work.
- The whole batch is generated before the response is sent. For a long list this can take minutes. The client should set a long timeout.

Done when: batch output has one file per text, in order, with the same audio as single requests (checked by ear on a few cards); `scripts/bench_batch.py` shows the wall time of one batch against sequential and 4-thread requests on the target machine.

Status: implemented with 10 mock-engine tests (order, chunking, fallback, 404/413/422, mp3, lock released). **Not yet measured on the real model or the Mac Studio.** Speedup and batch size are open until `scripts/bench_batch.py` is run there.

## 9. Open questions

1. Should `ref_text` be required, or should auto-transcription always run? (Decide after MVP 0.)
2. Maximum text length per request, and whether long text is always split.
3. Preferred default output format when the client doesn't say.
4. Target latency for streaming, to be set after the MVP 0 measurements.
5. ~~Which engine wins the MVP 0 spike.~~ Resolved: Qwen3-TTS 1.7B Base, bf16, x-vector (see `docs/SPIKE.md`).
6. ASR: should streaming be a priority over file transcription? (Streaming is harder and less accurate.)
7. ASR: do you need Vietnamese transcription? Whisper supports it, but quality should be checked.
8. ASR: should the streaming input accept compressed audio (e.g. Opus from a browser) instead of raw PCM?
9. TTS streaming: how should sentences be split? Options: an abbreviation list, a language-aware splitter (e.g. a sentence-segmentation library), or a split on clause length when no punctuation exists. See the gap table in MVP 3. Until this is decided, `stream=true` is for clean, punctuated text only.
10. TTS streaming: should pauses or crossfades be added between sentences, and does the seam sound natural? Needs a listening check.
11. ASR live latency: use a smaller Whisper model for live results only (new download, lower accuracy), or accept the current ~25–30 s? Measured in MVP 4 (see that section).
12. ASR upload limit: set a maximum audio length for `/v1/asr`, or only the size limit?
