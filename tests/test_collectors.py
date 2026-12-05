import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from jobpilot.config import Company
from jobpilot.jobs.collect import USER_AGENT, collect_all, title_filter
from jobpilot.jobs.collectors import ashby, greenhouse, lever, smartrecruiters, workable
from jobpilot.jobs.html_text import html_to_text

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name: str) -> object:
    return json.loads((FIXTURES / f"{name}.json").read_text())


# --- parsers ---------------------------------------------------------------


def test_greenhouse_parse() -> None:
    jobs = greenhouse.parse(fixture("greenhouse"), "Acme")
    assert [j.title for j in jobs] == [
        "Software Engineering Intern, Summer 2027",
        "International Sales Manager",
    ]
    intern = jobs[0]
    assert intern.source == "greenhouse" and intern.company == "Acme"
    assert intern.location == "Bengaluru, India"
    assert intern.url == "https://boards.greenhouse.io/acme/jobs/1001"
    assert intern.posted_at == datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # converted to UTC
    assert intern.jd_text == "About the role\n\nBuild APIs in Python & React.\n\n• Python\n\n• SQL"
    assert jobs[1].posted_at == datetime(2026, 10, 1, tzinfo=UTC)  # falls back to updated_at


def test_lever_parse() -> None:
    jobs = lever.parse(fixture("lever"), "Acme")
    intern = jobs[0]
    assert intern.title == "Backend Engineering Internship"
    assert intern.location == "Remote - India"
    assert intern.url == "https://jobs.lever.co/acme/aaaa-1111"
    assert intern.posted_at == datetime(2026, 11, 18, 11, 6, 40, tzinfo=UTC)
    assert "We build payments infrastructure." in intern.jd_text
    assert "What you'll need\n• Go or Python" in intern.jd_text
    assert intern.jd_text.endswith("Stipend provided.")


def test_ashby_parse_skips_unlisted_and_handles_bad_dates() -> None:
    jobs = ashby.parse(fixture("ashby"), "Acme")
    assert [j.title for j in jobs] == ["Trainee Software Developer", "Data Analyst"]
    trainee, analyst = jobs
    assert trainee.location == "Kolkata (Remote OK)"
    assert trainee.posted_at == datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    assert analyst.posted_at is None
    assert analyst.jd_text == "Role\n\nAnalyse data."  # from HTML, script dropped


def test_html_to_text_basics() -> None:
    assert html_to_text("<p>a&nbsp;b</p><p>c</p>") == "a b\n\nc"
    assert html_to_text("&lt;b&gt;x&lt;/b&gt;", escaped=True) == "x"
    assert html_to_text("<ul><li>one</li><li>two</li></ul>") == "• one\n\n• two"


# --- title filter -----------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "keep"),
    [
        ("Software Engineering Intern", True),
        ("SDE INTERNSHIP 2027", True),
        ("Graduate Trainee", True),
        ("Summer Analyst", True),
        ("Intern - Backend (6 months)", True),
        ("International Sales Manager", False),
        ("Internal Tools Engineer", False),
        ("Senior Software Engineer", False),
    ],
)
def test_title_filter(title: str, keep: bool) -> None:
    pattern = title_filter(["intern", "internship", "trainee", "summer"])
    assert bool(pattern.search(title)) is keep


# --- collect_all, no real network --------------------------------------------

COMPANIES = [
    Company(name="Acme GH", ats="greenhouse", board="acme"),
    Company(name="Acme Lever", ats="lever", board="acme"),
    Company(name="Acme Ashby", ats="ashby", board="acme"),
    Company(name="Typo Inc", ats="greenhouse", board="no-such-board"),
    Company(name="Broken Inc", ats="lever", board="broken"),
]


