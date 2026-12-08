from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import timezone
import json
import logging
from pathlib import Path
import re
from uuid import uuid4

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from backend.analysis import analyze
from backend.config import settings
from backend.db import Recording, RecordingMedia, Session, User, setup
from backend.exports import export
from backend.jobs import process, purge
from backend.live import active, stream
from backend.media import audio_path, clean_title, live_path, save_recording_media, search_text, stored_media_exists
from backend.review import review_issues
from backend.security import COOKIE, hasher, identity, issue, limit, password_valid, user_id
from ml.inference.asr import LANGUAGES
from ml.inference.enrichment import M2M_LANGUAGES
from ml.preprocessing.audio import AudioError, container

logger = logging.getLogger(__name__)
formats = {"wav": "audio/wav", "flac": "audio/flac", "mp3": "audio/mpeg", "ogg": "audio/ogg"}
local_jobs: set[asyncio.Task] = set()

def schedule(identifier: str, background: BackgroundTasks | None = None):
    if settings.broker:
        try:
            from backend.worker import celery
            celery.send_task("speechsense.process", args=[identifier], retry=False)
        except Exception as exc:
            with Session.begin() as db:
                db.execute(update(Recording).where(Recording.id == identifier, Recording.status == "queued")
                           .values(status="failed", error="Queue unavailable. Retry this recording or upload it again."))
            raise HTTPException(503, {"message": "Queue unavailable.", "recording_id": identifier}) from exc
    elif background is not None:
        background.add_task(process, identifier)
    else:
        job = asyncio.create_task(asyncio.to_thread(process, identifier))
        local_jobs.add(job)
        job.add_done_callback(local_jobs.discard)

async def run_purge():
    while True:
        try:
            await asyncio.to_thread(purge)
        except Exception as exc:
            logger.error("Retention sweep failed. Exception class %s", type(exc).__name__)
        await asyncio.sleep(900)

@asynccontextmanager
async def lifespan(_):
    setup()
    sweep = None if settings.broker or settings.hosted else asyncio.create_task(run_purge())
    try:
        yield
    finally:
        if sweep:
            sweep.cancel()
        if local_jobs:
            await asyncio.gather(*local_jobs, return_exceptions=True)

app = FastAPI(title="SpeechSense", version="0.1.0", lifespan=lifespan)

class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in settings.origins:
            await JSONResponse({"detail": "Origin rejected."}, 403)(scope, receive, send)
            return
        max_size = settings.max_bytes + 32768 if request.url.path == "/api/recordings/upload" else 2 * 1024 * 1024
        declared = request.headers.get("content-length")
        if declared and (not declared.isdecimal() or int(declared) > max_size):
            await JSONResponse({"detail": "Request exceeds the configured limit."}, 413)(scope, receive, send)
            return
        consumed = 0
        if request.method == "POST" and request.url.path == "/api/recordings/upload":
            try:
                owner = user_id(request)
                limit("upload:" + owner, 20)
            except HTTPException as exc:
                await JSONResponse({"detail": exc.detail}, exc.status_code)(scope, receive, send)
                return

        async def bounded():
            nonlocal consumed
            message = await receive()
            consumed += len(message.get("body", b""))
            if consumed > max_size:
                raise HTTPException(413, "Request exceeds the configured limit.")
            return message

        async def secured(message):
            if message["type"] == "http.response.start":
                message["headers"].extend([(b"x-content-type-options", b"nosniff"),
                                           (b"cache-control", b"no-store")])
            await send(message)

        await self.app(scope, bounded, secured)

app.add_middleware(Guard)
app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins), allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE", "HEAD"],
                   allow_headers=["Authorization", "Content-Type", "Range"])

class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)

class Preferences(BaseModel):
    keep_audio: bool

class StartLive(BaseModel):
    title: str = Field(default="Microphone recording", max_length=180)
    language: str | None = None
    retain: bool | None = None

class SegmentEdit(BaseModel):
    id: int = Field(gt=0)
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=4000)
    speaker: str | None = Field(default=None, max_length=80)
    reviewed: bool | None = None

    @model_validator(mode="after")
    def validate_cue(self):
        self.text = self.text.strip()
        if not self.text or self.end - self.start < 0.001:
            raise ValueError("Each cue requires text and at least one millisecond.")
        if self.speaker:
            self.speaker = self.speaker.strip() or None
        return self

