# TTS AI API

An internal API for text to speech with cloned voices. A client uploads a 10–30 second English clip (or describes a voice in words), then turns text into a WAV or MP3 in that voice. It runs locally on a Mac with Apple Silicon. **No authentication: internal use only.**

## Docs

- **Spec and plan:** [docs/spec.md](docs/spec.md)
- **API reference:** [docs/openapi.json](docs/openapi.json), or live at `http://localhost:8000/docs` while the API runs
- **Testing guide:** [docs/TESTING.md](docs/TESTING.md)
- **Model decisions and benchmarks:** [docs/SPIKE.md](docs/SPIKE.md)
- **Models (what to download, where to put them, env vars):** [docs/guides/models.md](docs/guides/models.md)
- **Demo console (test page and audio tool):** [docs/guides/demo-console.md](docs/guides/demo-console.md)
- **Voice design writing guide:** [docs/guides/voice-design.md](docs/guides/voice-design.md)
- **Progress (done and next):** [docs/PROGRESS.md](docs/PROGRESS.md)
- **Original vision:** [docs/VISION.md](docs/VISION.md)

## Setup

Requires Python 3.13, ffmpeg (`brew install ffmpeg`), and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

The first start downloads the TTS model (about 4 GB) into `~/.cache/huggingface/hub`. Later starts reuse it.

## Run

```bash
# 1. Add a voice from a clip (10–30 s, one English speaker)
uv run python -m app.seed --audio path/to/clip.mp3 --name "My voice"

# 2. Start the API (http://localhost:8000, docs at /docs)
uv run uvicorn app.main:app --port 8000 --log-config scripts/log_config.json

# 3. Optional: test console (http://localhost:7860)
uv run python demo/app.py
```

## Demo console

A web page for testing the API and cutting audio by hand. Start it with `uv run python demo/app.py`, then open http://127.0.0.1:7860.

- **Speak, Voices, Design, Transcript:** call the API, so the API must be running.
- **Audio tool:** upload a recording, find a part of it, check it by ear, and download the cut. It works without the API. Use it to prepare 10–30 s voice reference clips.

Full guide, including every tab and troubleshooting: [docs/guides/demo-console.md](docs/guides/demo-console.md).

## Test

```bash
uv run pytest
```

78 tests, about 2 seconds. They use a mock engine, so no model download and no GPU. They do not check audio quality or live latency. For manual checks on a live server and the console checklist, see [docs/TESTING.md](docs/TESTING.md).

## Deploy

Private use only, on one Mac (for example a Mac Studio) and your home network. No server deployment.

1. `uv sync`, and keep the model cache (`~/.cache/huggingface/hub`). Copy it if you move to another Mac.
2. Start the API:
   - This Mac only: `uv run uvicorn app.main:app --port 8000 --log-config scripts/log_config.json` (listens on `127.0.0.1`).
   - Other devices on your LAN: add `--host 0.0.0.0`, then use `http://<mac-ip>:8000`.
3. Keep the Mac's firewall on, and never port-forward this port to the internet. There is no authentication, so anyone on the network can create voices and generate speech.

## Use the API

Full request and response details are in `/docs` (or [docs/openapi.json](docs/openapi.json)).

```bash
# Health and voice list
curl localhost:8000/health
curl localhost:8000/v1/voices

# Create a voice from a clip (10–30 s)
curl -X POST localhost:8000/v1/voices -F name="Teacher" -F audio=@teacher.mp3

# Speak: returns the audio file
curl -X POST localhost:8000/v1/tts -H 'Content-Type: application/json' \
  -d '{"voice_id": "<id>", "text": "Good morning, everyone.", "format": "mp3"}' -o speech.mp3
```

**Endpoints**

| Method and path | Purpose |
|---|---|
| `GET /health` | Service health |
| `GET /v1/voices` | List voices |
| `POST /v1/voices` | Create a voice from an audio clip |
| `POST /v1/voices/design` | Create a voice from a text description |
| `GET /v1/voices/{id}` | Get one voice |
| `DELETE /v1/voices/{id}` | Delete a voice |
| `GET /v1/voices/{id}/audio` | Listen to a voice's reference clip |
| `POST /v1/tts` | Text to speech (one text) |
| `POST /v1/tts/batch` | Text to speech (many texts in one request, returns a zip) |
| `POST /v1/asr` | Transcribe an audio file |
| `WS /v1/asr/stream` | Live transcription |

**Options**

- **Streaming speech:** add `"stream": true` to `/v1/tts`. Audio arrives one sentence at a time (WAV or MP3). **Not recommended yet:** the sentence splitter is unreliable with abbreviations (`Dr.`, `p.m.`), line breaks, lists without end punctuation, or ellipses. Use `stream: false` for that text. See [docs/spec.md](docs/spec.md), MVP 3.
- **Voice design:** describes the voice instead of uploading a clip. It takes about 40–50 s, and the first speech after it is slower while the TTS model reloads. The `sample_text` must be 10–30 s when spoken. See [docs/guides/voice-design.md](docs/guides/voice-design.md).
- **Speech to text:** `POST /v1/asr` with `-F audio=@clip.mp3`. Add `word_timestamps=true` for per-word times.
- **Live transcription:** `WS /v1/asr/stream` takes binary 16 kHz mono 16-bit PCM frames, then `{"type": "end"}`. Results arrive about 25–30 s after speech on this CPU. Test with `uv run python scripts/asr_stream_client.py clip.mp3 --realtime` while the API runs.

Do not send many `/v1/tts` requests in parallel to speed things up. The server runs one inference at a time. Use `/v1/tts/batch` for many texts.

## Settings

Environment variables, read in `app/config.py`.

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `data` | Voice database and reference audio |
| `TTS_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | TTS model to load |
| `TTS_DEVICE` | `mps` | `mps` on Apple Silicon, `cpu` otherwise |
| `TTS_DTYPE` | `bfloat16` | Model precision |
| `TTS_BATCH_SIZE` | `4` | Texts per model call in `/v1/tts/batch` |
| `MAX_TEXT_CHARS` | `500` | Longest text accepted |
| `MAX_BATCH_ITEMS` | `100` | Most texts in one batch request |
| `MAX_UPLOAD_MB` | `25` | Largest accepted upload |
| `MAX_INSTRUCTION_CHARS` | `500` | Longest voice-design instruction |
| `VOICE_DESIGN_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` | Model for voice design (loaded only while designing) |
| `ASR_ENGINE` | `faster-whisper` | Speech-to-text engine (only this one for now) |
| `ASR_MODEL` | `large-v3-turbo` | Whisper model |
| `ASR_DEVICE` | `cpu` | Device for faster-whisper |
| `ASR_COMPUTE_TYPE` | `int8` | Precision |
| `ASR_STREAM_WINDOW_S` | `15` | Live transcription window |

## Maintain

- **After changing endpoints,** regenerate the API spec: `uv run python scripts/export_openapi.py`.
- **Spike scripts** in `spike/` are the benchmark and clip tools behind [docs/SPIKE.md](docs/SPIKE.md).
- **`data/`** holds voice audio and the voice database. It is not for version control.
