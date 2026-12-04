# Demo console guide

The demo console is a web page (Gradio) for testing the API and cutting audio files by hand. Use it to try voices, design new ones, check transcripts, and prepare clips for voice creation.

It is a client of the API. Speak, Voices, Design and Transcript call the API over HTTP, so the API must be running. The Audio tool works on its own: it cuts files locally with ffmpeg.

## 1. Start it

```bash
# Terminal 1: the API
uv run uvicorn app.main:app --port 8000

# Terminal 2: the console
uv run python demo/app.py
```

Open **http://127.0.0.1:7860**. The console listens on this Mac only.

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `API_URL` | `http://localhost:8000` | Where the API runs. Example: `API_URL=http://mac-studio.local:8000 uv run python demo/app.py` |
| `DEMO_PORT` | `7860` | Port for the console |

The header shows the API status when the page loads: `API ok · engine … · idle/busy`, or `API not reachable`. If it shows not reachable, start the API and reload the page.

## 2. Tabs at a glance

| Tab | Needs the API? | Use it to |
|---|---|---|
| **Speak** | Yes | Turn text into speech with a saved voice. Listen and download WAV or MP3. |
| **Voices** | Yes | Create a voice from an uploaded clip, list voices, delete voices. |
| **Design** | Yes | Describe a voice in words and create it. Preview it on a fixed sentence. |
| **Audio tool** | No | Upload a recording, find a part of it, cut it, and download the cut. |
| **Transcript** | Yes | Upload audio and get the text with timestamps, and an `.srt` subtitle file. |

## 3. Speak

1. Pick a voice in **Voice**. Press **Refresh voices** if a new voice is missing.
2. Type English text (the server limit is 500 characters by default).
3. Choose **Format** (`wav` or `mp3`), then press **Generate**.
4. Listen in **Result**, or download it from the player.

Generation takes a few seconds to a minute, depending on the length of the text.

## 4. Voices

**Create a voice**

1. Fill in **Name** and **Description**. Optionally add a **Transcript** of the clip. The transcript is for your records and does not change the voice.
2. Upload a **Reference clip**. Use 10–30 s of one English speaker. Clean audio with no background music works best. You can cut a clip in the Audio tool first.
3. Press **Create voice**.

**Delete a voice**: choose it under **Delete a voice**, then press **Delete**. This cannot be undone.

The table lists all voices with their ID, name, description, length in seconds, and creation time.

## 5. Design

Create a voice from a text instruction. The guide for writing instructions and sample texts is in [voice-design.md](voice-design.md).

1. **Start from a sample** (optional): choose a preset. It fills in the instruction and sample text.
2. Or build the instruction: pick **Gender**, **Age**, **Pace**, **Emotion**, **Volume** and **Accent**, add a **Voice quality** and a **Use case** in your own words, then press **Build instruction ↓**.
3. Check **Voice name**, **Instruction** and **Sample text**. The hints under each box show the length. The sample text must be 10–30 s when spoken (about 25–40 words at a normal pace).
4. Press **Design voice**. It takes about 45 s. The model is loaded only while designing.
5. Listen to **Designed clip** (the voice saying your sample text). **Preview** speaks a fixed sentence through `/v1/tts` with the new voice.

The design result is saved as a normal voice, so it appears in Speak and Voices.

## 6. Audio tool

Use this tab to prepare clips for voice creation, or to check recordings. It runs on this Mac and does not need the API.

1. Upload a file in **Source audio** (MP3, WAV, M4A or FLAC).
2. Listen with the player. The player shows the time and length.
3. Move the playhead:
   - **◀ Back** and **Forward ▶** move by **Step (s)** (default 5 s).
   - Type a value in **Position (s)** to jump, or press **Read position from player** to copy the current time into it.
4. Set the clip range:
   - Move to the start and press **Mark start (player time)**. Move to the end and press **Mark end (player time)**. Or type **Start (s)** and **End (s)**.
   - **Play from start** plays from the start time, so you can check the cut point by ear.
5. Read the hint under the range. It shows the length and whether it fits the 10–30 s voice reference rule.
6. Press **Preview clip (start → end)** to hear the cut, then choose **Download format** (`wav` or `mp3`) and press **Make download file**.

Tips:

- Use **WAV** for TTS and Whisper tests. Use **MP3** if you only want a smaller file to share.
- The start and end must satisfy 0 ≤ start < end ≤ length, and the clip must be at least 0.5 s. The console shows an error otherwise.
- The buttons that read the player run in the browser, so they only work while the page is open in a browser tab.

## 7. Transcript

1. Upload audio in **Audio (MP3, WAV, M4A, FLAC)**.
2. Choose **Language**, or leave **Auto-detect**.
3. Tick **Word timestamps (slower)** if you need per-word times.
4. Press **Transcribe**.

You get the full text (with a copy button), a **Segments** table with start and end times, and a **Subtitles (.srt)** file to download. The app notes that a 1-minute clip takes about 30 s on this Mac. The first request is slower because the model loads.

## 8. Troubleshooting

- **"API not reachable" or the status says down:** the API is not running, or `API_URL` is wrong. Check with `curl $API_URL/health`.
- **Voices list is empty or missing a new voice:** press **Refresh voices**, or reload the page.
- **Reference clip rejected:** it must be 10–30 s. Cut it in the Audio tool.
- **Design or Speak is slow the first time:** models are loading. See [models.md](models.md).
- **Player buttons do nothing:** reload the page, and check that the browser allows audio on this site.
