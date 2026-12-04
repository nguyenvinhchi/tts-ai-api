"""Gradio test console for the TTS API.

It calls the API over HTTP (the same way clients do), so it also tests the real endpoints.

Run the API first, then:
  uv run python demo/app.py                       # API at http://localhost:8000
  API_URL=http://mac-studio.local:8000 uv run python demo/app.py
"""

from __future__ import annotations

import os
import tempfile
from urllib.parse import quote

import sys
from pathlib import Path

import gradio as gr
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root, for the audio tool
sys.path.append(str(Path(__file__).resolve().parent))  # design presets (appended: must not shadow the app package)
from app.audio import AudioError, cut, probe_duration  # noqa: E402
from design_samples import BUILDER, SAMPLES, build_instruction  # noqa: E402

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
client = httpx.Client(base_url=API_URL, timeout=600)  # generation can take a while


def check(resp: httpx.Response) -> httpx.Response:
    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        raise gr.Error(f"{resp.status_code}: {detail}")
    return resp


def voice_choices() -> list[tuple[str, str]]:
    voices = check(client.get("/v1/voices")).json()["voices"]
    return [(f"{v['name']}  ({v['duration_s']:.1f}s)", v["id"]) for v in voices]


def voice_table() -> list[list]:
    voices = check(client.get("/v1/voices")).json()["voices"]
    return [[v["id"], v["name"], v["description"], round(v["duration_s"], 1), v["created_at"][:19]] for v in voices]


def health_text() -> str:
    try:
        h = check(client.get("/health")).json()
        return f"API ok · engine {h['engine']} · {'busy' if h['queue_locked'] else 'idle'} · {API_URL}"
    except Exception as e:  # show the problem instead of crashing the page
        return f"API not reachable at {API_URL}: {e}"


# ---- handlers ---------------------------------------------------------------

def speak(voice_id: str | None, text: str, fmt: str):
    if not voice_id:
        raise gr.Error("Pick a voice first (create one in the Voices tab).")
    if not text.strip():
        raise gr.Error("Enter some text.")
    resp = check(client.post("/v1/tts", json={"voice_id": voice_id, "text": text, "format": fmt}))
    with tempfile.NamedTemporaryFile(suffix=f".{fmt}", delete=False) as f:
        f.write(resp.content)
    return f.name


def create_voice(name: str, description: str, ref_text: str, audio_path: str | None):
    if not name.strip():
        raise gr.Error("Name is required.")
    if not audio_path:
        raise gr.Error("Upload a 10–30 second audio clip.")
    with open(audio_path, "rb") as f:
        files = {"audio": (os.path.basename(audio_path), f, "application/octet-stream")}
        data = {"name": name.strip(), "description": description, "ref_text": ref_text}
        resp = check(client.post("/v1/voices", data=data, files=files))
    v = resp.json()
    gr.Info(f"Created '{v['name']}' ({v['duration_s']:.1f}s)")
    return voice_table(), gr.update(choices=voice_choices(), value=v["id"])


def delete_voice(voice_id: str | None):
    if not voice_id:
        raise gr.Error("Pick a voice to delete.")
    check(client.delete(f"/v1/voices/{voice_id}"))
    gr.Info("Deleted.")
    return voice_table(), gr.update(choices=voice_choices(), value=None)


def refresh():
    return voice_table(), gr.update(choices=voice_choices())


# ---- voice design (calls POST /v1/voices/design) ------------------------------

SAMPLE_BY_LABEL = {s["label"]: s for s in SAMPLES}
PREVIEW_TEXT = "Hello. This is the voice I just designed. How does it sound to you?"


def words_hint(text: str) -> str:
    n = len(text.split())
    if n == 0:
        return "Sample text is empty. The clip needs 10–30 seconds of speech."
    lo, hi = n / 2.8, n / 2.2  # rough speaking rate: 2.2 to 2.8 words per second
    if hi < 10:
        verdict = "⚠️ too short: add sentences (aim for 25–40 words)"
    elif lo > 30:
        verdict = "⚠️ too long: cut some sentences (aim for 25–40 words)"
    else:
        verdict = "✅ should land in the 10–30 s range"
    return f"{n} words · about {lo:.0f}–{hi:.0f} s · {verdict}"


def instruction_hint(text: str) -> str:
    n = len(text)
    return f"{n} / 500 characters" + (" ⚠️ over the limit" if n > 500 else "")


