"""The jobs database (SQLite via SQLModel): the Job table, upserts and queries."""

import os
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Engine, func, inspect, text
from sqlmodel import Field, Session, SQLModel, col, create_engine, select

DEFAULT_DB_PATH = Path("data/jobpilot.db")


class JobStatus(StrEnum):
    new = "new"
    shortlisted = "shortlisted"
    applied = "applied"
    rejected = "rejected"
    oa = "oa"
    interview = "interview"
    offer = "offer"
    skipped = "skipped"


class JobIn(BaseModel):
    """A job as a collector (or `jobpilot add`) produces it, before it is stored."""

    source: str  # greenhouse | lever | ashby | manual
    company: str
    title: str
    location: str | None = None
    url: str
    jd_text: str
    posted_at: datetime | None = None  # timezone-aware UTC


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    source: str
    company: str = Field(index=True)
    title: str
    location: str | None = None
    url: str = Field(unique=True, index=True)
    jd_text: str
    posted_at: datetime | None = None
    fetched_at: datetime
    status: JobStatus = Field(default=JobStatus.new, index=True)
    score: float | None = None
    notes: str | None = None
    # Phase 5: cached LLM parse of jd_text (JSON), and the fit score's explanation.
    parsed: str | None = None
    eligible: bool | None = None
    score_why: str | None = None
    # Phase 6: when you applied (set automatically when a job moves to Applied or later),
    # and the latest tailored PDF, relative to the output folder.
    applied_at: datetime | None = None
    resume_path: str | None = None
    # When JobPilot first saw this posting (fetched_at changes on every collect).
    first_seen_at: datetime | None = None


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite drops the timezone: read datetimes back as aware UTC."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


def get_engine(path: Path | None = None) -> Engine:
    """Engine for the DB at ``path`` (default: $JOBPILOT_DB or data/jobpilot.db)."""
    path = path or Path(os.environ.get("JOBPILOT_DB", DEFAULT_DB_PATH))
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    SQLModel.metadata.create_all(engine)
    _add_missing_columns(engine)
    return engine


def _add_missing_columns(engine: Engine) -> None:
    """Tiny migration: add new (nullable) Job columns to a database made by an older version."""
    existing = {c["name"] for c in inspect(engine).get_columns("job")}
    table = Job.__table__  # type: ignore[attr-defined]
    with engine.begin() as conn:
        for column in table.columns:
            if column.name not in existing and column.nullable:
                kind = column.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE job ADD COLUMN "{column.name}" {kind}'))
        # Jobs from before first_seen_at existed: their last fetch is the best guess.
        conn.execute(text("UPDATE job SET first_seen_at = fetched_at WHERE first_seen_at IS NULL"))


def upsert_jobs(
    session: Session, jobs: list[JobIn], now: datetime | None = None
) -> tuple[int, int]:
    """Insert new jobs, refresh existing ones (matched by url). Returns (new, updated).

    Refreshing keeps your own fields: status, score and notes. If the description
    changed, the cached parse is cleared so it gets parsed again.
    """
    now = now or utcnow()
    new = updated = 0
    for job in jobs:
        existing = session.exec(select(Job).where(Job.url == job.url)).first()
        if existing is None:
            session.add(Job(**job.model_dump(), fetched_at=now, first_seen_at=now))
            new += 1
        else:
            if existing.jd_text != job.jd_text:
                existing.parsed = None  # description changed: parse it again
            for key, value in job.model_dump(exclude={"url"}).items():
                setattr(existing, key, value)
            existing.fetched_at = now
            session.add(existing)
            updated += 1
    session.commit()
    return new, updated


def list_jobs(session: Session, status: JobStatus | None = None, limit: int = 50) -> list[Job]:
    """Newest postings first (jobs without a date last)."""
    query = select(Job)
    if status is not None:
        query = query.where(Job.status == status)
    query = query.order_by(col(Job.posted_at).desc().nulls_last(), col(Job.id).desc()).limit(limit)
    return list(session.exec(query).all())


def posted_within(hours: float, now: datetime | None = None) -> ColumnElement[bool]:
    """Filter: posted in the last ``hours`` (or first seen then, if the board gives no date)."""
    cutoff = (now or utcnow()) - timedelta(hours=hours)
    return func.coalesce(col(Job.posted_at), col(Job.first_seen_at)) >= cutoff