class TranscriptEdit(BaseModel):
    revision: int = Field(ge=1)
    segments: list[SegmentEdit] = Field(max_length=24_000)

class TranslationRequest(BaseModel):
    target: str

def normalize_hint(value: str | None):
    if value in (None, "", "auto"):
        return None
    if value not in LANGUAGES:
        raise HTTPException(422, "Choose an available language.")
    return value

def safe_email(email):
    email = email.strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+", email):
        raise HTTPException(422, "Enter a valid email address.")
    return email

def actor(db, owner) -> User:
    user = db.get(User, owner)
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    return user

def owned(db, identifier, owner) -> Recording:
    entry = db.scalar(select(Recording).where(Recording.id == identifier, Recording.owner == owner))
    if not entry:
        raise HTTPException(404, "Recording not found.")
    return entry

def public(record: Recording, detail=False):
    data = {field: getattr(record, field) for field in (
        "id", "title", "status", "duration", "language", "error", "revision", "media_type", "keep_audio")}
    data["created"] = record.created.replace(tzinfo=timezone.utc).isoformat()
    data["has_media"] = False
    if record.keep_audio and record.status == "completed":
        with Session() as db:
            data["has_media"] = stored_media_exists(db, record.id)
    if detail:
        result = record.result if record.status == "completed" else None
        if result:
            expected = record.language_hint or record.language
            result = {**result, "segments": [
                {**cue, "review_issues": review_issues(cue, expected)} for cue in result.get("segments", [])
            ]}
        data["result"] = result
        data["translations"] = record.translations
    return data

@app.get("/health")
@app.get("/api/health")
def health():
    if settings.hosted:
        with Session() as db:
            db.execute(select(1))
    return {"status": "ok"}

@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

@app.get("/api/capabilities")
def capabilities():
    return {"languages": LANGUAGES, "translation": settings.translate, "diarization": settings.diarize,
            "semantic_search": settings.semantic_search,
            "translation_languages": {key: value for key, value in LANGUAGES.items() if key in M2M_LANGUAGES},
            "retention_days": settings.retention_days, "max_bytes": settings.max_bytes,
            "max_seconds": settings.max_seconds, "live": "chunked"}

@app.post("/api/auth/register", status_code=201)
def register(data: Credentials, request: Request, response: Response):
    limit("register:" + (request.client.host if request.client else "local"), 6, 300)
    email = safe_email(data.email)
    try:
        with Session.begin() as db:
            user = User(email=email, password_hash=hasher.hash(data.password))
            db.add(user)
            db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "An account already exists for this email.") from exc
    issue(response, user.id)
    return {"email": email, "keep_audio": user.keep_audio}

@app.post("/api/auth/login")
def login(data: Credentials, request: Request, response: Response):
    limit("auth:" + (request.client.host if request.client else "local"), 12, 300)
    email = safe_email(data.email)
    limit("auth-account:" + email, 10, 300)
    with Session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if not password_valid(user.password_hash if user else None, data.password):
            raise HTTPException(401, "Email or password is incorrect.")
        issue(response, user.id)
        return {"email": email, "keep_audio": user.keep_audio}

@app.post("/api/auth/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/", secure=settings.secure_cookie, httponly=True, samesite="strict")

@app.get("/api/settings")
def preferences(owner: str = Depends(user_id)):
    with Session() as db:
        user = actor(db, owner)
        return {"email": user.email, "keep_audio": user.keep_audio}

@app.patch("/api/settings")
def save_preferences(data: Preferences, owner: str = Depends(user_id)):
    with Session.begin() as db:
        user = actor(db, owner)
        user.keep_audio = data.keep_audio
        return {"email": user.email, "keep_audio": data.keep_audio}

