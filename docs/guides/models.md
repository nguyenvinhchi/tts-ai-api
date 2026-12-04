# Models guide

Which models the API needs, what each one is for, where they live, and which environment variables to set. The API downloads models from Hugging Face on first use and then reads them from a local cache. No account or token is needed; all models are public.

## 1. Which models you need

| Model | Needed for | Required? | Size |
|---|---|---|---|
| `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Speech from text, and voice creation from a clip (`/v1/tts`, `/v1/tts/batch`, `POST /v1/voices`) | **Yes** | about 4.2 GB |
| `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | Speech to text (`/v1/asr`, `WS /v1/asr/stream`). The default `ASR_MODEL=large-v3-turbo` resolves to this repo. | **Yes**, if you use ASR | about 1.5 GB |
| `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` | Creating a voice from a text description (`POST /v1/voices/design`) | Only for voice design | about 4.2 GB |

Notes:

- The Base model is also used for the test console (`demo/app.py`) and `app.seed`.
- The VoiceDesign model is loaded only while designing. The TTS model is unloaded during that time, so the RAM needs are not additive.
- Silero VAD (used by faster-whisper to skip silence) ships inside the `faster-whisper` package. No separate download.
- `ffmpeg` is not a model, but the API needs it for audio conversion: `brew install ffmpeg`.

**Total:** about 5.7 GB with TTS and ASR only, about 10 GB with voice design too.

## 2. Where the models go

Models are stored in the Hugging Face cache:

```
~/.cache/huggingface/hub/
  models--Qwen--Qwen3-TTS-12Hz-1.7B-Base/
  models--mobiuslabsgmbh--faster-whisper-large-v3-turbo/
  models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign/      (only if you use voice design)
```

You do not need to place files by hand. Start the API once with internet access and each model downloads on first use. To use a different location, set `HF_HOME` (see below). The cache folder then becomes `$HF_HOME/hub`.

The cache folder can contain other models from other projects. The API only reads the three above.

## 3. Get the models (first setup)

Easiest: let the API download them on first use.

```bash
uv sync
uv run uvicorn app.main:app --port 8000
# First /v1/tts or /v1/asr call downloads and loads the model. This can take minutes.
```

Or download ahead of time (for example, before going offline):

```bash
uv run python -c "from huggingface_hub import snapshot_download as d; \
d('Qwen/Qwen3-TTS-12Hz-1.7B-Base'); \
d('mobiuslabsgmbh/faster-whisper-large-v3-turbo'); \
d('Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign')"
```

Check that they are there:

```bash
ls ~/.cache/huggingface/hub | grep -E "Qwen|mobiuslabs"
```

## 4. Copy models to another Mac

Copy the `models--*` folders, not the whole cache, so you move only what the API uses:

```bash
# On the old Mac
cd ~/.cache/huggingface/hub
tar czf ~/tts-models.tgz models--Qwen--Qwen3-TTS-12Hz-1.7B-Base \
  models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign \
  models--mobiuslabsgmbh--faster-whisper-large-v3-turbo

# On the new Mac (same path, or any folder if you set HF_HOME)
mkdir -p ~/.cache/huggingface/hub
tar xzf ~/tts-models.tgz -C ~/.cache/huggingface/hub
```

Copy the voice data too if you want to keep existing voices. That is `data/` in the project (see section 6).

## 5. Environment variables

Set these in your shell, or in a `.env`-style file you load yourself. The app reads them from the environment.

### Where models are stored

| Variable | Default | Set it when |
|---|---|---|
| `HF_HOME` | `~/.cache/huggingface` | You want the models on another disk, or in a shared folder. Example: `export HF_HOME=/Volumes/Models/hf` |
| `HF_HUB_OFFLINE` | unset | You want the API to use only local files, with no network calls. Set to `1`. Loading then fails fast if a model is missing. |

### Which models to load

| Variable | Default | Set it when |
|---|---|---|
| `TTS_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Almost never. Keep the default. |
| `VOICE_DESIGN_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` | Almost never. Keep the default. |
| `ASR_MODEL` | `large-v3-turbo` | Only if you want a different Whisper model. |
| `ASR_ENGINE` | `faster-whisper` | Keep the default. It is the only engine for now. |

### Where models run

| Variable | Default | Meaning |
|---|---|---|
| `TTS_DEVICE` | `mps` | Apple GPU. Use `mps` on Apple Silicon (Mac Studio, M-series Mac). Use `cpu` if `mps` fails. |
| `TTS_DTYPE` | `bfloat16` | Model precision. Keep the default on Apple Silicon. |
| `ASR_DEVICE` | `cpu` | Device for speech to text. Keep the default. |
| `ASR_COMPUTE_TYPE` | `int8` | Speech-to-text precision. Keep the default. |

### Where data is stored

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `data` (project folder) | Voice database (`voices.db`) and reference audio. Not model files. |

### Example: Mac Studio, models on an external drive

```bash
export HF_HOME=/Volumes/Models/hf
export TTS_DEVICE=mps
export ASR_DEVICE=cpu
export HF_HUB_OFFLINE=1          # optional: no network once the models are downloaded
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 6. Troubleshooting

- **First request takes minutes:** the model is downloading or loading. Check progress in the server log.
- **`HF_HUB_OFFLINE=1` and the request fails:** a model is missing from the cache. Check the folder names in section 3, or unset `HF_HUB_OFFLINE` and run once online.
- **Out of memory:** the VoiceDesign model is loaded only while designing. Avoid running voice design and large batches at the same time.
- **`mps` error on startup:** set `TTS_DEVICE=cpu`. It is much slower.
- **Voice design first speech is slow:** expected. The TTS model reloads after designing (about 19 s).
