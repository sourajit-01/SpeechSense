from datetime import timedelta
import logging
from time import perf_counter

from prometheus_client import Counter, Histogram
from sqlalchemy import delete, select, update

from backend.config import settings
from backend.db import Recording, RecordingMedia, Session, now
from backend.media import audio_path, live_path, restore_recording_media, search_text
from ml.preprocessing.audio import AudioError, decode
from ml.inference.asr import transcribe

logger = logging.getLogger(__name__)
outcomes = Counter("speechsense_recordings", "Recording outcomes in the current process", ["outcome"])
latency = Histogram("speechsense_processing_seconds", "Audio processing duration")
MODEL_UNAVAILABLE = "Inference failed. Check model availability and worker configuration, then try again."

def process(identifier: str):
    with Session.begin() as db:
        claimed = db.execute(update(Recording).where(
            Recording.id == identifier, Recording.status == "queued"
        ).values(status="processing")).rowcount
        if not claimed:
            return
        record = db.get(Recording, identifier)
    file = audio_path(identifier)
    began = perf_counter()
    try:
        if settings.hosted and not file.is_file():
            with Session() as db:
                restore_recording_media(db, identifier, file)
        values = decode(file, settings.max_seconds)
        result = transcribe(values, record.language_hint, record.denoise)
        result["speakers"] = []
        if record.diarize and result["segments"]:
            from ml.inference.enrichment import diarize
            result["speakers"] = diarize(values, result["segments"])
        with Session.begin() as db:
            db.execute(update(Recording).where(Recording.id == identifier).values(
                status="completed", result=result, language=result["language"], duration=result["duration"],
                search_text=search_text(record.title, result["segments"]), revision=1, error=None))
        outcomes.labels("completed").inc()
    except Exception as exc:
        message = str(exc) if isinstance(exc, AudioError) else MODEL_UNAVAILABLE
        if not isinstance(exc, AudioError):
            logger.error("Recording processing failed. Exception class %s", type(exc).__name__)
        with Session.begin() as db:
            db.execute(update(Recording).where(Recording.id == identifier).values(status="failed", error=message))
        outcomes.labels("failed").inc()
    finally:
        latency.observe(perf_counter() - began)
        if settings.hosted:
            if not record.keep_audio:
                with Session.begin() as db:
                    db.execute(delete(RecordingMedia).where(RecordingMedia.recording_id == identifier))
            file.unlink(missing_ok=True)
        elif not record.keep_audio:
            file.unlink(missing_ok=True)

def purge():
    cutoff = now() - timedelta(days=settings.retention_days)
    stale = now() - timedelta(hours=3)
    with Session.begin() as db:
        records = db.scalars(select(Recording).where(
            (Recording.created < cutoff) | ((Recording.updated < stale) &
             (Recording.status.in_(["live", "processing", "queued"])))
        )).all()
        for record in records:
            if record.status in {"live", "processing", "queued"} and record.updated >= stale:
                continue
            audio_path(record.id).unlink(missing_ok=True)
            live_path(record.id).unlink(missing_ok=True)
            db.delete(record)