@app.post("/api/recordings/upload", status_code=202)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), language: str = Form("auto"),
                 retain: bool | None = Form(None), denoise: bool = Form(False), speakers: bool = Form(False),
                 owner: str = Depends(user_id)):
    hint = normalize_hint(language)
    if speakers and not settings.diarize:
        raise HTTPException(409, "Speaker diarization is disabled on this installation.")
    with Session() as db:
        retain = actor(db, owner).keep_audio if retain is None else retain
    identifier = str(uuid4())
    final = audio_path(identifier)
    pending = final.with_suffix(".part")
    try:
        size = 0
        with pending.open("xb") as handle:
            while block := await file.read(1024 * 1024):
                size += len(block)
                if size > settings.max_bytes:
                    raise HTTPException(413, "The upload exceeds the size limit.")
                handle.write(block)
        kind = container(pending)
        suffix = Path(file.filename or "").suffix.lower()
        media_type = formats.get(kind) or (
            "video/webm" if kind == "matroska" else "audio/mp4" if suffix in {".m4a", ".aac"} else "video/mp4"
        )
        pending.replace(final)
        try:
            with Session.begin() as db:
                entry = Recording(id=identifier, owner=owner, title=clean_title(file.filename or ""),
                                  status="queued", media_type=media_type, keep_audio=retain,
                                  denoise=denoise, diarize=speakers, language_hint=hint)
                entry.search_text = search_text(entry.title, [])
                db.add(entry)
                db.flush()
                save_recording_media(db, identifier, final)
        except BaseException:
            final.unlink(missing_ok=True)
            raise
    except AudioError as exc:
        raise HTTPException(415, str(exc)) from exc
    finally:
        pending.unlink(missing_ok=True)
        await file.close()
    if settings.hosted:
        await asyncio.to_thread(process, identifier)
        with Session() as db:
            return public(db.get(Recording, identifier))
    schedule(identifier, background)
    return public(entry)

@app.post("/api/recordings/live", status_code=201)
def create_live(data: StartLive, owner: str = Depends(user_id)):
    limit("live-start:" + owner, 8)
    hint = normalize_hint(data.language)
    with Session.begin() as db:
        user = actor(db, owner)
        entry = Recording(owner=owner, title=clean_title(data.title), status="live",
                          keep_audio=user.keep_audio if data.retain is None else data.retain,
                          language_hint=hint, media_type="audio/wav")
        entry.search_text = search_text(entry.title, [])
        db.add(entry)
        db.flush()
    return public(entry)

@app.websocket("/api/live/{identifier}")
async def live(websocket: WebSocket, identifier: str):
    if websocket.headers.get("origin") not in settings.origins:
        await websocket.close(4403)
        return
    try:
        owner = identity(websocket.cookies.get(COOKIE), websocket.headers.get("authorization"))
        limit("live-connect:" + owner, 30)
        with Session() as db:
            entry = owned(db, identifier, owner)
            if entry.status != "live":
                await websocket.close(4409)
                return
            language = entry.language_hint
    except HTTPException:
        await websocket.close(4403)
        return

    async def submit(key):
        try:
            if settings.hosted:
                await asyncio.to_thread(process, key)
            else:
                await asyncio.to_thread(schedule, key) if settings.broker else schedule(key)
        except HTTPException:
            await websocket.send_json({"type": "error", "message": "Queue unavailable. Retry the recording from the library."})

    await stream(websocket, identifier, language, submit)

@app.get("/api/recordings")
def recordings(q: str = Query("", max_length=200), offset: int = Query(0, ge=0),
               size: int = Query(100, ge=1, le=100), owner: str = Depends(user_id)):
    with Session() as db:
        statement = select(Recording).where(Recording.owner == owner)
        if q.strip():
            statement = statement.where(Recording.search_text.contains(q.strip().casefold(), autoescape=True))
        total = db.scalar(select(func.count()).select_from(statement.subquery()))
        rows = db.scalars(statement.order_by(Recording.created.desc()).offset(offset).limit(size))
        return {"items": [public(entry) for entry in rows], "total": total}

@app.get("/api/search/semantic")
def semantic_search(q: str = Query(min_length=2, max_length=250),
                    size: int = Query(12, ge=1, le=30), owner: str = Depends(user_id)):
    if not settings.semantic_search:
        raise HTTPException(409, "Search by meaning is disabled on this installation.")
    if len(q.strip()) < 2:
        raise HTTPException(422, "Enter at least two characters.")
    from backend.semantic import search
    limit("semantic-search:" + owner, 20)
    try:
        return {"items": search(owner, q.strip(), size)}
    except (OSError, RuntimeError) as exc:
        logger.error("Semantic search failed. Exception class %s", type(exc).__name__)
        raise HTTPException(503, "The local search model is unavailable. You can search by exact words.") from exc

