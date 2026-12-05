"""Parse job descriptions with the LLM, once. Results are cached in Job.parsed.

One cheap-model call per description extracts the requirements (same fields as
Phase 2's extract_requirements) plus eligibility details. A description already
parsed for another job (same text, e.g. one posting listed in several cities)
is reused instead of paying again.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from jobpilot.jobs.db import Job, JobStatus
from jobpilot.llm import LLMError, complete_json
from jobpilot.resume.jd_extract import JDRequirements

MAX_JD_CHARS = 12_000  # long boilerplate adds cost, not signal
MAX_CONSECUTIVE_FAILURES = 3  # e.g. hit the free tier's rate limit: stop, retry later


class ParsedJob(JDRequirements):
    grad_years_allowed: list[int] = Field(
        default_factory=list,
        description="Graduation years the posting accepts, e.g. [2027, 2028]. Empty if not stated.",
    )
    degree_required: str | None = Field(
        default=None, description="Degree the posting requires, as written. Null if not stated."
    )
    location_type: Literal["onsite", "remote", "hybrid", "unknown"] = "unknown"
    stipend: str | None = Field(default=None, description="Pay/stipend if stated, as written.")


SYSTEM_PROMPT = """You extract facts from internship and job descriptions.
Return only what the description states. Do not guess.
Skills: short terms (1-3 words) like "Python", "React", "REST APIs".
must_have = stated as required; nice_to_have = preferred/bonus.
grad_years_allowed: only graduation years/batches the posting explicitly accepts (expand
ranges). Internship or program dates are not graduation years.
"""

# A graduation year is believed only if a sentence (or line) of the posting mentions it
# together with words like these.
_GRAD_CONTEXT = re.compile(r"graduat|batch|class of|pass(ing)? ?out|passout|degree", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n")

CompleteJson = Callable[..., BaseModel]


@dataclass
class ParseStats:
    parsed: int = 0
    reused: int = 0
    failed: int = 0
    remaining: int = 0
    stopped_early: str | None = None


def parse_job_text(jd_text: str, llm: CompleteJson = complete_json) -> ParsedJob:
    text = jd_text.strip()[:MAX_JD_CHARS]
    result = llm(SYSTEM_PROMPT, f"Job description:\n\n{text}", ParsedJob, fast=True)
    assert isinstance(result, ParsedJob)
    result.grad_years_allowed = stated_grad_years(result.grad_years_allowed, text)
    return result


def stated_grad_years(years: list[int], jd_text: str) -> list[int]:
    """Keep only years the description ties to graduation (not internship dates).

    A wrong year here hides a job you could apply to, so the LLM's answer is checked.
    """
    sentences = [x for x in _SENTENCE_END.split(jd_text) if _GRAD_CONTEXT.search(x)]
    kept = [y for y in years if any(re.search(rf"\b{y}\b", x) for x in sentences)]
    return sorted(kept)


def get_parsed(job: Job) -> ParsedJob | None:
    return ParsedJob.model_validate_json(job.parsed) if job.parsed else None


def parse_pending(
    session: Session, llm: CompleteJson = complete_json, limit: int = 30
) -> ParseStats:
    """Parse up to ``limit`` new, unparsed jobs (newest first). Never re-parses a job.

    Jobs already ruled out by their location (see ``prefilter_by_location``) are skipped.
    """
    pending = list(
        session.exec(
            select(Job)
            .where(
                Job.status == JobStatus.new,
                col(Job.parsed).is_(None),
                col(Job.eligible).is_not(False),  # already ruled out by location: skip
            )
            .order_by(col(Job.posted_at).desc().nulls_last())
        ).all()
    )
    stats = ParseStats()
    failures = 0
    for job in pending:
        if _reuse_parse(session, job):
            stats.reused += 1
            continue
        if stats.parsed + stats.failed >= limit:
            stats.remaining += 1
            continue
        try:
            job.parsed = parse_job_text(job.jd_text, llm).model_dump_json()
        except LLMError as exc:
            stats.failed += 1
            failures += 1
            if failures >= MAX_CONSECUTIVE_FAILURES:
                stats.stopped_early = str(exc)
                stats.remaining += len(pending) - pending.index(job) - 1
                break
            continue
        failures = 0
        stats.parsed += 1
        session.add(job)
        session.commit()  # save as we go, so a later failure loses nothing
    return stats


def _reuse_parse(session: Session, job: Job) -> bool:
    twin = session.exec(
        select(Job).where(Job.jd_text == job.jd_text, col(Job.parsed).is_not(None)).limit(1)
    ).first()
    if twin is None:
        return False
    job.parsed = twin.parsed
    session.add(job)
    session.commit()
    return True
