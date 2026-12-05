"""Workable public jobs widget API (no login): apply.workable.com.

One request returns every published job with its description (details=true).
"""

from typing import Any

from jobpilot.jobs.collectors.base import parse_iso
from jobpilot.jobs.db import JobIn
from jobpilot.jobs.html_text import html_to_text

SOURCE = "workable"


def url(board: str) -> str:
    return f"https://apply.workable.com/api/v1/widget/accounts/{board}?details=true"


def _location(job: dict[str, Any]) -> str | None:
    place = ", ".join(p for p in (job.get("city"), job.get("state"), job.get("country")) if p)
    if job.get("telecommuting"):
        return f"Remote - {place}" if place else "Remote"
    return place or None


def _jd_text(job: dict[str, Any]) -> str:
    parts = [job.get(key) or "" for key in ("description", "requirements", "benefits")]
    return "\n\n".join(html_to_text(p) for p in parts if p.strip())


def parse(data: dict[str, Any], company: str) -> list[JobIn]:
    return [
        JobIn(
            source=SOURCE,
            company=company,
            title=job["title"].strip(),
            location=_location(job),
            url=job["url"],
            jd_text=_jd_text(job),
            posted_at=parse_iso(job.get("published_on") or job.get("created_at")),
        )
        for job in data.get("jobs", [])
    ]
