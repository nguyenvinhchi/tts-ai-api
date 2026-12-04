# Guide: get one speaker's audio from a recording

Goal: from a recording with several people (a course CD, a movie clip, a conversation), find the parts spoken by one person, cut those parts out, and use them as a voice reference (`POST /v1/voices`).

Status: the pieces are being built in stages. Each step below says whether it works **today** or is **planned**. Features and decisions are tracked in [docs/spec.md](../spec.md) (MVP 6).

## 1. Read this first: what a transcript can and can't tell you

- **A transcript has no speaker labels.** Whisper writes what was said and when. It does not say who said it.
- **An LLM reads text only.** It can guess speakers from clues in the words ("Hi, my name's Tim", a question followed by an answer, a name said by someone else). It cannot hear a voice.
- **Voice identity needs audio.** Telling two voices apart is a job for a speaker-diarization model, which reads the sound. The LLM is useful on top of that, to name the roles and check the text.
- **Always listen before you use a clip.** Guesses are wrong sometimes, and a voice reference with two speakers gives a bad clone.

So the workflow is: **transcript (what, when) + speaker turns (who, when) + LLM (roles and clues) + your ear (final check)**.

## 2. The pipeline

```
audio file
  │
  ├─ 1. Transcribe ─────────► transcript.json   (text + timestamps)     [today: spike script]
  │
  ├─ 2. Speaker turns ──────► turns.json        (who spoke when)        [planned: diarization]
  │
  ├─ 3. LLM labels turns ───► speakers.json     (which turns belong to whom, with reasons)  [today: manual prompt]
  │
  ├─ 4. Cut audio ──────────► clip.wav          (only the chosen turns)  [today: ffmpeg; planned: API]
  │
  └─ 5. Check, then create a voice ─► POST /v1/voices                    [built]
```

## 3. Step by step

### Step 1: transcribe with timestamps

**Today** (spike script, faster-whisper, word timestamps on):

```bash
uv run python spike/transcribe_long.py "path/to/recording.mp3" --out spike/out/my-run/transcript.json
```

A 63-minute file took about 20 minutes on the M2 (CPU, int8). Expect roughly a third of the audio length.

Output format (real example from the Face2Face CD, `spike/out/face2face/transcript.json`):

```json
{
  "audio": "spike/clips/Face2Face_Upper-Intermediate_CD1.mp3",
  "language": "en",
  "duration_s": 3806.67,
  "segments": [
    {
      "start": 67.7,
      "end": 70.26,
      "text": "Hi. My name's Tim.",
      "avg_logprob": -0.2,
      "no_speech_prob": 0.01,
      "words": [
        {"start": 67.7, "end": 68.38, "word": " Hi.", "prob": 0.898},
        {"start": 69.16, "end": 69.84, "word": " My", "prob": 0.949}
      ]
    }
  ]
}
```

**Planned:** `POST /v1/asr` (multipart: `audio`, optional `language`, `word_timestamps`) returns the same segments as JSON. See spec FR-8 and MVP 4.

Checks:
- `language` is what you expect.
- Segments cover the speech. Long silent gaps or repeated lines are a warning sign (an engine artifact, see `docs/SPIKE.md`).

### Step 2: speaker turns (who spoke when)

**Today:** there is no automatic step yet. Use a short manual pass: listen to the segments you care about and write `start`/`end` for each turn. Or use the LLM labels in step 3 as a starting point, then correct them by ear.

**Planned:** speaker diarization. It reads the audio, groups it by voice, and outputs turns like `{"speaker": "SPEAKER_01", "start": 67.7, "end": 70.3}`. Options to compare in a spike:
- pyannote speaker-diarization (good quality; the model page on Hugging Face requires accepting its license and using an access token)
- speaker embeddings plus clustering (more work, fully local)

Note: diarization labels are anonymous (`SPEAKER_01`). Mapping them to a person still needs the LLM or a human.

### Step 3: ask an LLM which turns belong to the person you want

Give the LLM the numbered transcript lines (with timestamps) and the speaker turns, and ask for JSON back. Only the text and timestamps go in, never the audio.

**Prompt template** (copy and fill in the `{...}` parts):

