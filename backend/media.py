from pathlib import Path
import re
import uuid

from backend.config import settings

def audio_path(identifier: str) -> Path:
    return settings.root / (str(uuid.UUID(identifier)) + ".media")

def live_path(identifier: str) -> Path:
    return audio_path(identifier).with_suffix(".pcm")

def clean_title(name: str) -> str:
    basename = re.split(r"[\\/]", name)[-1]
    return re.sub(r"[\x00-\x1f\x7f]", "", basename).strip()[:180] or "Untitled recording"

def search_text(title: str, segments: list[dict]) -> str:
    return "\n".join([title] + [s["text"] for s in segments]).casefold()


def stored_media_exists(db, identifier: str) -> bool:
    if not settings.hosted:
        return audio_path(identifier).is_file()
    from backend.db import RecordingMedia
    from sqlalchemy import select
    return db.scalar(select(RecordingMedia.recording_id).where(RecordingMedia.recording_id == identifier)) is not None

def save_recording_media(db, identifier: str, path: Path):
    if settings.hosted:
        from backend.db import RecordingMedia
        content = path.read_bytes()
        if len(content) > settings.max_bytes:
            raise ValueError("Audio exceeds the 4 MB deployment limit.")
        db.merge(RecordingMedia(recording_id=identifier, content=content))

def restore_recording_media(db, identifier: str, path: Path):
    if settings.hosted and not path.is_file():
        from backend.db import RecordingMedia
        record = db.get(RecordingMedia, identifier)
        if record:
            path.write_bytes(record.content)
