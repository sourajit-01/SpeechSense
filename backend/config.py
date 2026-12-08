from dataclasses import dataclass
import os
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    hosted: bool
    root: Path
    database: str
    secret: str
    origins: tuple[str, ...]
    secure_cookie: bool
    broker: str
    max_bytes: int
    max_seconds: int
    retention_days: int
    evidence: Path
    translate: bool
    diarize: bool
    redis: str
    semantic_search: bool

    @classmethod
    def from_environment(cls):
        hosted = os.getenv("VERCEL") == "1"
        root = Path(os.getenv("SPEECH_STORAGE", "/tmp/speechsense-private" if hosted else "var/private")).resolve()
        if hosted:
            os.environ.setdefault("HF_HOME", "/tmp/speechsense-models")
            os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
            os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "100")
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            os.environ.setdefault("SPEECH_CPU_THREADS", "2")
        database = os.getenv("DATABASE_URL", "")
        if hosted and not database.startswith(("postgresql://", "postgresql+psycopg://")):
            raise RuntimeError("SpeechSense on Vercel requires a Neon PostgreSQL connection.")
        if database.startswith("postgresql://"):
            database = database.replace("postgresql://", "postgresql+psycopg://", 1)
        secret = os.getenv("SPEECH_JWT_SECRET", "")
        secure = hosted or os.getenv("SPEECH_SECURE_COOKIE") == "1"
        if not secret and not secure:
            import secrets
            secret = secrets.token_urlsafe(48)
        if len(secret) < 32:
            raise RuntimeError("Set SPEECH_JWT_SECRET to a random value with at least 32 characters.")
        defaults = "" if hosted else "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000"
        origins = [x.strip() for x in os.getenv("SPEECH_ORIGINS", defaults).split(",") if x.strip()]
        if hosted and (preview := os.getenv("VERCEL_URL")):
            origins.append("https://" + preview)
        return cls(
            hosted=hosted, root=root, database=database or "sqlite:///var/speechsense.sqlite",
            secret=secret, origins=tuple(origins), secure_cookie=secure, broker="" if hosted else os.getenv("CELERY_BROKER_URL", ""),
            max_bytes=min(int(os.getenv("SPEECH_MAX_BYTES", str(250 * 1024 * 1024))), 4_000_000) if hosted else int(os.getenv("SPEECH_MAX_BYTES", str(250 * 1024 * 1024))),
            max_seconds=min(int(os.getenv("SPEECH_MAX_SECONDS", "7200")), 120) if hosted else int(os.getenv("SPEECH_MAX_SECONDS", "7200")),
            retention_days=int(os.getenv("SPEECH_RETENTION_DAYS", "30")),
            evidence=Path(os.getenv("SPEECH_EVIDENCE", "docs/evidence")),
            translate=os.getenv("SPEECH_ENABLE_TRANSLATION", "1") == "1",
            diarize=os.getenv("SPEECH_ENABLE_DIARIZATION") == "1",
            redis=os.getenv("SPEECH_RATE_REDIS", ""),
            semantic_search=os.getenv("SPEECH_ENABLE_SEMANTIC_SEARCH", "1") == "1",
        )

settings = Settings.from_environment()

