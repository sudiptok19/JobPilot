"""Pipeline numbers for the dashboard: counts, response rate, applications per week."""

from datetime import date, datetime, timedelta

from sqlmodel import Session, col, func, select

from jobpilot.api.schemas import FunnelStage, Stats, WeekCount
from jobpilot.jobs.db import Job, JobStatus, as_utc

FOLLOWUP_DAYS = 7
WEEKS_SHOWN = 8
# Statuses that mean you've applied (a job only gets here after Applied).
APPLIED_OR_LATER = (JobStatus.applied, JobStatus.oa, JobStatus.interview, JobStatus.offer)
# An application got an answer if it moved on from Applied (a rejection counts too).
RESPONDED = (JobStatus.oa, JobStatus.interview, JobStatus.offer, JobStatus.rejected)


def followups(session: Session, now: datetime, days: int = FOLLOWUP_DAYS) -> list[Job]:
    """Applied more than ``days`` ago and still no update (status is still Applied)."""
    cutoff = now - timedelta(days=days)
    query = (
        select(Job)
        .where(Job.status == JobStatus.applied, col(Job.applied_at).is_not(None))
        .order_by(col(Job.applied_at))
    )
    return [j for j in session.exec(query).all() if as_utc(j.applied_at) <= cutoff]  # type: ignore[operator]


def compute_stats(session: Session, now: datetime) -> Stats:
    by_status = _counts_by_status(session)
    applied_jobs = _applied_jobs(session)
    applied = [as_utc(j.applied_at) for j in applied_jobs]
    responded = sum(1 for j in applied_jobs if j.status in RESPONDED)
    applied_total = len(applied)
    return Stats(
        by_status=by_status,
        applied_total=applied_total,
        responded=responded,
        response_rate=round(responded / applied_total, 3) if applied_total else 0.0,
        per_week=_per_week(applied, now.date()),  # type: ignore[arg-type]
        funnel=_funnel(by_status, applied_total),
        followups_due=len(followups(session, now)),
    )


def _counts_by_status(session: Session) -> dict[JobStatus, int]:
    rows = session.exec(select(Job.status, func.count()).group_by(Job.status)).all()
    counts = dict.fromkeys(JobStatus, 0)
    counts.update({JobStatus(status): n for status, n in rows})
    return counts


def _applied_jobs(session: Session) -> list[Job]:
    return list(session.exec(select(Job).where(col(Job.applied_at).is_not(None))).all())


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())  # Monday


def _per_week(applied: list[datetime], today: date) -> list[WeekCount]:
    this_week = week_start(today)
    weeks = [this_week - timedelta(weeks=i) for i in reversed(range(WEEKS_SHOWN))]
    counts = dict.fromkeys(weeks, 0)
    for when in applied:
        start = week_start(when.date())
        if start in counts:
            counts[start] += 1
    return [WeekCount(week_start=w, count=n) for w, n in counts.items()]


def _funnel(by_status: dict[JobStatus, int], applied_total: int) -> list[FunnelStage]:
    offer = by_status[JobStatus.offer]
    interview = by_status[JobStatus.interview] + offer
    oa = by_status[JobStatus.oa] + interview
    return [
        FunnelStage(stage="Applied", count=applied_total),
        FunnelStage(stage="OA", count=oa),
        FunnelStage(stage="Interview", count=interview),
        FunnelStage(stage="Offer", count=offer),
    ]
