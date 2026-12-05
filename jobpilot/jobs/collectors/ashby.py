"""Ashby public job board API (no login): api.ashbyhq.com."""

from typing import Any

from jobpilot.jobs.collectors.base import parse_iso
from jobpilot.jobs.db import JobIn
from jobpilot.jobs.html_text import html_to_text

SOURCE = "ashby"


def url(board: str) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{board}"


def parse(data: dict[str, Any], company: str) -> list[JobIn]:
    jobs = []
    for job in data.get("jobs", []):
        if job.get("isListed") is False:
            continue
        location = job.get("location")
        if job.get("isRemote") and location and "remote" not in location.lower():
            location = f"{location} (Remote OK)"
        jobs.append(
            JobIn(
                source=SOURCE,
                company=company,
                title=job["title"].strip(),
                location=location,
                url=job["jobUrl"],
                jd_text=(
                    job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml") or "")
                ).strip(),
                posted_at=parse_iso(job.get("publishedAt")),
            )
        )
    return jobs