```text
You are labelling speakers in a transcript. The transcript has timestamps in seconds.
I want the parts spoken by {TARGET, e.g. "the woman" or "Tim"}.

Rules:
- Use only the timestamps and text given. Do not invent times.
- If you are not sure, say so in "confidence": "low" and explain why.
- Name the evidence: a name said aloud, a question and its answer, a role, a repeated word.
- A segment of speech with two people talking in it must be marked "mixed".

Return only JSON in this shape:
{
  "speakers": [
    {
      "label": "A",
      "role": "e.g. teacher, student, Tim",
      "confidence": "high | medium | low",
      "evidence": "one short sentence",
      "segments": [{"start": 67.7, "end": 70.26}]
    }
  ],
  "mixed": [{"start": 0.0, "end": 0.0}]
}

Transcript:
{one line per segment: "[67.70-70.26] Hi. My name's Tim."}
```

Practical tips:
- Send the transcript in chunks of 5–10 minutes if it is long, and merge the results.
- Ask for `"mixed"` segments, so you know which ranges to avoid.
- Keep the JSON result (`speakers.json`) with the run, so you can see why a segment was chosen.

### Step 4: cut the audio

**Today:** the demo console's **Audio tool** tab does this without the command line. Upload the file, move the player to the start of the part you need, mark start and end, then preview and download WAV or MP3. The commands below are what the tool runs.

**Command line** (ffmpeg, already installed for the project):

Cut one range (seconds; `-ss` and `-to` go after `-i` for accurate cuts):

```bash
ffmpeg -i recording.mp3 -ss 67.70 -to 70.26 -ac 1 -ar 24000 cut.wav
```

Join several ranges of the same speaker into one clip (example: two ranges):

```bash
ffmpeg -i recording.mp3 -filter_complex \
  "[0:a]atrim=start=67.70:end=70.26,asetpts=PTS-STARTPTS[a0];
   [0:a]atrim=start=80.10:end=86.40,asetpts=PTS-STARTPTS[a1];
   [a0][a1]concat=n=2:v=0:a=1[out]" \
  -map "[out]" -ac 1 -ar 24000 joined.wav
```

Rules for the clip (same as voice creation):
- **10–30 seconds in total.** Add more turns until you reach 10 s; stop before 30 s.
- **One speaker only.** Drop any turn marked `mixed` or with `low` confidence unless you have listened to it.
- **Few gaps.** Joining many short bits makes the clone sound choppy. Prefer one or two longer turns.

**Planned:** `POST /v1/audio/slice` (multipart `audio`, `start`, `end`, `format`) and a larger `POST /v1/voices/from-segments` that takes the turn list. Both are in the MVP 6 plan.

### Step 5: check, then create the voice

1. Listen to the clip from start to end. Confirm one voice and no other speaker.
2. Create the voice:

```bash
curl -X POST localhost:8000/v1/voices \
  -F name="Tim (Face2Face)" \
  -F description="Male, British, from CD1 0:01:07" \
  -F audio=@joined.wav
```

3. Generate a test sentence and listen (see [docs/TESTING.md](../TESTING.md)).

## 4. Common problems

| Problem | Likely cause | Fix |
|---|---|---|
| The LLM picks the wrong person | Little name or role evidence in the text | Give the LLM the role you mean, or label one turn by hand and ask again |
| The clone sounds like two people | The clip includes another speaker or music | Listen again, remove the turn, and rebuild |
| Clip is too short after cutting | Few turns for this speaker | Use a longer recording, or accept fewer turns with a note |
| Timestamps don't line up with the audio | Cutting the wrong file (for example the MP3 vs a converted copy) | Use the same source file for transcription and cutting |
| The transcript repeats a line at the end | Known Whisper artifact (seen with mlx-whisper) | Use faster-whisper, or drop repeated segments |

## 5. Where this fits in the project

This is a feature on top of the existing API, not a change to the TTS engine:
- Step 1 needs MVP 4 (speech to text).
- Step 4 needs the slice endpoint (MVP 6).
- Step 5 uses MVP 2 (voice creation), which is already built.

See [docs/spec.md](../spec.md), section "MVP 6 — Speaker extraction", for the backlog and open decisions.