@app.get("/api/analytics")
def analytics(owner: str = Depends(user_id)):
    with Session() as db:
        groups = db.execute(select(Recording.status, Recording.language, func.count(), func.sum(Recording.duration))
                            .where(Recording.owner == owner).group_by(Recording.status, Recording.language))
        statuses, languages, duration = {}, {}, 0.0
        for status, language, count, seconds in groups:
            statuses[status] = statuses.get(status, 0) + count
            if status == "completed":
                key = language or "und"
                languages[key] = languages.get(key, 0) + count
                duration += seconds or 0
        return {"total": sum(statuses.values()), "states": statuses, "languages": languages, "duration": duration}

@app.get("/api/evidence")
def evidence(_: str = Depends(user_id)):
    result = {}
    for key in ("baseline", "hf-baseline", "adapted", "wav2vec", "training", "tuning", "translation", "diarization",
                "quality-base", "quantized-adapter", "codeswitch", "hinglish", "noisy", "switch-stress",
                "expanded-baseline", "expanded-quality"):
        file = settings.evidence / (key + ".json")
        if file.is_file():
            with file.open(encoding="utf-8") as handle:
                result[key] = json.load(handle)
    if "codeswitch" not in result and "hinglish" in result:
        result["codeswitch"] = result.pop("hinglish")
    return result

@app.get("/api/recordings/{identifier}")
def recording(identifier: str, owner: str = Depends(user_id)):
    with Session() as db:
        return public(owned(db, identifier, owner), True)

@app.post("/api/recordings/{identifier}/retry", status_code=202)
def retry(identifier: str, background: BackgroundTasks, owner: str = Depends(user_id)):
    limit("retry:" + owner, 10)
    with Session.begin() as db:
        record = owned(db, identifier, owner)
        if record.status != "failed" or not stored_media_exists(db, identifier):
            raise HTTPException(409, "Retry requires a failed recording with audio available.")
        updated = db.execute(update(Recording).where(Recording.id == identifier, Recording.status == "failed")
                             .values(status="queued", error=None)).rowcount
        if not updated:
            raise HTTPException(409, "A retry is already running.")
    if settings.hosted:
        process(identifier)
        with Session() as db:
            return {"status": db.get(Recording, identifier).status}
    schedule(identifier, background)
    return {"status": "queued"}

@app.delete("/api/recordings/{identifier}", status_code=204)
def delete_recording(identifier: str, owner: str = Depends(user_id)):
    with Session.begin() as db:
        entry = owned(db, identifier, owner)
        if entry.status in {"queued", "processing"} or identifier in active:
            raise HTTPException(409, "Wait for processing or stop the active recording.")
        audio_path(identifier).unlink(missing_ok=True)
        live_path(identifier).unlink(missing_ok=True)
        db.delete(entry)

@app.api_route("/api/recordings/{identifier}/media", methods=["GET", "HEAD"])
def media(identifier: str, request: Request, owner: str = Depends(user_id)):
    with Session() as db:
        entry = owned(db, identifier, owner)
        if not (entry.keep_audio and entry.status == "completed" and stored_media_exists(db, identifier)):
            raise HTTPException(404, "Media is not available for this recording.")
        if settings.hosted:
            payload = db.get(RecordingMedia, identifier).content
            length = len(payload)
            headers = {"Accept-Ranges": "bytes"}
            if requested := request.headers.get("range"):
                match = re.fullmatch(r"bytes=(\d+)-(\d*)", requested)
                if not match or (start := int(match[1])) >= length:
                    return Response(status_code=416, headers={"Content-Range": f"bytes */{length}"})
                end = min(int(match[2]) if match[2] else length - 1, length - 1)
                if end < start:
                    return Response(status_code=416, headers={"Content-Range": f"bytes */{length}"})
                headers.update({"Content-Range": f"bytes {start}-{end}/{length}", "Content-Length": str(end-start+1)})
                return Response(b"" if request.method == "HEAD" else payload[start:end+1], status_code=206,
                                headers=headers, media_type=entry.media_type)
            headers["Content-Length"] = str(length)
            return Response(b"" if request.method == "HEAD" else payload, headers=headers, media_type=entry.media_type)
        return FileResponse(audio_path(identifier), media_type=entry.media_type)

