"""Phase 5: parsing (cached), eligibility, scoring, and the score / jobs top commands."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, select
from typer.testing import CliRunner

from jobpilot import cli
from jobpilot.config import Profile, Settings
from jobpilot.jobs import commands
from jobpilot.jobs.db import Job, JobIn, JobStatus, get_engine, upsert_jobs
from jobpilot.jobs.parse import ParsedJob, get_parsed, parse_job_text, parse_pending
from jobpilot.jobs.score import (
    freshness,
    ineligibility,
    prefilter_by_location,
    role_type,
    score_all,
    score_job,
    skill_fraction,
    top_jobs,
)
from jobpilot.llm import LLMError
from jobpilot.models import MasterResume
from jobpilot.resume.rank import master_terms
from tests.conftest import EXAMPLE, FakeLLM

NOW = datetime(2026, 12, 1, tzinfo=UTC)
SETTINGS_FILE = Path(__file__).parent.parent / "data" / "settings.yaml"


def parsed(**kw) -> ParsedJob:
    data = {
        "role": "Software Engineering Intern",
        "company": "Acme",
        "must_have": ["React", "Node.js", "Kubernetes", "Go"],
        "nice_to_have": ["Express"],
        "keywords": [],
        "eligibility_notes": [],
    }
    return ParsedJob(**{**data, **kw})


def make_job(
    title: str = "Software Engineer Intern",
    location: str | None = "Bengaluru, India",
    posted_days_ago: int | None = 5,
    jd_text: str = "Open to 2026, 2027 and 2028 graduates.",
) -> Job:
    posted = NOW - timedelta(days=posted_days_ago) if posted_days_ago is not None else None
    return Job(
        source="greenhouse",
        company="Acme",
        title=title,
        location=location,
        url="https://example.com/1",
        jd_text=jd_text,
        posted_at=posted,
        fetched_at=NOW,
    )


# --- eligibility ------------------------------------------------------------------


def test_grad_year_mismatch_is_ineligible() -> None:
    reason = ineligibility(make_job(), parsed(grad_years_allowed=[2026, 2027]), Profile())
    assert reason == "graduation 2026, 2027 only (you: 2028)"
    assert ineligibility(make_job(), parsed(grad_years_allowed=[2027, 2028]), Profile()) is None
    # Internship dates aren't graduation years, even if the parse says so.
    dates_only = make_job(jd_text="A 6-month internship, Jan - June 2027.")
    assert ineligibility(dates_only, parsed(grad_years_allowed=[2027]), Profile()) is None


@pytest.mark.parametrize(
    ("title", "degree", "bad"),
    [
        ("PhD Research Intern", None, True),
        ("Software Intern", "Master's in Computer Science", True),
        ("Software Intern", "Bachelor's or Master's in CS", False),
        ("Software Intern", "B.Tech / BS in CS", False),
        ("Software Intern", None, False),
    ],
)
def test_degree_gate(title: str, degree: str | None, bad: bool) -> None:
    reason = ineligibility(make_job(title=title), parsed(degree_required=degree), Profile())
    assert (reason is not None) == bad


@pytest.mark.parametrize(
    ("location", "location_type", "bad"),
    [
        ("Bengaluru, India", "onsite", False),
        ("New York, NY", "onsite", True),
        ("Remote", "remote", False),
        ("Remote - APAC", "remote", False),
        ("Remote - US", "remote", True),
        ("San Francisco", "remote", True),  # remote, but tied to a region you're not in
        (None, "unknown", False),  # location unknown: don't rule it out
    ],
)
def test_location_gate(location: str | None, location_type: str, bad: bool) -> None:
    p = parsed(location_type=location_type)
    assert (ineligibility(make_job(location=location), p, Profile()) is not None) == bad


def test_remote_not_ok_rules_out_remote_jobs() -> None:
    profile = Profile(remote_ok=False)
    assert ineligibility(make_job(location="Remote"), parsed(location_type="remote"), profile)


# --- score parts --------------------------------------------------------------------


def test_skill_fraction_uses_synonyms(master: MasterResume) -> None:
    have = master_terms(master)
    frac, missing = skill_fraction(["ReactJS", "node", "Kubernetes"], have)
    assert frac == pytest.approx(2 / 3)
    assert missing == ["Kubernetes"]
    assert skill_fraction([], have) == (None, [])


def test_role_type() -> None:
    rt = Settings().role_types
    assert role_type("Backend Engineer Intern", rt)[0] == 1.0
    assert role_type("Sales Intern", rt)[0] == 0.0
    assert role_type("Summer Intern", rt)[0] == 0.5
    assert role_type("Talent  Acquisition Internship", rt)[0] == 0.0
    assert role_type("International Relations Intern", rt)[0] == 0.5  # "intern" ≠ whole word


def test_freshness_decays_to_zero() -> None:
    assert freshness(NOW, NOW, 60)[0] == 1.0
    assert freshness(NOW - timedelta(days=30), NOW, 60) == (0.5, "30d old")
    assert freshness(NOW - timedelta(days=90), NOW, 60)[0] == 0.0
    assert freshness(None, NOW, 60) == (0.5, "date unknown")


def test_score_job_combines_weights(master: MasterResume) -> None:
    # must 2/4 -> 25, nice 1/1 -> 15, tech role -> 20, 6d old of 60 -> 13.5
    result = score_job(make_job(posted_days_ago=6), parsed(), master_terms(master), Settings(), NOW)
    assert result.eligible
    assert result.score == 73.5
    assert result.why == "skills 2/4 (missing Kubernetes, Go); tech role; 6d old"


def test_score_job_ineligible_scores_zero(master: MasterResume) -> None:
    job = make_job(location="London, UK")
    result = score_job(job, parsed(), master_terms(master), Settings(), NOW)
    assert (result.score, result.eligible) == (0.0, False)
    assert result.why.startswith("ineligible: location")


def test_score_job_no_skills_listed_is_neutral(master: MasterResume) -> None:
    p = parsed(must_have=[], nice_to_have=[])
    result = score_job(make_job(posted_days_ago=0), p, master_terms(master), Settings(), NOW)
    assert result.score == 25 + 7.5 + 20 + 15
    assert result.why.startswith("no must-haves listed")


# --- parsing + database ---------------------------------------------------------------


def jin(n: int, jd: str = "", **kw) -> JobIn:
    data = {
        "source": "greenhouse",
        "company": "Acme",
        "title": f"Software Intern {n}",
        "location": "Bengaluru, India",
        "url": f"https://example.com/jobs/{n}",
        "jd_text": jd or f"Description {n}: React and Node.js",
        "posted_at": NOW - timedelta(days=n),
    }
    return JobIn(**{**data, **kw})


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "jobs.db"
    monkeypatch.setenv("JOBPILOT_DB", str(path))
    return path


def test_parse_pending_caches_and_reuses(db: Path) -> None:
    llm = FakeLLM({ParsedJob: parsed()})
    with Session(get_engine()) as session:
        # jobs 2 and 3 share a description (one posting listed in two cities)
        upsert_jobs(session, [jin(1), jin(2, jd="same"), jin(3, jd="same")], now=NOW)
        stats = parse_pending(session, llm=llm)
        assert (stats.parsed, stats.reused, stats.failed) == (2, 1, 0)
        assert len(llm.calls) == 2
        assert all(call["fast"] for call in llm.calls)  # cheap model

        again = parse_pending(session, llm=llm)
        assert (again.parsed, again.reused) == (0, 0)
        assert len(llm.calls) == 2  # second run: no LLM calls at all
        jobs = session.exec(select(Job)).all()
        assert all(get_parsed(j) == parsed() for j in jobs)


@pytest.mark.parametrize(
    ("jd", "expected"),
    [
        ("Open to 2027 and 2028 graduates.", [2027, 2028]),
        ("Batch: 2028 passouts only", [2028]),
        ("B.Tech students graduating in 2028", [2028]),
        ("A 6-month internship (Jan - June 2027), onsite in Bengaluru.", []),
        ("Available from January 2027. Class of 2028 welcome.", [2028]),
    ],
)
def test_grad_years_must_be_tied_to_graduation(jd: str, expected: list[int]) -> None:
    llm = FakeLLM({ParsedJob: parsed(grad_years_allowed=[2027, 2028])})
    assert parse_job_text(jd, llm).grad_years_allowed == expected


def test_parse_pending_respects_limit_and_skips_acted_on_jobs(db: Path) -> None:
    llm = FakeLLM({ParsedJob: parsed()})
    with Session(get_engine()) as session:
        upsert_jobs(session, [jin(n) for n in range(1, 6)], now=NOW)
        skipped = session.exec(select(Job).where(Job.title == "Software Intern 1")).one()
        skipped.status = JobStatus.skipped
        session.add(skipped)
        session.commit()

        stats = parse_pending(session, llm=llm, limit=2)
        assert (stats.parsed, stats.remaining) == (2, 2)
        parsed_titles = {j.title for j in session.exec(select(Job)).all() if j.parsed}
        assert parsed_titles == {"Software Intern 2", "Software Intern 3"}  # newest first


def test_parse_pending_stops_after_repeated_failures(db: Path) -> None:
    def broken_llm(*args, **kw):
        raise LLMError("429 rate limited")

    with Session(get_engine()) as session:
        upsert_jobs(session, [jin(n) for n in range(1, 6)], now=NOW)
        stats = parse_pending(session, llm=broken_llm)
        assert stats.failed == 3
        assert stats.remaining == 2
        assert stats.stopped_early == "429 rate limited"


def test_changed_description_is_parsed_again(db: Path) -> None:
    llm = FakeLLM({ParsedJob: parsed()})
    with Session(get_engine()) as session:
        upsert_jobs(session, [jin(1)], now=NOW)
        parse_pending(session, llm=llm)
        upsert_jobs(session, [jin(1, jd="Updated: now needs Rust")], now=NOW)
        assert parse_pending(session, llm=llm).parsed == 1
        assert len(llm.calls) == 2


def test_score_all_and_top_jobs(db: Path, master: MasterResume) -> None:
    with Session(get_engine()) as session:
        upsert_jobs(
            session,
            [jin(1), jin(2, location="London, UK"), jin(3, title="Sales Intern"), jin(4)],
            now=NOW,
        )
        parse_pending(session, llm=FakeLLM({ParsedJob: parsed()}))
        applied = session.exec(select(Job).where(Job.title == "Software Intern 4")).one()
        applied.status = JobStatus.applied
        session.add(applied)
        session.commit()

        assert score_all(session, master, Settings(), now=NOW) == (4, 1)
        top = top_jobs(session)
        assert [j.title for j in top] == ["Software Intern 1", "Sales Intern"]
        assert top[0].score > top[1].score
        with_ineligible = top_jobs(session, include_ineligible=True)
        assert [j.title for j in with_ineligible][-1] == "Software Intern 2"
        assert top_jobs(session, n=1)[0].title == "Software Intern 1"


def test_prefilter_skips_llm_for_jobs_outside_your_locations(db: Path) -> None:
    llm = FakeLLM({ParsedJob: parsed()})
    with Session(get_engine()) as session:
        upsert_jobs(
            session,
            [
                jin(1),
                jin(2, location="London, UK"),
                jin(3, location="Remote - US"),
                jin(4, location=None),  # unknown: parse it and decide later
                jin(5, location="Remote"),
            ],
            now=NOW,
        )
        assert prefilter_by_location(session, Profile()) == 2
        assert parse_pending(session, llm=llm).parsed == 3
        london = session.exec(select(Job).where(Job.location == "London, UK")).one()
        assert (london.eligible, london.score, london.parsed) == (False, 0.0, None)
        assert london.score_why == "ineligible: location 'London, UK' not in your list"

        # You start looking in London too: it's rechecked and parsed next time.
        assert prefilter_by_location(session, Profile(locations=["India", "London"])) == 1
        session.refresh(london)
        assert london.eligible is None
        assert parse_pending(session, llm=llm).parsed == 1
        assert len(llm.calls) == 4


def test_migration_adds_new_columns_to_old_database(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE job (id INTEGER PRIMARY KEY, source VARCHAR NOT NULL, company VARCHAR "
        "NOT NULL, title VARCHAR NOT NULL, location VARCHAR, url VARCHAR NOT NULL UNIQUE, "
        "jd_text VARCHAR NOT NULL, posted_at DATETIME, fetched_at DATETIME NOT NULL, "
        "status VARCHAR NOT NULL, score FLOAT, notes VARCHAR)"
    )
    con.execute(
        "INSERT INTO job (source, company, title, url, jd_text, fetched_at, status) "
        "VALUES ('lever', 'Old Co', 'Intern', 'https://x/1', 'jd', '2026-11-01 00:00:00', 'new')"
    )
    con.commit()
    con.close()

    with Session(get_engine(path)) as session:
        old = session.exec(select(Job)).one()
        assert old.company == "Old Co"
        assert (old.parsed, old.eligible, old.score_why) == (None, None, None)
        old.score_why = "works"
        session.add(old)
        session.commit()
    get_engine(path)  # running the migration again is harmless


# --- CLI ------------------------------------------------------------------------------

runner = CliRunner()


def test_cli_score_then_top(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLLM({ParsedJob: parsed()})
    real = commands.parse_pending
    monkeypatch.setattr(commands, "parse_pending", lambda s, limit: real(s, llm=llm, limit=limit))
    with Session(get_engine()) as session:
        upsert_jobs(session, [jin(1), jin(2, location="London, UK")], now=NOW)

    args = ["score", "--master", str(EXAMPLE), "--settings", str(SETTINGS_FILE)]
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert "Skipping 1 jobs outside your locations (no LLM call needed)" in result.output
    assert "parsed 1, reused 0 identical, failed 0" in result.output
    assert "Scored 1 jobs (0 ineligible)" in result.output

    again = runner.invoke(cli.app, args)
    assert "parsed 0" in again.output
    assert len(llm.calls) == 1  # London was never sent to the LLM

    top = runner.invoke(cli.app, ["jobs", "top"])
    assert top.exit_code == 0, top.output
    assert "Software Intern 1" in top.output
    assert "Software Intern 2" not in top.output
    assert "skills 2/4" in top.output

    everything = runner.invoke(cli.app, ["jobs", "top", "--all", "-n", "5"])
    assert "ineligible: location" in everything.output


def test_cli_top_empty(db: Path) -> None:
    result = runner.invoke(cli.app, ["jobs", "top"])
    assert result.exit_code == 0
    assert "No scored jobs yet" in result.output


def test_cli_score_bad_master(db: Path, tmp_path: Path) -> None:
    missing = tmp_path / "nope.yaml"
    result = runner.invoke(cli.app, ["score", "--master", str(missing)])
    assert result.exit_code == 1


def test_cli_top_all_ineligible_says_so(db: Path, master: MasterResume) -> None:
    with Session(get_engine()) as session:
        upsert_jobs(session, [jin(1, location="London, UK")], now=NOW)
        parse_pending(session, llm=FakeLLM({ParsedJob: parsed()}))
        score_all(session, master, Settings(), now=NOW)
    result = runner.invoke(cli.app, ["jobs", "top"])
    assert "No eligible jobs: all 1 scored jobs" in result.output
