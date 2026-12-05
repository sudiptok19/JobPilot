"""Score how well each parsed job fits you (0-100), with a hard eligibility gate.

Score = weights.skill_match  x (must-have skills you have / all must-haves)
      + weights.nice_to_have x (same for nice-to-haves)
      + weights.role_type    x (1 for SDE/backend/ML titles, 0 for sales/support, 0.5 otherwise)
      + weights.freshness    x (1 for today's postings, falling to 0 at freshness_days)

A job you're not eligible for (graduation year, degree, location) scores 0.
No LLM here: everything is computed from the cached parse.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from jobpilot.config import Profile, RoleTypes, Settings
from jobpilot.jobs.db import Job, JobStatus, posted_within, utcnow
from jobpilot.jobs.parse import ParsedJob, get_parsed, stated_grad_years
from jobpilot.models import MasterResume
from jobpilot.resume.rank import master_terms
from jobpilot.resume.terms import canonical

NEUTRAL = 0.5  # used when the posting doesn't say (no skills listed, no date, ...)

_ADVANCED_DEGREE = re.compile(
    r"\b(ph\.?d|doctoral|doctorate|master'?s|masters|m\.s\.|msc|m\.tech|mtech|mba)\b", re.I
)
_BACHELOR = re.compile(
    r"\b(bachelor'?s?|b\.tech|btech|b\.e\.|b\.s\.|bs|bsc|undergraduate|undergrad)\b", re.I
)


@dataclass(frozen=True)
class ScoreResult:
    score: float
    eligible: bool
    why: str


# --- eligibility ---------------------------------------------------------------


def ineligibility(job: Job, parsed: ParsedJob, profile: Profile) -> str | None:
    """The reason you can't apply, or None if nothing rules you out."""
    years = stated_grad_years(parsed.grad_years_allowed, job.jd_text)  # also fixes old caches
    if years and profile.grad_year not in years:
        allowed = ", ".join(str(y) for y in sorted(years))
        return f"graduation {allowed} only (you: {profile.grad_year})"
    return _degree_problem(job.title, parsed.degree_required) or _location_problem(
        job.location, parsed, profile
    )


def _degree_problem(title: str, degree_required: str | None) -> str | None:
    text = f"{title} {degree_required or ''}"
    advanced = _ADVANCED_DEGREE.search(text)
    if advanced and not _BACHELOR.search(text):
        return f"needs a {advanced.group(0)} degree"
    return None


def _location_problem(location: str | None, parsed: ParsedJob, profile: Profile) -> str | None:
    loc = (location or "").lower()
    if not loc or any(place.lower() in loc for place in profile.locations):
        return None
    remote = parsed.location_type == "remote" or "remote" in loc
    if remote and profile.remote_ok:
        names_no_region = not re.sub(r"remote|ok|[\W_]+", "", loc)
        if names_no_region or any(r.lower() in loc for r in profile.remote_regions):
            return None
    return f"location '{location}' not in your list"


# --- score parts ---------------------------------------------------------------


def skill_fraction(terms: list[str], have: set[str]) -> tuple[float | None, list[str]]:
    """(share of terms you have, the ones you're missing). None if no terms were listed."""
    if not terms:
        return None, []
    missing = [t for t in terms if canonical(t) not in have]
    return (len(terms) - len(missing)) / len(terms), missing


def role_type(title: str, role_types: RoleTypes) -> tuple[float, str]:
    def matches(words: list[str]) -> bool:
        # "Talent  Acquisition" (two spaces) still matches "talent acquisition"
        patterns = (r"\s+".join(map(re.escape, w.split())) for w in words)
        return any(re.search(rf"\b{p}\b", title, re.I) for p in patterns)

    if matches(role_types.preferred):
        return 1.0, "tech role"
    if matches(role_types.avoided):
        return 0.0, "non-tech role"
    return NEUTRAL, "other role"


