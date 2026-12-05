"""Request and response bodies for the dashboard API."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from jobpilot.jobs.db import Job, JobStatus, as_utc
from jobpilot.jobs.parse import ParsedJob, get_parsed


class JobOut(BaseModel):
    id: int
    source: str
    company: str
    title: str
    location: str | None
    url: str
    status: JobStatus
    posted_at: datetime | None
    fetched_at: datetime
    applied_at: datetime | None
    score: float | None
    eligible: bool | None
    score_why: str | None
    notes: str | None
    resume_url: str | None = Field(description="Latest tailored PDF, if any.")

    @classmethod
    def from_job(cls, job: Job) -> "JobOut":
        return cls(**_job_fields(job))


class JobDetail(JobOut):
    jd_text: str
    parsed: ParsedJob | None

    @classmethod
    def from_job(cls, job: Job) -> "JobDetail":
        return cls(**_job_fields(job), jd_text=job.jd_text, parsed=get_parsed(job))


def _job_fields(job: Job) -> dict:
    assert job.id is not None
    return {
        "id": job.id,
        "source": job.source,
        "company": job.company,
        "title": job.title,
        "location": job.location,
        "url": job.url,
        "status": job.status,
        "posted_at": as_utc(job.posted_at),
        "fetched_at": as_utc(job.fetched_at),
        "applied_at": as_utc(job.applied_at),
        "score": job.score,
        "eligible": job.eligible,
        "score_why": job.score_why,
        "notes": job.notes,
        "resume_url": f"/files/{job.resume_path}" if job.resume_path else None,
    }


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    limit: int
    offset: int


class JobPatch(BaseModel):
    """Only the fields you send are changed. Send null to clear notes or applied_at."""

    status: JobStatus | None = None
    notes: str | None = None
    applied_at: datetime | None = None


class ManualJobIn(BaseModel):
    jd_text: str = Field(min_length=20, description="The pasted job description.")
    url: str | None = Field(default=None, description="Link to the posting, if you have one.")
    company: str | None = Field(default=None, description="Read from the JD if omitted.")
    title: str | None = Field(default=None, description="Read from the JD if omitted.")
    location: str | None = None


class CoverageOut(BaseModel):
    matched: list[str]
    missing: list[str]
    not_in_master: list[str]


class TailorOut(BaseModel):
    pdf_url: str
    pages: int
    one_page: bool
    coverage: CoverageOut
    warnings: list[str]


class WeekCount(BaseModel):
    week_start: date
    count: int


class FunnelStage(BaseModel):
    stage: str
    count: int


class Stats(BaseModel):
    by_status: dict[JobStatus, int]
    applied_total: int
    responded: int
    response_rate: float = Field(description="Share of applications that got any answer.")
    per_week: list[WeekCount]
    funnel: list[FunnelStage]
    followups_due: int