@app.patch("/api/recordings/{identifier}/segments")
def edit(identifier: str, data: TranscriptEdit, owner: str = Depends(user_id)):
    with Session.begin() as db:
        entry = owned(db, identifier, owner)
        if entry.status != "completed" or entry.revision != data.revision:
            raise HTTPException(409, "The transcript changed. Reload it before editing.")
        old = {s["id"]: s for s in entry.result["segments"]}
        if len({s.id for s in data.segments}) != len(data.segments):
            raise HTTPException(422, "Each cue must have a unique ID.")
        previous, cues, labels = 0.0, [], {}
        content_changed = len(old) != len(data.segments)
        for s in data.segments:
            if s.start < previous or s.end > entry.duration + 0.001:
                raise HTTPException(422, "Cue times must be ordered and stay within the recording.")
            original = old.get(s.id, {})
            if original.get("speaker") and s.speaker and s.speaker != original["speaker"]:
                labels.setdefault(original["speaker"], set()).add(s.speaker)
            fields = s.model_dump(exclude={"reviewed"})
            edited_text = s.text != original.get("text")
            content_changed |= any(original.get(key) != value for key, value in fields.items())
            cue = {**original, **fields, "language": original.get("language") or entry.language}
            cue["reviewed"] = s.reviewed if s.reviewed is not None else not edited_text and original.get("reviewed", False)
            if edited_text:
                cue.pop("avg_logprob", None)
            cues.append(cue)
            previous = s.end
        timeline = [{**turn, "speaker": next(iter(labels[turn["speaker"]]))}
                    if len(labels.get(turn["speaker"], ())) == 1 else turn for turn in entry.result.get("speakers", [])]
        result = {**entry.result, "segments": cues, "speakers": timeline}
        fields = {"result": result, "revision": data.revision + 1}
        if content_changed:
            fields.update(translations={}, search_text=search_text(entry.title, cues))
        changed = db.execute(update(Recording).where(Recording.id == identifier, Recording.revision == data.revision)
                             .values(**fields)).rowcount
        if not changed:
            raise HTTPException(409, "The transcript changed. Reload it before editing.")
        db.refresh(entry)
        return public(entry, True)

@app.post("/api/recordings/{identifier}/translations")
def create_translation(identifier: str, data: TranslationRequest, owner: str = Depends(user_id)):
    limit("translate:" + owner, 6)
    if not settings.translate:
        raise HTTPException(409, "Local translation is disabled on this installation.")
    if not normalize_hint(data.target) or data.target not in M2M_LANGUAGES:
        raise HTTPException(422, "Select a supported target language.")
    with Session() as db:
        entry = owned(db, identifier, owner)
        if entry.status != "completed":
            raise HTTPException(409, "Wait for transcription to finish.")
        if data.target in entry.translations:
            return {data.target: entry.translations[data.target]}
        revision, segments, source = entry.revision, entry.result["segments"], entry.language
    try:
        from ml.inference.enrichment import translate
        translated = translate(segments, data.target, source)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        logger.error("Translation failed. Exception class %s", type(exc).__name__)
        raise HTTPException(503, "The local translation model is unavailable.") from exc
    with Session.begin() as db:
        entry = db.scalar(select(Recording).where(Recording.id == identifier, Recording.owner == owner).with_for_update())
        if not entry or entry.revision != revision:
            raise HTTPException(409, "The transcript changed during translation. Try again.")
        entry.translations = {**entry.translations, data.target: translated}
        return {data.target: translated}

@app.get("/api/recordings/{identifier}/analysis")
def intelligence(identifier: str, owner: str = Depends(user_id)):
    with Session() as db:
        entry = owned(db, identifier, owner)
        if entry.status != "completed":
            raise HTTPException(409, "Wait for transcription to finish.")
        return analyze(entry.result["segments"])

@app.get("/api/recordings/{identifier}/export/{fmt}")
def download(identifier: str, fmt: str, lang: str = Query("", max_length=8),
             width: int = Query(42, ge=16, le=100), owner: str = Depends(user_id)):
    if fmt not in {"txt", "json", "csv", "srt", "vtt"}:
        raise HTTPException(404, "Export format not found.")
    with Session() as db:
        entry = owned(db, identifier, owner)
        if entry.status != "completed":
            raise HTTPException(409, "Wait for transcription to finish.")
        segments = entry.translations.get(lang) if lang else entry.result["segments"]
        if segments is None:
            raise HTTPException(404, "Translation not found.")
        content, kind = export(segments, fmt, width)
        return Response(content, media_type=kind, headers={
            "Content-Disposition": f'attachment; filename="speechsense-{identifier}.{fmt}"'})