def load_sample(label: str | None):
    s = SAMPLE_BY_LABEL.get(label or "")
    if not s:
        return gr.update(), gr.update(), gr.update(), ""
    return (s["instruction"], s["sample_text"], f"**Listen for:** {s['listen_for']}", s["label"])


def fill_instruction(gender, age, quality, pace, emotion, volume, accent, context) -> str:
    text = build_instruction(gender or "", age or "", quality or "", pace or "", emotion or "",
                             volume or "", accent or "", context or "")
    if not text:
        raise gr.Error("Choose at least one part, or type an instruction yourself.")
    return text


def design_voice(name: str, instruction: str, sample_text: str):
    if not name.strip():
        raise gr.Error("Give the voice a name.")
    if not instruction.strip():
        raise gr.Error("Write an instruction (or build one above).")
    if not sample_text.strip():
        raise gr.Error("Write a sample text (25–40 words).")
    gr.Info("Designing the voice. This takes about 40–50 seconds.")
    body = {"name": name.strip(), "instruction": instruction.strip(), "sample_text": sample_text.strip()}
    voice = check(client.post("/v1/voices/design", json=body)).json()
    clip = check(client.get(f"/v1/voices/{voice['id']}/audio"))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(clip.content)
    clip_path = f.name
    preview = check(client.post("/v1/tts", json={"voice_id": voice["id"], "text": PREVIEW_TEXT, "format": "wav"}))
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(preview.content)
    status = (f"**Made '{voice['name']}'** · reference clip {voice['duration_s']:.1f} s · id `{voice['id']}`\n\n"
              "**Designed clip** (first player): the voice speaking your **sample text**. This is the clip the voice "
              "was made from, so check it against the instruction first.\n\n"
              "**Preview** (second player): a fixed sentence spoken with the new voice through `/v1/tts`. It is not "
              "your sample text. The first speech after a design is slower (about 20 s) while the TTS model reloads.")
    gr.Info(f"Created '{voice['name']}'")
    return status, clip_path, f.name, voice_table(), gr.update(choices=voice_choices(), value=voice["id"]), \
        gr.update(choices=voice_choices())


# ---- audio tool (local; uses ffmpeg, no API call) ----------------------------

def audio_loaded(path: str | None):
    """New file: show the player, read its length, reset the playhead, select the first 10 s."""
    if not path:
        return "Upload an audio file to start.", 0.0, 0.0, 0.0, 0.0, ""
    try:
        dur = probe_duration(path)
    except AudioError as e:
        raise gr.Error(str(e))
    return (
        f"**Length:** {dur:.1f} s ({dur / 60:.1f} min). Listen with the player above. "
        "Use the position and step controls to find the part you need, then mark start and end.",
        0.0, 0.0, round(min(dur, 10.0), 2), dur, player_html(path),
    )


# Gradio's audio player does not report its time to Python, so the browser reads and moves it directly.
# Each snippet runs in the page; its return value is sent to the component named in `outputs`.
AUDIO_EL = "document.getElementById('src_player')"


def player_html(path: str) -> str:
    """Plain HTML5 player. Gradio's own waveform player has no <audio> element to read the time from."""
    url = "/gradio_api/file=" + quote(path)
    return f'<audio id="src_player" controls preload="metadata" style="width:100%" src="{url}"></audio>'
JS_NOW = f"() => {{ const a = {AUDIO_EL}; return a ? Math.round(a.currentTime * 100) / 100 : 0; }}"


def js_seek(direction: int) -> str:
    """Move the player by step seconds (direction -1 or +1), clamped to the file. Input: step."""
    return (
        f"(step) => {{ const a = {AUDIO_EL}; if (!a) return 0;"
        f" const max = isFinite(a.duration) ? a.duration : Infinity;"
        f" const t = Math.min(Math.max(a.currentTime + {direction} * (step || 0), 0), max);"
        f" a.currentTime = t; return Math.round(t * 100) / 100; }}"
    )


JS_PLAY_FROM = f"(s) => {{ const a = {AUDIO_EL}; if (a) {{ a.currentTime = s || 0; a.play(); }} return null; }}"


def check_range(start: float | None, end: float | None, dur: float) -> tuple[float, float]:
    if start is None or end is None:
        raise gr.Error("Set the start and end times.")
    if not 0 <= start < end <= dur:
        raise gr.Error(f"Need 0 ≤ start < end ≤ {dur:.1f} s (got {start:.2f} → {end:.2f}).")
    if end - start < 0.5:
        raise gr.Error("The clip must be at least 0.5 s long.")
    return float(start), float(end)


