"""FastAPI backend for the tracker dashboard. Start it with `jobpilot serve`.

Every route is served at its plain path (e.g. /jobs, see /docs) and again under /api
for the web dashboard. It only ever listens on localhost: it holds your personal data.
"""

import hashlib
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlmodel import Session, col, func, select

from jobpilot.api.profile import Profile, build_profile
from jobpilot.api.schemas import (
    CoverageOut,
    JobDetail,
    JobOut,
    JobPage,
    JobPatch,
    ManualJobIn,
    Stats,
    TailorOut,
)
from jobpilot.api.stats import APPLIED_OR_LATER, compute_stats, followups
from jobpilot.config import DEFAULT_SETTINGS_PATH, ConfigError, Settings, load_settings
from jobpilot.jobs.db import Job, JobStatus, get_engine, posted_within, utcnow
from jobpilot.jobs.match import find_job_for_url
from jobpilot.jobs.parse import ParsedJob, get_parsed, parse_job_text
from jobpilot.jobs.score import score_job
from jobpilot.llm import LLMError, complete_json
from jobpilot.models import MasterResume
from jobpilot.resume.loader import DEFAULT_MASTER_PATH, MasterResumeError, load_master
from jobpilot.resume.pipeline import tailor_and_render
from jobpilot.resume.rank import master_terms
from jobpilot.resume.render import RenderError
from jobpilot.resume.report import DEFAULT_OUTPUT_ROOT

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

CompleteJson = Callable[..., BaseModel]

# --- dependencies (tests override these) ----------------------------------------------


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


def get_llm() -> CompleteJson:
    return complete_json


def get_master() -> MasterResume:
    try:
        return load_master(DEFAULT_MASTER_PATH)
    except MasterResumeError as exc:
        raise HTTPException(400, str(exc)) from exc


def get_settings() -> Settings:
    try:
        return load_settings(DEFAULT_SETTINGS_PATH)
    except ConfigError as exc:
        raise HTTPException(400, str(exc)) from exc


def get_output_root() -> Path:
    return DEFAULT_OUTPUT_ROOT


