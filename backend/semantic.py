"""Search owned, completed transcripts with versioned local embeddings."""
from heapq import nlargest

import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.db import Recording, SegmentIndex, Session
from ml.inference.embeddings import DIMENSIONS, embed, model_fingerprint

def _cache(identifier: str, revision: int, encoder: str, matrix: np.ndarray):
    payload = matrix.astype("<f2").tobytes()
    try:
        with Session.begin() as db:
            latest = db.get(Recording, identifier)
            if not latest or latest.revision != revision:
                return
            row = db.get(SegmentIndex, identifier)
            if row:
                row.revision, row.encoder, row.vectors = revision, encoder, payload
            else:
                db.add(SegmentIndex(recording_id=identifier, revision=revision, encoder=encoder, vectors=payload))
    except IntegrityError:
        # A parallel query may create the same cache row or a recording may be deleted.
        pass

def search(owner: str, query: str, size: int) -> list[dict]:
    with Session() as db:
        records = db.execute(
            select(Recording, SegmentIndex).outerjoin(
                SegmentIndex, SegmentIndex.recording_id == Recording.id
            ).where(Recording.owner == owner, Recording.status == "completed")
        ).all()
    records = [(r, cached) for r, cached in records if r.result and r.result.get("segments")]
    if not records:
        return []
    encoder = model_fingerprint()
    needle = embed([query], "query")[0]
    candidates = []
    for record, cached in records:
        segments = record.result["segments"]
        if (cached and cached.revision == record.revision and cached.encoder == encoder
                and len(cached.vectors) == len(segments) * DIMENSIONS * 2):
            matrix = np.frombuffer(cached.vectors, dtype="<f2").reshape(len(segments), DIMENSIONS).astype(np.float32)
        else:
            matrix = embed([cue["text"] for cue in segments], "passage")
            _cache(record.id, record.revision, encoder, matrix)
        scores = matrix @ needle
        indexes = nlargest(size, range(len(segments)), key=lambda index: scores[index])
        for index in indexes:
            cue = segments[index]
            candidates.append({
                "recording_id": record.id, "title": record.title, "revision": record.revision,
                "segment_id": cue["id"], "start": cue["start"], "end": cue["end"], "text": cue["text"],
                "language": cue.get("language") or record.language, "similarity": float(scores[index]),
            })

    with Session() as db:
        revisions = dict(db.execute(select(Recording.id, Recording.revision).where(Recording.owner == owner)).all())
    return nlargest(size, (item for item in candidates if revisions.get(item["recording_id"]) == item["revision"]),
                    key=lambda item: item["similarity"])