def clip_hint(start: float | None, end: float | None) -> str:
    if start is None or end is None or end <= start:
        return ""
    length = end - start
    ok = "✅ within 10–30 s (good for a voice reference)" if 10 <= length <= 30 \
        else "⚠️ outside 10–30 s (too short or too long for a voice reference)"
    return f"Clip: {start:.2f} → {end:.2f} s · **{length:.2f} s** · {ok}"


def preview_clip(path: str | None, start: float | None, end: float | None, dur: float):
    if not path:
        raise gr.Error("Upload an audio file first.")
    s, e = check_range(start, end, dur)
    out = Path(tempfile.mkdtemp()) / "preview.wav"
    try:
        return str(cut(path, s, e, out))
    except AudioError as err:
        raise gr.Error(str(err))


def save_clip(path: str | None, start: float | None, end: float | None, dur: float, fmt: str):
    if not path:
        raise gr.Error("Upload an audio file first.")
    s, e = check_range(start, end, dur)
    out = Path(tempfile.mkdtemp()) / f"clip_{s:.2f}-{e:.2f}s.{fmt}"
    try:
        cut(path, s, e, out)
    except AudioError as err:
        raise gr.Error(str(err))
    gr.Info(f"Saved {out.name}")
    return str(out)


# ---- transcript (calls POST /v1/asr) -----------------------------------------

LANGUAGES = [("Auto-detect", ""), ("English (en)", "en"), ("Vietnamese (vi)", "vi"), ("Spanish (es)", "es"),
             ("French (fr)", "fr"), ("German (de)", "de"), ("Japanese (ja)", "ja"), ("Chinese (zh)", "zh")]


def fmt_time(t: float) -> str:
    """Seconds to 00:00:00.000 (SRT style)."""
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def to_srt(segments: list[dict]) -> str:
    blocks = []
    for i, s in enumerate(segments, 1):
        blocks.append(f"{i}\n{fmt_time(s['start']).replace('.', ',')} --> "
                      f"{fmt_time(s['end']).replace('.', ',')}\n{s['text']}\n")
    return "\n".join(blocks)


def transcribe(path: str | None, language: str, word_ts: bool):
    if not path:
        raise gr.Error("Upload an audio file first.")
    with open(path, "rb") as f:
        files = {"audio": (os.path.basename(path), f, "application/octet-stream")}
        data = {"language": language or "", "word_timestamps": "true" if word_ts else "false"}
        body = check(client.post("/v1/asr", data=data, files=files)).json()

    segments = body["segments"]
    summary = (f"**Language:** {body['language']} · **Length:** {body['duration_s']:.1f} s · "
               f"**Segments:** {len(segments)}")
    transcript = "\n".join(s["text"] for s in segments)
    rows = []
    for s in segments:
        words = " ".join(w["word"] for w in s["words"]) if s["words"] else ""
        rows.append([fmt_time(s["start"]), fmt_time(s["end"]), s["text"], words])
    srt_path = Path(tempfile.mkdtemp()) / f"{Path(path).stem}.srt"
    srt_path.write_text(to_srt(segments), encoding="utf-8")
    return summary, transcript, rows, str(srt_path)


# ---- UI ---------------------------------------------------------------------