def freshness(posted_at: datetime | None, now: datetime, days: int) -> tuple[float, str]:
    if posted_at is None:
        return NEUTRAL, "date unknown"
    if posted_at.tzinfo is None:
        posted_at = posted_at.replace(tzinfo=UTC)
    age = max(0, (now - posted_at).days)
    return max(0.0, 1 - age / days), f"{age}d old"


def score_job(
    job: Job, parsed: ParsedJob, have: set[str], settings: Settings, now: datetime
) -> ScoreResult:
    reason = ineligibility(job, parsed, settings.profile)
    if reason:
        return ScoreResult(0.0, False, f"ineligible: {reason}")
    w = settings.weights
    must, missing = skill_fraction(parsed.must_have, have)
    nice, _ = skill_fraction(parsed.nice_to_have, have)
    role, role_label = role_type(job.title, settings.role_types)
    fresh, age_label = freshness(job.posted_at, now, settings.freshness_days)
    score = (
        w.skill_match * (NEUTRAL if must is None else must)
        + w.nice_to_have * (NEUTRAL if nice is None else nice)
        + w.role_type * role
        + w.freshness * fresh
    )
    return ScoreResult(round(score, 1), True, _why(parsed, must, missing, role_label, age_label))


def _why(parsed: ParsedJob, must: float | None, missing: list[str], role: str, age: str) -> str:
    if must is None:
        skills = "no must-haves listed"
    else:
        have = len(parsed.must_have) - len(missing)
        skills = f"skills {have}/{len(parsed.must_have)}"
        if missing:
            more = f" +{len(missing) - 3}" if len(missing) > 3 else ""
            skills += f" (missing {', '.join(missing[:3])}{more})"
    return f"{skills}; {role}; {age}"


# --- database --------------------------------------------------------------------


def prefilter_by_location(session: Session, profile: Profile) -> int:
    """Flag unparsed jobs whose listed location already rules them out, without an LLM call.

    Same location rule as ``ineligibility``. Runs before parsing so the free tier isn't
    spent on jobs you can't take; if you change your locations, flagged jobs are rechecked.
    Returns how many are flagged.
    """
    unknown = ParsedJob(role="", company="")
    flagged = 0
    query = select(Job).where(col(Job.parsed).is_(None), Job.status == JobStatus.new)
    for job in session.exec(query).all():
        reason = _location_problem(job.location, unknown, profile)
        if reason:
            job.score, job.eligible, job.score_why = 0.0, False, f"ineligible: {reason}"
            flagged += 1
        elif job.eligible is False:  # was flagged, but your locations changed
            job.score = job.eligible = job.score_why = None
        session.add(job)
    session.commit()
    return flagged


def score_all(
    session: Session, master: MasterResume, settings: Settings, now: datetime | None = None
) -> tuple[int, int]:
    """(Re)score every parsed job. Cheap, so weights changes apply everywhere.

    Returns (scored, ineligible).
    """
    now = now or utcnow()
    have = master_terms(master)
    scored = ineligible = 0
    for job in session.exec(select(Job).where(col(Job.parsed).is_not(None))).all():
        parsed = get_parsed(job)
        assert parsed is not None
        result = score_job(job, parsed, have, settings, now)
        job.score, job.eligible, job.score_why = result.score, result.eligible, result.why
        session.add(job)
        scored += 1
        ineligible += not result.eligible
    session.commit()
    return scored, ineligible


def top_jobs(
    session: Session,
    n: int = 15,
    include_ineligible: bool = False,
    within_hours: float | None = None,
) -> list[Job]:
    """Best-scoring jobs you haven't acted on yet (status new or shortlisted).

    ``within_hours`` keeps only jobs posted (or first seen) in that many recent hours.
    """
    query = select(Job).where(
        col(Job.score).is_not(None),
        col(Job.status).in_([JobStatus.new, JobStatus.shortlisted]),
    )
    if within_hours is not None:
        query = query.where(posted_within(within_hours))
    if not include_ineligible:
        query = query.where(Job.eligible == True)  # noqa: E712 (SQL comparison)
    query = query.order_by(col(Job.score).desc(), col(Job.posted_at).desc()).limit(n)
    return list(session.exec(query).all())
