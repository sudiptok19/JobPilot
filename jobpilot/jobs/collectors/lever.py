"""Lever public postings API (no login): api.lever.co."""

from typing import Any

from jobpilot.jobs.collectors.base import parse_epoch_ms
from jobpilot.jobs.db import JobIn
from jobpilot.jobs.html_text import html_to_text

SOURCE = "lever"


def url(board: str) -> str:
    return f"https://api.lever.co/v0/postings/{board}?mode=json"


def _jd_text(job: dict[str, Any]) -> str:
    """Lever splits the description: intro, titled lists (requirements etc.), closing."""
    parts = [job.get("descriptionPlain") or ""]
    for section in job.get("lists") or []:
        parts.append(f"{section.get('text', '')}\n{html_to_text(section.get('content') or '')}")
    parts.append(job.get("additionalPlain") or "")
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def parse(data: list[dict[str, Any]], company: str) -> list[JobIn]:
    return [
        JobIn(
            source=SOURCE,
            company=company,
            title=job["text"].strip(),
            location=(job.get("categories") or {}).get("location"),
            url=job["hostedUrl"],
            jd_text=_jd_text(job),
            posted_at=parse_epoch_ms(job.get("createdAt")),
        )
        for job in data
    ]