SessionDep = Annotated[Session, Depends(get_session)]
LLMDep = Annotated[CompleteJson, Depends(get_llm)]
MasterDep = Annotated[MasterResume, Depends(get_master)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
OutputDep = Annotated[Path, Depends(get_output_root)]

router = APIRouter()


# --- jobs -------------------------------------------------------------------------------


@router.get("/jobs", response_model=JobPage, tags=["jobs"])
def list_jobs(
    session: SessionDep,
    status: Annotated[list[JobStatus] | None, Query()] = None,
    min_score: float | None = None,
    eligible: bool | None = None,
    posted_within_hours: Annotated[float | None, Query(gt=0)] = None,
    sort: Annotated[str, Query(pattern="^(score|posted|applied)$")] = "score",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobPage:
    """Jobs, best score first by default. Filter by one or more statuses."""
    query = select(Job)
    if status:
        query = query.where(col(Job.status).in_(status))
    if min_score is not None:
        query = query.where(col(Job.score) >= min_score)
    if eligible is not None:
        query = query.where(Job.eligible == eligible)
    if posted_within_hours is not None:
        query = query.where(posted_within(posted_within_hours))
    total = session.exec(select(func.count()).select_from(query.subquery())).one()
    rows = session.exec(query.order_by(*_order(sort)).limit(limit).offset(offset)).all()
    return JobPage(
        items=[JobOut.from_job(j) for j in rows], total=total, limit=limit, offset=offset
    )


def _order(sort: str) -> list:
    newest = col(Job.posted_at).desc().nulls_last()
    if sort == "posted":
        return [newest, col(Job.id).desc()]
    if sort == "applied":
        return [col(Job.applied_at).desc().nulls_last(), col(Job.id).desc()]
    return [col(Job.score).desc().nulls_last(), newest, col(Job.id).desc()]


@router.get("/jobs/match", response_model=JobOut, tags=["extension"])
def match_job(url: str, session: SessionDep) -> JobOut:
    """The job for an application page (used by the browser extension)."""
    job = find_job_for_url(session, url)
    if job is None:
        raise HTTPException(404, "This page doesn't match a job in JobPilot")
    return JobOut.from_job(job)


@router.get("/profile", response_model=Profile, tags=["extension"])
def profile(master: MasterDep, settings: SettingsDep) -> Profile:
    """Your details for filling application forms. Never sent to the LLM."""
    return build_profile(master, settings)


@router.get("/jobs/{job_id}", response_model=JobDetail, tags=["jobs"])
def get_job(job_id: int, session: SessionDep) -> JobDetail:
    """Everything about one job, including the parsed requirements."""
    return JobDetail.from_job(_find(session, job_id))


@router.patch("/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def update_job(job_id: int, patch: JobPatch, session: SessionDep) -> JobOut:
    """Change status, notes or applied_at. Moving to Applied (or later) sets applied_at."""
    job = _find(session, job_id)
    sent = patch.model_fields_set
    if "status" in sent:
        if patch.status is None:
            raise HTTPException(422, "status can't be null")
        job.status = patch.status
        if patch.status in APPLIED_OR_LATER and job.applied_at is None:
            job.applied_at = utcnow()
    if "notes" in sent:
        job.notes = patch.notes or None
    if "applied_at" in sent:
        job.applied_at = patch.applied_at
    session.add(job)
    session.commit()
    session.refresh(job)
    return JobOut.from_job(job)


@router.post("/jobs/manual", response_model=JobDetail, status_code=201, tags=["jobs"])
def add_manual_job(
    body: ManualJobIn, session: SessionDep, llm: LLMDep, master: MasterDep, settings: SettingsDep
) -> JobDetail:
    """Add a job found anywhere (LinkedIn, Internshala...) from its pasted description.

    The description is parsed once (company, title, skills, eligibility) and scored.
    """
    jd_text = body.jd_text.strip()
    try:
        parsed = parse_job_text(jd_text, llm)
    except LLMError as exc:
        raise HTTPException(502, f"Couldn't read the description: {exc}") from exc
    url = body.url or f"manual:{hashlib.sha256(jd_text.encode()).hexdigest()[:16]}"
    job = session.exec(select(Job).where(Job.url == url)).first() or Job(
        source="manual", url=url, company="", title="", jd_text="", fetched_at=utcnow()
    )
    job.company = body.company or parsed.company or "Unknown company"
    job.title = body.title or parsed.role or "Unknown role"
    job.location = body.location or job.location
    job.jd_text, job.parsed = jd_text, parsed.model_dump_json()
    _apply_score(job, parsed, master, settings)
    session.add(job)
    session.commit()
    session.refresh(job)
    return JobDetail.from_job(job)


def _apply_score(job: Job, parsed: ParsedJob, master: MasterResume, settings: Settings) -> None:
    result = score_job(job, parsed, master_terms(master), settings, utcnow())
    job.score, job.eligible, job.score_why = result.score, result.eligible, result.why


@router.post("/jobs/{job_id}/tailor", response_model=TailorOut, tags=["jobs"])
def tailor_job(
    job_id: int, session: SessionDep, llm: LLMDep, master: MasterDep, out_root: OutputDep
) -> TailorOut:
    """Tailor your resume to this job and render the PDF (takes a minute on the free tier).

    Uses the cached parse when there is one, so only the tailoring itself calls the LLM.
    """
    job = _find(session, job_id)
    try:
        reqs = get_parsed(job) or parse_job_text(job.jd_text, llm)
        result = tailor_and_render(master, reqs, out_root / "jobs" / str(job_id), llm)
    except LLMError as exc:
        raise HTTPException(502, f"The LLM call failed: {exc}") from exc
    except (RenderError, ValueError) as exc:
        raise HTTPException(500, str(exc)) from exc
    job.resume_path = result.render.pdf_path.relative_to(out_root).as_posix()
    session.add(job)
    session.commit()
    cov = result.render.coverage
    return TailorOut(
        pdf_url=f"/files/{job.resume_path}",
        pages=result.render.pages,
        one_page=result.render.one_page,
        coverage=CoverageOut(
            matched=cov.matched, missing=cov.missing, not_in_master=cov.not_in_master
        ),
        warnings=result.warnings,
    )


@router.get("/followups", response_model=list[JobOut], tags=["jobs"])
def list_followups(session: SessionDep, days: Annotated[int, Query(ge=1)] = 7) -> list[JobOut]:
    """Applied more than ``days`` ago with no update since: time to follow up."""
    return [JobOut.from_job(j) for j in followups(session, utcnow(), days)]


@router.get("/stats", response_model=Stats, tags=["stats"])
def stats(session: SessionDep) -> Stats:
    """Counts per status, response rate, applications per week, funnel."""
    return compute_stats(session, utcnow())


@router.get("/files/{path:path}", tags=["files"])
def get_file(path: str, out_root: OutputDep) -> FileResponse:
    """Serve a generated file (tailored PDF) from the output folder, nothing else."""
    root = out_root.resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(target)


def _find(session: Session, job_id: int) -> Job:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(404, f"No job with id {job_id}")
    return job


# --- app ----------------------------------------------------------------------------------


def _use_demo_data(app: FastAPI) -> None:
    """`jobpilot demo --serve`: the example resume, the fake LLM, demo output folder."""
    from jobpilot.demo import DEMO_MASTER_PATH, DEMO_ROOT, DemoLLM

    llm = DemoLLM()
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_master] = lambda: load_master(DEMO_MASTER_PATH)
    app.dependency_overrides[get_output_root] = lambda: DEMO_ROOT


def create_app(engine: Engine | None = None) -> FastAPI:
    app = FastAPI(
        title="JobPilot",
        description="Track internships, tailor resumes, follow up. Local use only.",
    )
    app.state.engine = engine or get_engine()
    if os.environ.get("JOBPILOT_DEMO"):
        _use_demo_data(app)
    app.include_router(router)
    app.include_router(router, prefix="/api", include_in_schema=False)
    if WEB_DIST.is_dir():  # built dashboard (npm run build): served at /
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app
