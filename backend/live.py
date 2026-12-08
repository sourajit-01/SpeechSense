"""Resumable PCM frame ingestion with provisional Whisper decoding."""
import asyncio
from pathlib import Path
import struct
import wave

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import update

from backend.config import settings
from backend.db import Recording, Session, now
from backend.media import audio_path, live_path, save_recording_media
from ml.inference.asr import transcribe
from ml.preprocessing.audio import RATE, is_silent

FRAME_SAMPLES = RATE // 10
FRAME_BYTES = FRAME_SAMPLES * 2
PARTIAL_FRAMES = 20
FINAL_FRAMES = 55
active: set[str] = set()

def waveform(raw: Path, identifier: str):
    target = audio_path(identifier)
    with wave.open(str(target), "wb") as writer, raw.open("rb") as reader:
        writer.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        while packet := reader.read(128 * 1024):
            writer.writeframesraw(packet)
    return target

async def stream(socket: WebSocket, identifier: str, language: str | None, schedule):
    if identifier in active:
        await socket.close(4409)
        return
    active.add(identifier)
    raw = live_path(identifier)
    try:
        await socket.accept()
        raw.touch(mode=0o600, exist_ok=True)
        with raw.open("r+b") as file:
            stored = file.seek(0, 2) // FRAME_BYTES
            file.truncate(stored * FRAME_BYTES)
            with Session() as db:
                record = db.get(Recording, identifier)
                state = record.result or {}
                cursor = min(int(state.get("live_cursor", 0)), stored)
                finals = state.get("segments", [])
            await socket.send_json({"type": "ready", "next": stored, "segments": finals})
            maximum = min(settings.max_seconds * 10, settings.max_bytes // FRAME_BYTES)
            while True:
                event = await asyncio.wait_for(socket.receive(), timeout=60)
                if event["type"] == "websocket.disconnect":
                    return
                payload = event.get("bytes")
                if event.get("text") == "stop":
                    if not stored:
                        await socket.send_json({"type": "error", "message": "Record audio before saving."})
                        await socket.close(4400)
                        return
                    file.close()
                    target = waveform(raw, identifier)
                    with Session.begin() as db:
                        save_recording_media(db, identifier, target)
                        db.execute(update(Recording).where(Recording.id == identifier, Recording.status == "live")
                                   .values(status="queued", result=None, duration=stored / 10))
                    raw.unlink(missing_ok=True)
                    await schedule(identifier)
                    await socket.send_json({"type": "saved", "id": identifier})
                    await socket.close()
                    return
                if payload is None or len(payload) != FRAME_BYTES + 4:
                    await socket.close(4400)
                    return
                sequence = struct.unpack_from("<I", payload)[0]
                if sequence > stored or (sequence == stored and stored >= maximum):
                    await socket.send_json({"type": "error", "message": "Frame order or recording limit exceeded."})
                    await socket.close(4400)
                    return
                if sequence < stored:
                    await socket.send_json({"type": "ack", "next": stored})
                    continue
                file.seek(stored * FRAME_BYTES)
                file.write(payload[4:])
                file.flush()
                stored += 1
                await socket.send_json({"type": "ack", "next": stored})
                frames = stored - cursor
                silence = False
                if frames >= PARTIAL_FRAMES and stored % 5 == 0:
                    file.seek((stored - 4) * FRAME_BYTES)
                    recent = np.frombuffer(file.read(4 * FRAME_BYTES), dtype="<i2").astype(np.float32) / 32768
                    silence = is_silent(recent, threshold=0.007)
                final = frames >= FINAL_FRAMES or silence
                partial = frames == PARTIAL_FRAMES
                if final or partial:
                    file.seek(cursor * FRAME_BYTES)
                    values = np.frombuffer(file.read(frames * FRAME_BYTES), dtype="<i2").astype(np.float32) / 32768
                    try:
                        result = await asyncio.to_thread(transcribe, values, language, offset=cursor / 10)
                    except Exception:
                        await socket.send_json({"type": "error", "message": "Live inference failed. You can still save the recording."})
                        result = {"segments": [], "language": None, "latency": None, "rtf": None}
                    if final:
                        for segment in result["segments"]:
                            finals.append({**segment, "id": len(finals) + 1})
                        cursor = stored
                        with Session.begin() as db:
                            db.execute(update(Recording).where(Recording.id == identifier, Recording.status == "live")
                                       .values(result={"live_cursor": cursor, "segments": finals}, updated=now()))
                    await socket.send_json({"type": "final" if final else "partial",
                                            "segments": finals if final else result["segments"],
                                            "language": result["language"], "latency": result["latency"],
                                            "rtf": result["rtf"], "end_frame": stored})
    except (WebSocketDisconnect, TimeoutError):
        return
    finally:
        if raw.exists():
            with Session.begin() as db:
                db.execute(update(Recording).where(Recording.id == identifier, Recording.status == "live")
                           .values(updated=now()))
        active.discard(identifier)

