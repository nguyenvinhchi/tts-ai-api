# Testing guide

How to check the API, the console, and the model work. Run commands from the project root.

## 1. Automated tests (run first)

```bash
uv run pytest
```

- 78 tests, about 2 seconds.
- `tests/test_api.py`: the MVP 1 behaviour (health, voice list, speech in WAV and MP3, errors).
- `tests/test_voices.py`: the MVP 2 behaviour (create from WAV or MP3, validation, duplicates, size limit, get, delete).
- `tests/test_stream.py`: the MVP 3 behaviour (streamed WAV and MP3, sentence order, 404 and 413 before the stream starts, lock released on early close).
- `tests/test_asr.py`: MVP 4 file transcription (timestamps, words on request, language, silence, bad or oversize upload) and the WebSocket (contiguous finals, errors).
- `tests/test_design.py`: MVP 5 voice design (saved as a voice, 10–30 s check, 409/413/422/503 errors, model switching order, health flags).
- `tests/test_asr_stream.py`: the streaming logic on its own (commit rule, buffer cap, finish).
- `tests/test_audio.py`: the audio helpers used by the Audio tool (probe length, cut WAV and MP3 ranges, reject bad input).
- They use a **mock engine**, so no model is downloaded and nothing runs on the GPU. They check the API around the model, not the audio quality.

Not covered by tests: real-model transcription quality and live latency. Check those on a real clip (section 5 below).

## 2. Manual API checks (live server)

Start the API with a small upload limit so the 413 check is quick:

```bash
MAX_UPLOAD_MB=1 uv run uvicorn app.main:app --port 8000
```

The first start loads the model, which takes a while. Wait until `curl localhost:8000/health` returns `"status":"ok"`.

Set a shell variable for the examples:

```bash
API=localhost:8000
```

| # | Check | Command | Expected |
|---|---|---|---|
| 1 | Health | `curl $API/health` | 200, `"status":"ok"` |
| 2 | List voices | `curl $API/v1/voices` | 200, `{"voices": [...]}` |
| 3 | Create from a 10–30 s clip | `curl -X POST $API/v1/voices -F name="check-1" -F audio=@clip.mp3` | 201, voice JSON with `duration_s` |
| 4 | Clip too short | same, with a 5 s file | 400, `reference must be 10-30s` |
| 5 | Not audio | same, with a `.txt` file renamed `.mp3` | 400 |
| 6 | Duplicate name | repeat check 3 with the same name | 409 |
| 7 | Upload too big | a file over 1 MB | 413 |
| 8 | Missing name | `curl -X POST $API/v1/voices -F audio=@clip.mp3` | 422 |
| 9 | Get one voice | `curl $API/v1/voices/<id>` | 200 |
| 10 | Unknown voice | `curl $API/v1/voices/nope` | 404 |
| 11 | Speak (WAV) | `curl -X POST $API/v1/tts -H 'Content-Type: application/json' -d '{"voice_id":"<id>","text":"Hello there."}' -o out.wav` | 200, `out.wav` plays |
| 12 | Speak (MP3) | same with `"format":"mp3"` | 200, `out.mp3` plays |
| 13 | Text too long | `"text"` with more than 500 characters | 413 |
| 14 | Stream (WAV) | `curl -N -X POST $API/v1/tts -H 'Content-Type: application/json' -d '{"voice_id":"<id>","text":"Hello there. How are you?","stream":true}' -o stream.wav` | 200, `stream.wav` plays; the first sentence is written before the rest is generated |
| 14b | Stream (MP3) | same with `"format":"mp3","stream":true` | 200, `stream.mp3` plays |
| 14c | Stream, unknown voice | `"stream":true` with `"voice_id":"nope"` | 404 before any audio is sent |
| 15 | Delete | `curl -X DELETE $API/v1/voices/<id>` | 204, then check 10 gives 404 |
| 16 | Design a voice | `curl -X POST $API/v1/voices/design -H 'Content-Type: application/json' -d '{"name":"check-design","instruction":"Female, 30s, calm and warm, British accent, medium pace.","sample_text":"Good morning, everyone. Let us look at today'\''s lesson together. Open your book to page twelve, read the first paragraph, and tell me the main idea in one sentence."}'` | 201 after about 40–50 s; `method` is `design`; `duration_s` 10–30 |
| 17 | Speak with the designed voice | `POST /v1/tts` with its `voice_id` | 200; the first request takes about 20 s (TTS reload) |
| 18 | Design with a bad clip length | a `sample_text` of a few words | 400 (clip not 10–30 s); nothing saved |

Clean up the test voices after the run (check 15). Check 3 creates a real voice in `data/`.

