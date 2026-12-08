from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, LargeBinary, String, Text, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from backend.config import settings

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    keep_audio: Mapped[bool] = mapped_column(Boolean, default=False)

class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    owner: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    language_hint: Mapped[str | None] = mapped_column(String(8))
    language: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(24), index=True)
    created: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    updated: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now, index=True)
    duration: Mapped[float | None] = mapped_column(Float)
    media_type: Mapped[str | None] = mapped_column(String(40))
    keep_audio: Mapped[bool] = mapped_column(Boolean, default=False)
    denoise: Mapped[bool] = mapped_column(Boolean, default=False)
    diarize: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict | None] = mapped_column(JSON)
    translations: Mapped[dict] = mapped_column(JSON, default=dict)
    revision: Mapped[int] = mapped_column(default=0)
    search_text: Mapped[str] = mapped_column(Text, default="")

class RecordingMedia(Base):
    __tablename__ = "recording_media"
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


class SegmentIndex(Base):
    __tablename__ = "segment_indexes"
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column()
    encoder: Mapped[str] = mapped_column(Text)
    vectors: Mapped[bytes] = mapped_column(LargeBinary)

engine = create_engine(settings.database, pool_pre_ping=True, **({"pool_size": 2, "max_overflow": 1} if settings.hosted else {}))
Session = sessionmaker(bind=engine, expire_on_commit=False)

if settings.database.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def sqlite_settings(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=WAL")

def setup():
    settings.root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if settings.database.startswith("postgresql"):
        with engine.begin() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(888296120)"))
            Base.metadata.create_all(connection)
    else:
        Base.metadata.create_all(engine)

