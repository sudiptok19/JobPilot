"""Fetch every company's public job board, politely, and keep internship roles."""

import asyncio
import re
from dataclasses import dataclass, field
from types import ModuleType

import httpx

from jobpilot.config import Company
from jobpilot.jobs.collectors import ashby, greenhouse, lever, smartrecruiters, workable
from jobpilot.jobs.collectors.base import BoardError
from jobpilot.jobs.db import JobIn

COLLECTORS: dict[str, ModuleType] = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "workable": workable,
}
USER_AGENT = "JobPilot/0.1 (personal internship tracker; reads public job board APIs)"
TIMEOUT_SECONDS = 15.0
MAX_CONCURRENT = 2


@dataclass
class CompanyResult:
    company: Company
    fetched: int = 0
    kept: list[JobIn] = field(default_factory=list)
    error: str | None = None


def title_filter(keywords: list[str]) -> re.Pattern[str]:
    """Whole-word, case-insensitive match on any keyword ("intern" won't match "International")."""
    words = "|".join(re.escape(k.strip()) for k in keywords if k.strip())
    return re.compile(rf"\b(?:{words})\b", re.IGNORECASE)


async def fetch_company(
    client: httpx.AsyncClient, company: Company, pattern: re.Pattern[str], limit: asyncio.Semaphore
) -> CompanyResult:
    collector = COLLECTORS[company.ats]
    if hasattr(collector, "fetch_all"):  # boards that need more than one request
        return await _fetch_multi(client, company, pattern, limit, collector)
    result = CompanyResult(company)
    try:
        response = await _get_with_retry(client, collector.url(company.board), limit)
        if response is None:
            result.error = f"timed out twice ({TIMEOUT_SECONDS:.0f}s each); try again later"
            return result
        if response.status_code == 404:
            result.error = f"board '{company.board}' not found on {company.ats} (check the name)"
            return result
        response.raise_for_status()
        jobs = collector.parse(response.json(), company.name)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        return result
    result.fetched = len(jobs)
    result.kept = [job for job in jobs if pattern.search(job.title)]
    return result


async def _fetch_multi(
    client: httpx.AsyncClient,
    company: Company,
    pattern: re.Pattern[str],
    limit: asyncio.Semaphore,
    collector: ModuleType,
) -> CompanyResult:
    result = CompanyResult(company)

    async def get(url: str) -> httpx.Response | None:
        return await _get_with_retry(client, url, limit)

    try:
        result.fetched, jobs = await collector.fetch_all(get, company, pattern)
    except BoardError as exc:
        result.error = str(exc)
        return result
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        return result
    result.kept = [job for job in jobs if pattern.search(job.title)]
    return result


async def _get_with_retry(
    client: httpx.AsyncClient, url: str, limit: asyncio.Semaphore
) -> httpx.Response | None:
    """GET, retrying once on a timeout (big boards are sometimes slow). None if both time out."""
    for _attempt in range(2):
        try:
            async with limit:
                return await client.get(url)
        except httpx.TimeoutException:
            continue
    return None


async def collect_all(
    companies: list[Company],
    keywords: list[str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[CompanyResult]:
    """Fetch all boards (max 2 at a time). ``transport`` lets tests avoid the network."""
    pattern = title_filter(keywords)
    limit = asyncio.Semaphore(MAX_CONCURRENT)
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_SECONDS,
        follow_redirects=True,
        transport=transport,
    ) as client:
        tasks = [fetch_company(client, c, pattern, limit) for c in companies]
        return list(await asyncio.gather(*tasks))
