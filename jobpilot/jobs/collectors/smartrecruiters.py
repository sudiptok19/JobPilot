"""SmartRecruiters public postings API (no login): api.smartrecruiters.com.

The list gives titles only, so this collector pages through the list, keeps the
titles that match your keywords, and fetches full descriptions just for those.
Big boards can be limited to one country with `country:` in companies.yaml.
"""

import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from jobpilot.config import Company
from jobpilot.jobs.collectors.base import BoardError, parse_iso
from jobpilot.jobs.db import JobIn
from jobpilot.jobs.html_text import html_to_text

SOURCE = "smartrecruiters"
API = "https://api.smartrecruiters.com/v1/companies"
PAGE_SIZE = 100
MAX_PAGES = 10  # at most 1,000 postings per company
MAX_DETAILS = 40  # at most this many description requests per company

Get = Callable[[str], Awaitable[httpx.Response | None]]


def list_url(board: str, offset: int = 0, country: str | None = None) -> str:
    url = f"{API}/{board}/postings?limit={PAGE_SIZE}&offset={offset}"
    return f"{url}&country={country}" if country else url


def detail_url(board: str, posting_id: str) -> str:
    return f"{API}/{board}/postings/{posting_id}"


def _location(loc: dict[str, Any]) -> str | None:
    place = loc.get("fullLocation") or ", ".join(
        p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p
    )
    if loc.get("remote"):
        return f"Remote - {place}" if place else "Remote"
    return place or None


def to_job(detail: dict[str, Any], company: str) -> JobIn:
    sections = (detail.get("jobAd") or {}).get("sections") or {}
    parts = [(sections.get(key) or {}).get("text") or "" for key in sections]
    return JobIn(
        source=SOURCE,
        company=company,
        title=detail["name"].strip(),
        location=_location(detail.get("location") or {}),
        url=detail.get("postingUrl") or f"https://jobs.smartrecruiters.com/{detail['id']}",
        jd_text="\n\n".join(html_to_text(p) for p in parts if p.strip()),
        posted_at=parse_iso(detail.get("releasedDate")),
    )


async def _list_postings(get: Get, company: Company) -> tuple[int, list[dict[str, Any]]]:
    postings: list[dict[str, Any]] = []
    total = 0
    for page in range(MAX_PAGES):
        response = await get(list_url(company.board, page * PAGE_SIZE, company.country))
        if response is None:
            raise BoardError("timed out twice; try again later")
        response.raise_for_status()
        data = response.json()
        total = data.get("totalFound", 0)
        postings += data.get("content") or []
        if not data.get("content") or len(postings) >= total:
            break
    if total == 0:
        raise BoardError(f"no postings for '{company.board}' on smartrecruiters (check the name)")
    return total, postings


async def fetch_all(
    get: Get, company: Company, pattern: re.Pattern[str]
) -> tuple[int, list[JobIn]]:
    """(number of open roles, matching jobs with full descriptions)."""
    total, postings = await _list_postings(get, company)
    matches = [p for p in postings if pattern.search(p.get("name", ""))][:MAX_DETAILS]
    jobs = []
    for posting in matches:
        response = await get(detail_url(company.board, posting["id"]))
        if response is not None and response.status_code == 200:
            jobs.append(to_job(response.json(), company.name))
    return total, jobs