Expected output length: a sentence of about 10 words gives about 3–6 s of audio.

The interactive docs at `http://localhost:8000/docs` let you run the same calls from a browser.

## 3. Console (Gradio)

The console calls the API over HTTP, so it also tests the endpoints.

```bash
uv run python demo/app.py          # http://localhost:7860
```

Automated browser check of the Audio tool (needs the API and the console running; uses a headless Chromium already in the Playwright cache):

```bash
uv run python spike/ui_check_audio_tool.py --audio "spike/clips/Face2Face_Upper-Intermediate_CD1.mp3"
```

It moves the player, presses Mark start, Forward, Back and Mark end, and prints the field values. A screenshot goes to `spike/out/ui_audio_tool.png`.

Set `API_URL` if the API is elsewhere, for example `API_URL=http://mac-studio.local:8000`. Set `DEMO_PORT` to change the console port.

Checklist:
- [ ] The status line at the top says `API ok` with the engine name.
- [ ] **Voices** tab: create a voice from a clip, and it appears in the table and in the Speak dropdown.
- [ ] **Speak** tab: pick the voice, generate WAV, and play it. Repeat with MP3.
- [ ] **Voices** tab: delete the test voice. It disappears from the table and the dropdown.
- [ ] Creating with a 5 s clip shows an error message, not a crash.
- [ ] **Audio tool** tab: upload a clip, and the length appears.
- [ ] **Design** tab: pick a sample from the list, check the fields fill in and the 'Listen for' note shows. Press Design voice (about 45 s). The preview plays with the new voice. Then try 'Build an instruction', and an A/B pair against each other.
- [ ] **Transcript** tab: upload a clip and press Transcribe. The summary, transcript, segment table and `.srt` download appear. Try the language dropdown and the word-timestamps box.
- [ ] Back and Forward move the player itself by the step size, and the Position field follows. They stop at 0 and at the end.
- [ ] Mark start and Mark end copy the player's current time (not the typed position). Read position from player copies it too.
- [ ] The clip hint turns green only for 10–30 s.
- [ ] Preview plays the selected range. An invalid range (end before start) shows an error.
- [ ] Download in WAV and in MP3. Both files play and have the selected length.

## 4. Model checks (spike scripts)

These use the real model and take minutes. Run them when you change the engine, the dtype, or the device.

**Voice cloning quality and speed** (`spike/mvp0_clone_spike.py`):

```bash
uv run python spike/mvp0_clone_spike.py --refs spike/clips/candidates/face2face/f2f_02_2265s.mp3 \
  --repeats 1 --modes xvec --dtype bfloat16 --out-dir spike/out/check
```

- Output WAVs and `results.json` go to `spike/out/check/`.
- Check the `RTF` value in the log. The current baseline is about 2.3 (lower is faster; above 1 is slower than real time).
- Check the `mps` memory in the log. The baseline is about 5–6 GB.
- Listen to the WAV and compare it with the reference clip. Record the result in `docs/SPIKE.md`.

**Speech to text** (`spike/asr_spike.py`, MVP 4 work):

```bash
uv run python spike/asr_spike.py --audio "spike/clips/05 Cambridge Grammar for IELTS.mp3"
```

Writes JSON transcripts to `spike/out/asr/<timestamp>/`.

**Reference clip checks:**
- `spike/pick_candidates.py` cuts 10–15 s speech-only windows from a transcript. Always listen before using a clip, because the picker can't tell speakers apart.
- A clip must contain speech. Check it with the ASR spike before you use it as a reference.

## 5. Listening checks

Audio quality is judged by ear. Use this list for each new voice or model change:

1. Clear words, with no mumbling or cut-off endings.
2. Voice matches the reference clip: similar pitch, gender, and accent.
3. No glitches, clicks, or long silences.
4. Sounds natural for the sentence (rhythm and stress).

Rate each item 1–5 and write the scores and the clip names in `docs/SPIKE.md`.

## 6. Before a release

- [ ] `uv run pytest` passes (78 tests).
- [ ] Manual checks 1–15 pass on a live server.
- [ ] Console checklist passes, including the Audio tool.
- [ ] Browser check of the Audio tool passes (`spike/ui_check_audio_tool.py`). If Chromium is missing, run `uv run playwright install chromium`.
- [ ] One spike run on a new reference clip, listened to.
- [ ] `docs/openapi.json` regenerated if endpoints changed (`uv run python scripts/export_openapi.py`).

## Notes

- The first model run downloads about 4 GB into `~/.cache/huggingface/hub`. Later runs reuse it. See `docs/spec.md`.
- Test voices and their audio are stored in `data/`. Delete the ones you created when you finish.