def fake_transport(seen: list[httpx.Request], active: list[int]) -> httpx.MockTransport:
    routes = {
        greenhouse.url("acme"): fixture("greenhouse"),
        lever.url("acme"): fixture("lever"),
        ashby.url("acme"): fixture("ashby"),
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        active[0] += 1
        active[1] = max(active[1], active[0])
        await asyncio.sleep(0.01)
        active[0] -= 1
        url = str(request.url)
        if "no-such-board" in url:
            return httpx.Response(404)
        if "broken" in url:
            return httpx.Response(500)
        return httpx.Response(200, json=routes[url])

    return httpx.MockTransport(handler)


def test_timeout_is_retried_once_then_reported() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "slow" in str(request.url) or len(calls) == 1:  # "acme" times out only once
            raise httpx.ReadTimeout("too slow", request=request)
        return httpx.Response(200, json=fixture("greenhouse"))

    companies = [
        Company(name="Flaky", ats="greenhouse", board="acme"),
        Company(name="Slow", ats="greenhouse", board="slow"),
    ]
    transport = httpx.MockTransport(handler)
    flaky, slow = asyncio.run(collect_all(companies, ["intern"], transport=transport))
    assert flaky.error is None and len(flaky.kept) == 1  # succeeded on the retry
    assert slow.error == "timed out twice (15s each); try again later"
    assert calls.count(greenhouse.url("slow")) == 2


def test_collect_all_keeps_internships_and_reports_errors() -> None:
    seen: list[httpx.Request] = []
    active = [0, 0]  # current, max concurrent
    keywords = ["intern", "internship", "trainee", "summer"]
    results = asyncio.run(collect_all(COMPANIES, keywords, transport=fake_transport(seen, active)))
    by_name = {r.company.name: r for r in results}
    assert [j.title for j in by_name["Acme GH"].kept] == [
        "Software Engineering Intern, Summer 2027"
    ]
    assert by_name["Acme GH"].fetched == 2
    assert [j.title for j in by_name["Acme Lever"].kept] == ["Backend Engineering Internship"]
    assert [j.title for j in by_name["Acme Ashby"].kept] == ["Trainee Software Developer"]
    assert "not found" in (by_name["Typo Inc"].error or "")
    assert "500" in (by_name["Broken Inc"].error or "")
    assert len(seen) == 5
    assert all(r.headers["User-Agent"] == USER_AGENT for r in seen)
    assert active[1] <= 2  # polite: never more than 2 requests at once


# --- Workable and SmartRecruiters --------------------------------------------


def test_workable_parse() -> None:
    intern, sales = workable.parse(fixture("workable"), "Acme")
    assert intern.title == "Software Engineering Intern"
    assert intern.location == "Bengaluru, Karnataka, India"
    assert intern.url == "https://apply.workable.com/j/AB12CD34"
    assert "Build Python services." in intern.jd_text and "Graduating 2028" in intern.jd_text
    assert intern.posted_at == datetime(2026, 12, 4, tzinfo=UTC)
    assert sales.location == "Remote - India"
    assert sales.posted_at == datetime(2026, 11, 1, tzinfo=UTC)


def test_smartrecruiters_to_job() -> None:
    job = smartrecruiters.to_job(fixture("smartrecruiters_detail"), "Acme")
    assert job.title == "Software Engineer Intern"
    assert job.location == "Bengaluru, KA, India"
    assert job.url.endswith("744000001-software-engineer-intern")
    assert "Write Java code." in job.jd_text and "graduating 2028" in job.jd_text
    assert job.posted_at == datetime(2026, 12, 4, 9, 30, tzinfo=UTC)


def _sr_list(start: int, total: int, names: list[str]) -> dict:
    content = [{"id": str(start + i), "name": n} for i, n in enumerate(names)]
    return {"totalFound": total, "content": content}


def test_smartrecruiters_pages_and_fetches_details_only_for_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(smartrecruiters, "PAGE_SIZE", 2)
    seen: list[str] = []
    pages = {
        0: _sr_list(1, 3, ["Sales Lead", "Software Engineer Intern"]),
        2: _sr_list(3, 3, ["Data Intern"]),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path.endswith("/postings"):
            assert request.url.params["country"] == "in"
            return httpx.Response(200, json=pages[int(request.url.params["offset"])])
        detail = dict(fixture("smartrecruiters_detail"))  # type: ignore[arg-type]
        posting_id = request.url.path.rsplit("/", 1)[1]
        detail["name"] = {"2": "Software Engineer Intern", "3": "Data Intern"}[posting_id]
        return httpx.Response(200, json=detail)

    company = Company(name="Acme", ats="smartrecruiters", board="Acme", country="in")
    (result,) = asyncio.run(collect_all([company], ["intern"], httpx.MockTransport(handler)))
    assert result.error is None
    assert result.fetched == 3
    assert [j.title for j in result.kept] == ["Software Engineer Intern", "Data Intern"]
    details = [u for u in seen if not u.split("?")[0].endswith("/postings")]
    assert len(details) == 2  # the sales role's description is never requested


def test_smartrecruiters_unknown_company_is_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"totalFound": 0, "content": []})

    company = Company(name="Typo", ats="smartrecruiters", board="Nope")
    (result,) = asyncio.run(collect_all([company], ["intern"], httpx.MockTransport(handler)))
    assert "no postings for 'Nope'" in (result.error or "")