with gr.Blocks(title="TTS API console") as demo:
    gr.Markdown("# TTS API console\nTest voices and speech against the API.")
    status = gr.Markdown(health_text())

    with gr.Tab("Speak"):
        with gr.Row():
            voice_dd = gr.Dropdown(label="Voice", choices=voice_choices(), scale=3)
            refresh_btn = gr.Button("Refresh voices", scale=1)
        text = gr.Textbox(label="Text (English)", lines=4, max_lines=10,
                          placeholder="Type something to say in the selected voice.")
        fmt = gr.Radio(["wav", "mp3"], value="wav", label="Format")
        speak_btn = gr.Button("Generate", variant="primary")
        out = gr.Audio(label="Result", type="filepath")
        speak_btn.click(speak, [voice_dd, text, fmt], out)

    with gr.Tab("Voices"):
        with gr.Accordion("Create a voice", open=True):
            name = gr.Textbox(label="Name", max_lines=1)
            desc = gr.Textbox(label="Description", max_lines=2)
            ref_text = gr.Textbox(label="Transcript (optional)", lines=2,
                                  info="Stored for later use. Not needed for cloning yet.")
            clip = gr.Audio(label="Reference clip (10–30 s, one speaker)", type="filepath", sources=["upload"])
            create_btn = gr.Button("Create voice", variant="primary")
        table = gr.Dataframe(
            headers=["id", "name", "description", "duration_s", "created"],
            value=voice_table(), interactive=False, label="Voices",
        )
        with gr.Row():
            del_dd = gr.Dropdown(label="Delete a voice", choices=voice_choices(), scale=3)
            del_btn = gr.Button("Delete", variant="stop", scale=1)

        create_btn.click(create_voice, [name, desc, ref_text, clip], [table, voice_dd])
        create_btn.click(lambda: (gr.update(choices=voice_choices()),), None, del_dd)
        del_btn.click(delete_voice, del_dd, [table, voice_dd])
        del_btn.click(lambda: gr.update(choices=voice_choices(), value=None), None, del_dd)

    with gr.Tab("Design"):
        gr.Markdown(
            "Make a voice from words instead of a recording. Pick a sample to start from, or write your own. "
            "The new voice speaks the **sample text** once to make its reference clip, so the sample must be "
            "10–30 seconds (about 25–40 words). Listen to the **designed clip** to hear your sample text. "
            "Guide: `docs/guides/voice-design.md`. Designing takes about 45 s."
        )
        d_pick = gr.Dropdown(label="Start from a sample", choices=[s["label"] for s in SAMPLES], value=None,
                             info="Fills the fields below. The 'A/B' samples differ in one part only, so you can hear what changes.")
        d_listen = gr.Markdown()
        with gr.Accordion("Build an instruction (optional)", open=False):
            gr.Markdown("Choose the parts you want. Leave the rest empty. The text follows the guide's order.")
            with gr.Row():
                b_gender = gr.Dropdown(BUILDER["gender"], label="Gender", value="")
                b_age = gr.Dropdown(BUILDER["age"], label="Age", value="")
                b_pace = gr.Dropdown(BUILDER["pace"], label="Pace", value="")
            with gr.Row():
                b_emotion = gr.Dropdown(BUILDER["emotion"], label="Emotion / attitude", value="")
                b_volume = gr.Dropdown(BUILDER["volume"], label="Volume", value="")
                b_accent = gr.Dropdown(BUILDER["accent"], label="Accent", value="")
            with gr.Row():
                b_quality = gr.Textbox(label="Voice quality (free text)", placeholder="deep and resonant, crisp",
                                       max_lines=1)
                b_context = gr.Textbox(label="Use case (free text)", placeholder="a classroom lesson", max_lines=1)
            b_btn = gr.Button("Build instruction ↓")
        d_name = gr.Textbox(label="Voice name", max_lines=1, placeholder="Calm British teacher")
        d_instr = gr.Textbox(label="Instruction (how the voice should sound)", lines=3, max_lines=6,
                             placeholder="Female, 30s, calm and warm, British accent, medium pace, for a classroom lesson.")
        d_instr_hint = gr.Markdown(instruction_hint(""))
        d_sample = gr.Textbox(label="Sample text (what the voice says once)", lines=4, max_lines=8,
                              placeholder="Good morning, everyone. Let's look at today's lesson together...")
        d_sample_hint = gr.Markdown(words_hint(""))
        d_btn = gr.Button("Design voice (about 45 s)", variant="primary")
        d_status = gr.Markdown()
        d_clip = gr.Audio(label="Designed clip: the voice speaking your sample text", type="filepath", interactive=False)
        d_preview = gr.Audio(label="Preview: fixed sentence through /v1/tts", type="filepath", interactive=False)

        d_pick.change(load_sample, d_pick, [d_instr, d_sample, d_listen, d_name])
        b_btn.click(fill_instruction, [b_gender, b_age, b_quality, b_pace, b_emotion, b_volume, b_accent, b_context],
                    d_instr)
        d_instr.change(instruction_hint, d_instr, d_instr_hint)
        d_sample.change(words_hint, d_sample, d_sample_hint)
        d_btn.click(design_voice, [d_name, d_instr, d_sample], [d_status, d_clip, d_preview, table, voice_dd, del_dd])

    with gr.Tab("Audio tool"):
        gr.Markdown(
            "Find and cut a part of a recording. Listen with the player, move the position, "
            "mark start and end, preview, then download. Use WAV for TTS and Whisper testing; "
            "MP3 is smaller if you want to share it."
        )
        src = gr.File(label="Source audio (MP3, WAV, M4A, FLAC)", file_types=["audio"], type="filepath",
                      file_count="single", elem_id="src_file")
        player = gr.HTML()
        info = gr.Markdown("Upload an audio file to start.")
        duration = gr.State(0.0)

        with gr.Row():
            pos = gr.Number(label="Position (s)", value=0.0, minimum=0, precision=2)
            step = gr.Number(label="Step (s)", value=5.0, minimum=0.1, precision=1)
        with gr.Row():
            back_btn = gr.Button("◀ Back")
            fwd_btn = gr.Button("Forward ▶")
        with gr.Row():
            read_pos_btn = gr.Button("Read position from player")
            mark_start_btn = gr.Button("Mark start (player time)")
            mark_end_btn = gr.Button("Mark end (player time)")
            play_start_btn = gr.Button("Play from start")
        with gr.Row():
            start = gr.Number(label="Start (s)", value=0.0, minimum=0, precision=2)
            end = gr.Number(label="End (s)", value=10.0, minimum=0, precision=2)
        hint = gr.Markdown()

        with gr.Row():
            preview_btn = gr.Button("Preview clip (start → end)")
            preview_out = gr.Audio(label="Preview", type="filepath", interactive=False)
        with gr.Row():
            fmt = gr.Radio(["wav", "mp3"], value="wav", label="Download format")
            save_btn = gr.Button("Make download file", variant="primary")
        download = gr.File(label="Download")

        src.change(audio_loaded, src, [info, pos, start, end, duration, player])
        # Buttons act on the player itself (browser side), so they always match what you hear.
        back_btn.click(fn=None, inputs=[step], outputs=[pos], js=js_seek(-1))
        fwd_btn.click(fn=None, inputs=[step], outputs=[pos], js=js_seek(+1))
        mark_start_btn.click(fn=None, inputs=None, outputs=[start, pos], js=f"() => {{ const t = ({JS_NOW})(); return [t, t]; }}")
        mark_end_btn.click(fn=None, inputs=None, outputs=[end, pos], js=f"() => {{ const t = ({JS_NOW})(); return [t, t]; }}")
        read_pos_btn.click(fn=None, inputs=None, outputs=[pos], js=JS_NOW)
        play_start_btn.click(fn=None, inputs=[start], outputs=None, js=JS_PLAY_FROM)
        start.change(clip_hint, [start, end], hint)
        end.change(clip_hint, [start, end], hint)
        preview_btn.click(preview_clip, [src, start, end, duration], preview_out)
        save_btn.click(save_clip, [src, start, end, duration, fmt], download)

    with gr.Tab("Transcript"):
        gr.Markdown(
            "Upload audio and get the transcript with timestamps (`POST /v1/asr`). "
            "Runs locally. The first request loads the model, which takes a few seconds. "
            "A 1-minute clip takes about 30 s on this Mac."
        )
        t_src = gr.File(label="Audio (MP3, WAV, M4A, FLAC)", file_types=["audio"], type="filepath", file_count="single")
        with gr.Row():
            t_lang = gr.Dropdown(label="Language", choices=LANGUAGES, value="", scale=2,
                                 info="Auto-detect works for most clips. Set it if detection is wrong.")
            t_words = gr.Checkbox(label="Word timestamps (slower)", value=False, scale=1)
        t_btn = gr.Button("Transcribe", variant="primary")
        t_summary = gr.Markdown()
        t_text = gr.Textbox(label="Transcript", lines=8, max_lines=20, interactive=False, buttons=["copy"])
        t_table = gr.Dataframe(headers=["start", "end", "text", "words"], datatype=["str", "str", "str", "str"],
                               interactive=False, label="Segments", wrap=True)
        t_srt = gr.File(label="Subtitles (.srt)", interactive=False)
        t_btn.click(transcribe, [t_src, t_lang, t_words], [t_summary, t_text, t_table, t_srt])

    refresh_btn.click(refresh, None, [table, voice_dd])
    demo.load(health_text, None, status)


if __name__ == "__main__":
    demo.launch(server_name="127.0.0.1", server_port=int(os.getenv("DEMO_PORT", "7860")))
