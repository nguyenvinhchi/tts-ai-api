"""HTTP API: health, voices (create from upload, list, get, delete), text to speech.

Interactive docs: /docs (Swagger UI), /redoc, and the raw spec at /openapi.json.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import shutil
import tempfile
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app import audio
from app.asr_service import ASRService
from app.asr_stream import StreamTranscriber
from app.config import Settings
from app.engines.asr_base import SAMPLE_RATE, ASREngine
from app.engines.base import TTSEngine
from app.service import ClientGone, DesignUnavailable, GenerationTimeout, TTSService, TextTooLong, VoiceNotFound
from app.store import DuplicateVoiceName, VoiceStore

log = logging.getLogger("api")

MEDIA_TYPES = {"wav": "audio/wav", "mp3": "audio/mpeg"}
CHUNK = 1 << 20  # 1 MiB

TAGS = [
    {"name": "system", "description": "Service health."},
    {"name": "voices", "description": "Create voices from a 10–30 s audio clip (zero-shot cloning), "
                                      "then list, read, and delete them."},
    {"name": "speech", "description": "Text to speech using a stored voice."},
    {"name": "design", "description": "Make a voice from a text instruction (voice design, MVP 5). The result is "
                                     "a saved reference clip, used like a cloned voice."},
    {"name": "transcription", "description": "Speech to text with timestamps: from a file (`POST /v1/asr`) "
                                             "or live over WebSocket (`/v1/asr/stream`)."},
]


# ---- schemas ----------------------------------------------------------------

class Health(BaseModel):
    status: str = Field(examples=["ok"])
    engine: str = Field(examples=["QwenTTSEngine"], description="TTS engine adapter in use.")
    queue_locked: bool = Field(description="True while a generation is running.")
    asr_engine: str = Field(examples=["faster-whisper"], description="Speech-to-text engine in use.")
    asr_loaded: bool = Field(description="True once the speech-to-text model is loaded (it loads on first use).")
    tts_loaded: bool = Field(description="False while a voice design is running (the TTS model is unloaded then).")
    design_engine: str = Field(examples=["qwen3-tts-voicedesign"], description="Voice-design model adapter.")
    design_loaded: bool = Field(description="True only while a voice is being designed.")


class DesignRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100, examples=["Calm British teacher"],
                      description="Unique name for the new voice.")
    instruction: str = Field(
        min_length=1, examples=["Female, 30s, warm and patient, medium pace, British accent, for a classroom lesson."],
        description="How the voice should sound: gender, age, quality, pace, emotion, volume, accent, use case. "
                    "Up to 500 characters (MAX_INSTRUCTION_CHARS). See docs/guides/voice-design.md.",
    )
    sample_text: str = Field(
        min_length=1, examples=["Good morning, everyone. Let's look at today's lesson together. Open your book "
                                "to page twelve, read the first paragraph, and tell me the main idea in one sentence."],
        description="What the new voice says once, to make the reference clip. The clip must be 10–30 s, so use "
                    "about 25–40 words. Up to MAX_TEXT_CHARS characters.",
    )


class ASRWord(BaseModel):
    start: float = Field(examples=[0.0], description="Seconds from the start of the audio.")
    end: float = Field(examples=[0.4])
    word: str = Field(examples=["Good"])


class ASRSegment(BaseModel):
    start: float = Field(examples=[0.0])
    end: float = Field(examples=[3.2])
    text: str = Field(examples=["Good morning, everyone."])
    words: list[ASRWord] = Field(default_factory=list,
                                  description="Word timestamps. Empty unless `word_timestamps` was true.")


class Transcription(BaseModel):
    language: str = Field(examples=["en"], description="Detected language, or the one requested.")
    duration_s: float = Field(examples=[12.0])
    segments: list[ASRSegment]


class Voice(BaseModel):
    id: str = Field(examples=["a7fd8715-59b0-4295-852b-7726987d20d1"])
    name: str = Field(examples=["Face2Face sample"])
    description: str = Field(default="", examples=["Upper-intermediate course, male speaker"])
    language: str = Field(default="en", examples=["en"])
    method: str = Field(default="clone", description="How the voice was made: `clone` (from an upload) or `design` (from an instruction).")
    ref_text: str | None = Field(default=None,
                                 description="Transcript of the reference clip. Stored only; not used yet.")
    design_instruction: str | None = Field(default=None,
                                           description="For `method` `design`: the instruction the voice was made from.")
    duration_s: float = Field(examples=[10.3], description="Length of the reference clip in seconds.")
    created_at: str = Field(examples=["2026-11-28T06:39:50+00:00"], description="ISO 8601, UTC.")


class VoiceList(BaseModel):
    voices: list[Voice]


class TTSRequest(BaseModel):
    voice_id: str = Field(examples=["a7fd8715-59b0-4295-852b-7726987d20d1"],
                          description="ID of a voice from `GET /v1/voices`.")
    text: str = Field(min_length=1, examples=["Hello, this is a test of the voice."],
                      description="Text to speak. English. Max length is set by the server (default 500 characters).")
    format: Literal["wav", "mp3"] = Field(default="wav", description="Audio file format of the response.")
    stream: bool = Field(
        default=False,
        description=(
            "`true` sends the audio as it is generated, one sentence at a time, instead of one file at the end. "
            "Works with both `wav` and `mp3`. The first sentence arrives after it is generated, so the wait "
            "is about one sentence, not the whole text.\n\n"
            "**Not recommended yet:** the sentence splitter is not reliable. Do not use `stream: true` for text "
            "with abbreviations (`Dr.`, `p.m.`), line breaks inside sentences, lists or notes without end "
            "punctuation, or ellipses. Use `stream: false` for that text. See docs/spec.md, MVP 3."
        ),
    )


class TTSBatchRequest(BaseModel):
    voice_id: str = Field(examples=["a7fd8715-59b0-4295-852b-7726987d20d1"],
                          description="ID of a voice from `GET /v1/voices`. All texts use this voice.")
    texts: list[str] = Field(
        min_length=1,
        description=(
            "Texts to speak, in order. Each one is English and at most the server's character limit (default "
            "500). The server generates them in batches of `TTS_BATCH_SIZE` (default 4) per model call. "
            "Maximum number of texts per request: `MAX_BATCH_ITEMS` (default 100)."
        ),
        examples=[["Good morning, everyone.", "Let's start the sprint review."]],
    )
    format: Literal["wav", "mp3"] = Field(default="wav", description="Audio format of each file in the zip.")


class ErrorBody(BaseModel):
    detail: str = Field(examples=["voice not found: abc"])


def public_voice(voice: dict) -> dict:
    """Voice metadata as returned to clients (no server file paths)."""
    return {k: v for k, v in voice.items() if k != "ref_path"}


def err(code: int, description: str) -> dict:
    return {"model": ErrorBody, "description": description}


# ---- app --------------------------------------------------------------------

def create_app(settings: Settings | None = None, engine: TTSEngine | None = None,
               store: VoiceStore | None = None, asr_engine: ASREngine | None = None,
               design_engine=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if engine is None:
        from app.engines.qwen import QwenTTSEngine

        engine = QwenTTSEngine(settings.tts_model, settings.tts_device, settings.tts_dtype)
    if asr_engine is None:
        if settings.asr_engine == "mlx-whisper":
            from app.engines.whisper_mlx import MLXWhisperEngine

            asr_engine = MLXWhisperEngine(settings.asr_mlx_model)
        elif settings.asr_engine == "faster-whisper":
            from app.engines.whisper_fw import FasterWhisperEngine

            asr_engine = FasterWhisperEngine(settings.asr_model, settings.asr_device, settings.asr_compute_type)
        else:
            raise ValueError(f"unknown ASR_ENGINE: {settings.asr_engine}")
    if design_engine is None:
        from app.engines.qwen_design import QwenVoiceDesignEngine

        design_engine = QwenVoiceDesignEngine(settings.voice_design_model, settings.tts_device, settings.tts_dtype)
    store = store or VoiceStore(settings.data_dir)
    service = TTSService(engine, store, settings.max_text_chars, design_engine=design_engine,
                         batch_size=settings.tts_batch_size, chunk_timeout_s=settings.tts_chunk_timeout_s)
    asr = ASRService(asr_engine)
    max_upload_bytes = settings.max_upload_mb * 1024 * 1024

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(engine.load)
        yield

    app = FastAPI(
        title="TTS AI API",
        version="0.2.0",
        summary="Text to speech with cloned voices, for internal apps.",
        description=(
            "Create a voice from a 10–30 second English audio clip, then turn text into speech in that voice. "
            "Responses are WAV or MP3 files. Start with `GET /v1/voices` to see what is available.\n\n"
            "## Which speech endpoint to use\n\n"
            "| You have | Use | Why |\n"
            "|---|---|---|\n"
            "| One text, want the file | `POST /v1/tts` | Simplest. Returns one audio file. |\n"
            "| One text, want audio to start early | `POST /v1/tts` with `stream: true` | First sentence arrives sooner. |\n"
            "| A list of texts (for example, a card list) | `POST /v1/tts/batch` | Faster per text. Returns a zip, in order. |\n\n"
            "**Do not send many `/v1/tts` requests in parallel to speed things up.** The server makes one audio at "
            "a time, so parallel requests only wait in a queue. Send the list to `/v1/tts/batch` instead.\n\n"
            "Requests are not authenticated. Internal use only."
        ),
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    app.state.service = service
    app.state.store = store

    @app.get("/health", tags=["system"], response_model=Health, summary="Service health")
    def health() -> dict:
        return {"status": "ok", "engine": type(engine).__name__, "queue_locked": service._lock.locked(),
                "asr_engine": getattr(asr_engine, "name", type(asr_engine).__name__), "asr_loaded": asr.loaded,
                "tts_loaded": getattr(engine, "loaded", True),
                "design_engine": getattr(design_engine, "name", type(design_engine).__name__),
                "design_loaded": getattr(design_engine, "loaded", False)}

    # ---- voices -------------------------------------------------------------

    @app.get("/v1/voices", tags=["voices"], response_model=VoiceList, summary="List voices")
    def list_voices() -> dict:
        return {"voices": [public_voice(v) for v in store.list()]}

    @app.post(
        "/v1/voices", tags=["voices"], response_model=Voice, status_code=201,
        summary="Create a voice from an audio clip",
        description=(
            "Upload a 10–30 second clip of one English speaker (MP3, WAV, M4A, or FLAC). Noise is not removed, "
            "so use the cleanest clip you can. Names must be unique."
        ),
        responses={
            400: err(400, "Audio cannot be decoded, or the clip is not 10–30 seconds."),
            409: err(409, "A voice with this name already exists."),
            413: err(413, "Upload is larger than MAX_UPLOAD_MB."),
        },
    )
    async def create_voice(
        name: str = Form(
            ..., min_length=1, max_length=100, examples=["Teacher Anna"],
            description="Short unique name for the voice. Must not already be used. Up to 100 characters.",
        ),
        description: str = Form(
            "", examples=["Female, 30s, British accent, calm"],
            description="Optional note for people choosing voices, such as age, gender, or accent. Not used for generation.",
        ),
        ref_text: str | None = Form(
            None, examples=["Good morning everyone, let's start the meeting."],
            description=(
                "Optional. The exact words spoken in the audio clip, typed out. Leave it empty: "
                "cloning works without it. It is saved for a later quality mode, so adding it now is harmless."
            ),
        ),
        audio_file: UploadFile = File(
            ..., alias="audio",
            description=(
                "The reference clip: 10–30 seconds of one English speaker, as MP3, WAV, M4A, or FLAC. "
                "Background music and noise lower the voice quality, so use the cleanest clip you have."
            ),
        ),
    ) -> dict:
        if store.get_by_name(name) is not None:
            raise HTTPException(status_code=409, detail=f"voice name already exists: {name}")
        ref_text = ref_text.strip() if ref_text and ref_text.strip() else None

        voice_id = str(uuid.uuid4())
        vdir = store.voice_dir(voice_id)
        vdir.mkdir(parents=True, exist_ok=True)
        raw = vdir / "upload.bin"
        ref = vdir / "reference.wav"
        try:
            # Stream the upload to disk, refusing anything over the size limit.
            size = 0
            with raw.open("wb") as f:
                while chunk := await audio_file.read(CHUNK):
                    size += len(chunk)
                    if size > max_upload_bytes:
                        raise HTTPException(status_code=413,
                                            detail=f"upload exceeds {settings.max_upload_mb} MB")
                    f.write(chunk)
            duration = await asyncio.to_thread(audio.normalize_reference, raw, ref)
            audio.check_reference_duration(duration)
            voice = store.add(voice_id, name, str(ref), duration, description, ref_text)
        except audio.AudioError as e:
            shutil.rmtree(vdir, ignore_errors=True)
            raise HTTPException(status_code=400, detail=str(e))
        except DuplicateVoiceName:
            shutil.rmtree(vdir, ignore_errors=True)
            raise HTTPException(status_code=409, detail=f"voice name already exists: {name}")
        except HTTPException:
            shutil.rmtree(vdir, ignore_errors=True)
            raise
        finally:
            raw.unlink(missing_ok=True)
        return public_voice(voice)

    @app.get(
        "/v1/voices/{voice_id}", tags=["voices"], response_model=Voice, summary="Get one voice",
        responses={404: err(404, "No voice with this ID.")},
    )
    def get_voice(voice_id: str) -> dict:
        voice = store.get(voice_id)
        if voice is None:
            raise HTTPException(status_code=404, detail=f"voice not found: {voice_id}")
        return public_voice(voice)

    @app.get(
        "/v1/voices/{voice_id}/audio", tags=["voices"], summary="Listen to a voice's reference clip",
        description=(
            "The reference clip the voice was made from, as WAV (mono, 24 kHz). For a designed voice this is the "
            "clip spoken from `sample_text`, so you can check what the design sounds like."
        ),
        responses={200: {"description": "The reference clip.", "content": {"audio/wav": {}}},
                   404: err(404, "No voice with this ID.")},
    )
    def get_voice_audio(voice_id: str) -> FileResponse:
        voice = store.get(voice_id)
        if voice is None:
            raise HTTPException(status_code=404, detail=f"voice not found: {voice_id}")
        return FileResponse(voice["ref_path"], media_type="audio/wav", filename=f"{voice_id}.wav")

    @app.delete(
        "/v1/voices/{voice_id}", tags=["voices"], status_code=204, summary="Delete a voice",
        description="Removes the voice and its reference audio. The name becomes available again.",
        responses={404: err(404, "No voice with this ID.")},
    )
    def delete_voice(voice_id: str) -> Response:
        if store.get(voice_id) is None:
            raise HTTPException(status_code=404, detail=f"voice not found: {voice_id}")
        store.delete(voice_id)
        shutil.rmtree(store.voice_dir(voice_id), ignore_errors=True)
        service.forget(voice_id)
        return Response(status_code=204)

    # ---- voice design -------------------------------------------------------

    @app.post(
        "/v1/voices/design", tags=["design"], response_model=Voice, status_code=201,
        summary="Make a voice from a text instruction",
        description=(
            "Describe a voice in words. The VoiceDesign model speaks `sample_text` in that voice, and the result is "
            "saved as a reference clip (method `design`). Use it with `/v1/tts` like any cloned voice. "
            "The TTS model is unloaded while this runs, so speech requests wait and the TTS model reloads "
            "afterwards (slow). See docs/guides/voice-design.md for writing instructions."
        ),
        responses={
            400: err(400, "The generated clip is not 10–30 seconds. Change `sample_text`."),
            409: err(409, "A voice with this name already exists."),
            413: err(413, "`sample_text` is longer than MAX_TEXT_CHARS."),
            422: err(422, "Invalid request, or `instruction` is longer than MAX_INSTRUCTION_CHARS."),
            503: err(503, "The voice-design model is not available."),
        },
    )
    async def create_designed_voice(req: DesignRequest) -> dict:
        if len(req.instruction) > settings.max_instruction_chars:
            raise HTTPException(status_code=422,
                                detail=f"instruction exceeds {settings.max_instruction_chars} characters")
        if store.get_by_name(req.name) is not None:
            raise HTTPException(status_code=409, detail=f"voice name already exists: {req.name}")
        try:
            samples, sr = await service.design_voice(req.instruction.strip(), req.sample_text)
        except TextTooLong as e:
            raise HTTPException(status_code=413, detail=f"sample_text exceeds {e.limit} characters")
        except DesignUnavailable as e:
            raise HTTPException(status_code=503, detail=str(e))
        except Exception:
            log.exception("voice design failed")
            raise HTTPException(status_code=503, detail="voice design failed; see server log")

        voice_id = str(uuid.uuid4())
        vdir = store.voice_dir(voice_id)
        raw = vdir / "design.wav"
        ref = vdir / "reference.wav"
        try:
            audio.write_wav(samples, sr, raw)
            duration = await asyncio.to_thread(audio.normalize_reference, raw, ref)
            audio.check_reference_duration(duration)
            voice = store.add(voice_id, req.name, str(ref), duration, "", None, method="design",
                              design_instruction=req.instruction.strip())
        except audio.AudioError as e:
            shutil.rmtree(vdir, ignore_errors=True)
            raise HTTPException(status_code=400, detail=str(e))
        except DuplicateVoiceName:
            shutil.rmtree(vdir, ignore_errors=True)
            raise HTTPException(status_code=409, detail=f"voice name already exists: {req.name}")
        finally:
            raw.unlink(missing_ok=True)
        return public_voice(voice)

    # ---- speech -------------------------------------------------------------

    @app.post(
        "/v1/tts", tags=["speech"], summary="Text to speech",
        description=(
            "Generate speech for `text` in the voice `voice_id`. By default returns the whole audio file as a "
            "download. With `stream: true`, returns a chunked response that starts playing after the first "
            "sentence is generated (WAV has a streaming header with unknown length; players read until the "
            "connection closes). Generation takes a few seconds per sentence on the current hardware, and "
            "requests run one at a time."
        ),
        responses={
            200: {
                "description": "The audio file, or with `stream: true` a chunked audio stream.",
                "content": {"audio/wav": {}, "audio/mpeg": {}},
            },
            404: err(404, "No voice with this ID."),
            413: err(413, "Text is longer than the server limit (default 500 characters)."),
            422: err(422, "Invalid request."),
        },
    )
    async def tts(req: TTSRequest) -> Response:
        try:
            if req.stream:
                service.check(req.voice_id, req.text)  # report bad input before the stream starts
            else:
                samples, sr = await service.synthesize(req.voice_id, req.text)
        except VoiceNotFound:
            raise HTTPException(status_code=404, detail=f"voice not found: {req.voice_id}")
        except TextTooLong as e:
            raise HTTPException(status_code=413, detail=f"text exceeds {e.limit} characters")
        if req.stream:
            return StreamingResponse(
                audio.stream_audio(service.stream(req.voice_id, req.text), req.format),
                media_type=MEDIA_TYPES[req.format],
                headers={"Content-Disposition": f'attachment; filename="speech.{req.format}"'},
            )
        data = audio.encode(samples, sr, req.format)
        return Response(
            content=data,
            media_type=MEDIA_TYPES[req.format],
            headers={"Content-Disposition": f'attachment; filename="speech.{req.format}"'},
        )

    @app.post(
        "/v1/tts/batch", tags=["speech"], summary="Text to speech, many texts in one request",
        description=(
            "Generate speech for a list of `texts` in one voice. Use this for many texts instead of sending "
            "many `/v1/tts` requests.\n\n"
            "### Request\n\n"
            "- `voice_id`: one voice for the whole list.\n"
            "- `texts`: 1 to `MAX_BATCH_ITEMS` texts (default 100). Each text is English and at most 500 "
            "characters (`MAX_TEXT_CHARS`). Keep the order you want back.\n"
            "- `format`: `wav` (default) or `mp3`. Applies to every file.\n\n"
            "### Response\n\n"
            "A zip file (`application/zip`), named `speech_batch.zip`. It has one audio file per text, named "
            "`001.<format>`, `002.<format>`, … The number is the position in `texts`, starting at 1. Map each file "
            "to its text by position, not by file name alone.\n\n"
            "### How it runs\n\n"
            "The server splits `texts` into chunks of `TTS_BATCH_SIZE` (default 4). Each chunk is one model call. "
            "This is faster than one request per text. The whole batch is generated before the response is sent. "
            "For example, 20 texts can take several minutes, so the client must allow a long timeout (10 minutes "
            "or more is safe) and must not assume the first file is ready early. A single `/v1/tts` request can "
            "run between chunks, so it does not wait for the whole batch.\n\n"
            "### Client steps\n\n"
            "1. `GET /v1/voices` and pick a `voice_id`.\n"
            "2. Split your list into batches of about 20–30 texts (keeps each request under a few minutes).\n"
            "3. Send each batch with one request. Batches can go one after another. Do not send several batches "
            "at the same time.\n"
            "4. Unzip the response. File `001` is the first text of that batch, and so on. Keep your own "
            "text-to-file mapping (for example, by card ID).\n\n"
            "### Example\n\n"
            "```bash\n"
            "curl -X POST http://localhost:8000/v1/tts/batch \\\n"
            "  -H 'Content-Type: application/json' \\\n"
            "  -d '{\"voice_id\": \"<id>\", \"texts\": [\"Good morning, everyone.\", \"Let us start.\"], \"format\": \"mp3\"}' \\\n"
            "  -o speech_batch.zip && unzip -o speech_batch.zip -d cards/\n"
            "```\n\n"
            "```python\n"
            "import io, json, zipfile, urllib.request\n\n"
            "def tts_batch(base_url, voice_id, texts, fmt='mp3'):\n"
            "    body = json.dumps({'voice_id': voice_id, 'texts': texts, 'format': fmt}).encode()\n"
            "    req = urllib.request.Request(f'{base_url}/v1/tts/batch', data=body,\n"
            "                                 headers={'Content-Type': 'application/json'}, method='POST')\n"
            "    with urllib.request.urlopen(req, timeout=900) as resp:  # long timeout: the batch takes time\n"
            "        zf = zipfile.ZipFile(io.BytesIO(resp.read()))\n"
            "    # files come back in the same order as texts: 001.mp3 is texts[0]\n"
            "    return [zf.read(f'{i:03d}.{fmt}') for i in range(1, len(texts) + 1)]\n"
            "```\n\n"
            "### Errors\n\n"
            "- `404`: unknown `voice_id`.\n"
            "- `413`: a text is longer than 500 characters, or there are more texts than `MAX_BATCH_ITEMS`. "
            "Nothing is generated in this case, so fix the list and send it again.\n"
            "- `422`: invalid body, for example an empty `texts` list.\n\n"
            "For a single text that should start playing sooner, use `POST /v1/tts` with `stream: true`."
        ),
        responses={
            200: {"description": "A zip file with one audio file per text, in order.",
                  "content": {"application/zip": {}}},
            404: err(404, "No voice with this ID."),
            413: err(413, "A text is longer than the server limit (default 500 characters), or there are more "
                          "texts than the server allows (default 100)."),
            422: err(422, "Invalid request."),
        },
    )
    async def tts_batch(req: TTSBatchRequest, request: Request) -> Response:
        if len(req.texts) > settings.max_batch_items:
            raise HTTPException(status_code=413, detail=f"too many texts: limit is {settings.max_batch_items}")
        try:
            results = await service.synthesize_batch(req.voice_id, req.texts, disconnected=request.is_disconnected)
        except VoiceNotFound:
            raise HTTPException(status_code=404, detail=f"voice not found: {req.voice_id}")
        except TextTooLong as e:
            raise HTTPException(status_code=413, detail=f"text exceeds {e.limit} characters")
        except ClientGone:
            return Response(status_code=499)  # nginx-style "client closed request"; nobody is reading it
        except GenerationTimeout as e:
            raise HTTPException(status_code=504, detail=str(e))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
            for i, (samples, sr) in enumerate(results, start=1):
                zf.writestr(f"{i:03d}.{req.format}", audio.encode(samples, sr, req.format))
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="speech_batch.zip"'},
        )

    # ---- transcription ------------------------------------------------------

    def to_transcription(language: str, n_samples: int, segments, word_timestamps: bool) -> dict:
        return {
            "language": language,
            "duration_s": round(n_samples / SAMPLE_RATE, 3),
            "segments": [
                {"start": s.start, "end": s.end, "text": s.text,
                 "words": [{"start": w.start, "end": w.end, "word": w.word} for w in s.words]
                 if word_timestamps else []}
                for s in segments
            ],
        }

    @app.post(
        "/v1/asr", tags=["transcription"], response_model=Transcription, summary="Transcribe an audio file",
        description=(
            "Upload an audio file (any format ffmpeg reads) and get the transcript with segment timestamps. "
            "Set `word_timestamps` for per-word times. Language is detected unless `language` is set. "
            "Runs locally. The model loads on the first request, which takes longer."
        ),
        responses={
            400: err(400, "Audio cannot be decoded."),
            413: err(413, "Upload is larger than MAX_UPLOAD_MB."),
            422: err(422, "Language not supported."),
        },
    )
    async def asr_file(
        audio_file: UploadFile = File(
            ..., alias="audio", description="Any audio file ffmpeg can read (MP3, WAV, M4A, FLAC, ...).",
        ),
        language: str | None = Form(
            None, examples=["en"],
            description="Language code such as `en`. Leave empty to detect it.",
        ),
        word_timestamps: bool = Form(False, description="Also return start and end time for each word."),
    ) -> dict:
        lang = language.strip() if language and language.strip() else None
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "upload.bin"
            size = 0
            with raw.open("wb") as f:
                while chunk := await audio_file.read(CHUNK):
                    size += len(chunk)
                    if size > max_upload_bytes:
                        raise HTTPException(status_code=413, detail=f"upload exceeds {settings.max_upload_mb} MB")
                    f.write(chunk)
            try:
                samples = await asyncio.to_thread(audio.decode_pcm16k, raw)
            except audio.AudioError as e:
                raise HTTPException(status_code=400, detail=str(e))
            try:
                result = await asr.transcribe(samples, lang, word_timestamps)
            except ValueError as e:
                raise HTTPException(status_code=422, detail=f"language not supported: {lang} ({e})")
        return to_transcription(result.language, len(samples), result.segments, word_timestamps)

    @app.websocket("/v1/asr/stream")
    async def asr_stream(websocket: WebSocket, language: str | None = None,
                         word_timestamps: bool = False) -> None:
        """Live transcription. Send binary frames of 16 kHz mono 16-bit PCM (no header).

        Send the text frame {"type": "end"} to flush. The server sends "partial" events (may change) and
        "final" events (stable), then closes. Times are from the start of the stream.
        """
        await websocket.accept()
        lang = language.strip() if language and language.strip() else None
        transcriber = StreamTranscriber(
            transcribe=lambda pcm: asr_engine.transcribe(pcm, lang, word_timestamps),
            window_s=settings.asr_stream_window_s,
            include_words=word_timestamps,
        )

        async def fail(message: str) -> None:
            await websocket.send_json({"type": "error", "message": message})
            await websocket.close(code=1003)

        try:
            while True:
                msg = await websocket.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if msg.get("bytes") is not None:
                    try:
                        pcm = audio.pcm16_to_float(msg["bytes"])
                    except audio.AudioError as e:
                        return await fail(str(e))
                    try:
                        events = await asr.run(transcriber.feed, pcm)
                    except Exception:
                        log.exception("stream transcription failed")
                        return await fail("transcription failed; see server log")
                elif msg.get("text") is not None:
                    try:
                        body = json.loads(msg["text"])
                    except json.JSONDecodeError:
                        return await fail("text frame must be JSON, e.g. {\"type\": \"end\"}")
                    if not isinstance(body, dict) or body.get("type") != "end":
                        return await fail("unknown control message; send {\"type\": \"end\"} to finish")
                    try:
                        events = await asr.run(transcriber.finish)
                    except Exception:
                        log.exception("stream transcription failed")
                        return await fail("transcription failed; see server log")
                    for event in events:
                        await websocket.send_json(event)
                    await websocket.close()
                    return
                else:
                    continue
                for event in events:
                    await websocket.send_json(event)
        except WebSocketDisconnect:
            return

    return app


app = create_app()
