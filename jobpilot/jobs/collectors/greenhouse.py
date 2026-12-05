"""Greenhouse public job board API (no login): boards-api.greenhouse.io."""

from typing import Any

from jobpilot.jobs.collectors.base import parse_iso
from jobpilot.jobs.db import JobIn
from jobpilot.jobs.html_text import html_to_text

SOURCE = "greenhouse"


def url(board: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"


def parse(data: dict[str, Any], company: str) -> list[JobIn]:
    jobs = []
    for job in data.get("jobs", []):
        jobs.append(
            JobIn(
                source=SOURCE,
                company=company,
                title=job["title"].strip(),
                location=(job.get("location") or {}).get("name"),
                url=job["absolute_url"],
                jd_text=html_to_text(job.get("content") or "", escaped=True),
                posted_at=parse_iso(job.get("first_published") or job.get("updated_at")),
            )
        )
    return jobs
