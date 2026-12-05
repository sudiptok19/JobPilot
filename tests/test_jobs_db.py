import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlmodel import Session, select
from typer.testing import CliRunner

from jobpilot import cli
from jobpilot.config import Company
from jobpilot.jobs import commands
from jobpilot.jobs.collect import CompanyResult
from jobpilot.jobs.db import (
    Job,
    JobIn,
    JobStatus,
    as_utc,
    get_engine,
    list_jobs,
    posted_within,
    upsert_jobs,
)
from jobpilot.resume.jd_extract import JDRequirements


def job(n: int, **kw) -> JobIn:
    data = {
        "source": "greenhouse",
        "company": "Acme",
        "title": f"Intern {n}",
        "url": f"https://example.com/jobs/{n}",
        "jd_text": "Python",
        "posted_at": datetime(2026, 11, n, tzinfo=UTC),
    }
    return JobIn(**{**data, **kw})


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "jobs.db"
    monkeypatch.setenv("JOBPILOT_DB", str(path))
    return path


def test_upsert_twice_creates_no_duplicates(db: Path) -> None:
    engine = get_engine()
    with Session(engine) as session:
        assert upsert_jobs(session, [job(1), job(2)]) == (2, 0)
        assert upsert_jobs(session, [job(1), job(2), job(3)]) == (1, 2)
        assert len(session.exec(select(Job)).all()) == 3


def test_upsert_refreshes_posting_but_keeps_your_fields(db: Path) -> None:
    with Session(get_engine()) as session:
        upsert_jobs(session, [job(1)], now=datetime(2026, 12, 1, tzinfo=UTC))
        stored = session.exec(select(Job)).one()
        stored.status, stored.score, stored.notes = JobStatus.applied, 77.0, "referral from X"
        session.add(stored)
        session.commit()
        upsert_jobs(
            session, [job(1, title="Intern 1 (updated)")], now=datetime(2026, 12, 2, tzinfo=UTC)
        )
        stored = session.exec(select(Job)).one()
        assert stored.title == "Intern 1 (updated)"
        assert stored.fetched_at == datetime(2026, 12, 2, tzinfo=UTC)
        assert (stored.status, stored.score, stored.notes) == (
            JobStatus.applied,
            77.0,
            "referral from X",
        )


def test_list_jobs_order_and_status_filter(db: Path) -> None:
    with Session(get_engine()) as session:
        upsert_jobs(session, [job(1), job(3), job(2, posted_at=None)])
        assert [j.title for j in list_jobs(session)] == ["Intern 3", "Intern 1", "Intern 2"]
        first = list_jobs(session)[0]
        first.status = JobStatus.shortlisted
        session.add(first)
        session.commit()
        assert [j.title for j in list_jobs(session, status=JobStatus.shortlisted)] == ["Intern 3"]
        assert len(list_jobs(session, limit=2)) == 2


# --- CLI ---------------------------------------------------------------------

runner = CliRunner()


def test_cli_collect_twice_no_duplicates(db: Path, tmp_path: Path, monkeypatch) -> None:
    companies = tmp_path / "companies.yaml"
    companies.write_text(
        "companies:\n  - {name: Acme, ats: greenhouse, board: acme}\n"
        "  - {name: Typo, ats: lever, board: typo}\n"
    )

    async def fake_collect(cs, keywords, transport=None):
        assert keywords == ["intern", "internship", "trainee", "summer"]
        return [
            CompanyResult(cs[0], fetched=5, kept=[job(1), job(2)]),
            CompanyResult(cs[1], error="board 'typo' not found on lever (check the name)"),
        ]

    monkeypatch.setattr(commands, "collect_all", fake_collect)
    args = ["collect", "--companies", str(companies), "--settings", str(tmp_path / "none.yaml")]
    first = runner.invoke(cli.app, args)
    assert first.exit_code == 0, first.output
    assert "Acme: 5 open roles, 2 internships (2 new, 0 already known)" in first.output
    assert "not found on lever" in first.output
    second = runner.invoke(cli.app, args)
    assert "Done: 0 new, 2 already known." in second.output
    with Session(get_engine()) as session:
        assert len(session.exec(select(Job)).all()) == 2


def test_cli_collect_bad_company_file(db: Path, tmp_path: Path) -> None:
    bad = tmp_path / "companies.yaml"
    bad.write_text("companies:\n  - {name: X, ats: workday, board: x}\n")
    result = runner.invoke(cli.app, ["collect", "--companies", str(bad)])
    assert result.exit_code == 1 and "workday" in result.output


def test_cli_add_with_company_and_title(db: Path, tmp_path: Path) -> None:
    jd = tmp_path / "jd.txt"
    jd.write_text("Intern needed. Python.")
    args = ["add", "--url", "https://in.linkedin.com/jobs/view/1", "--jd", str(jd)]
    result = runner.invoke(cli.app, [*args, "--company", "Zeta", "--title", "SDE Intern"])
    assert result.exit_code == 0, result.output
    assert "Added: SDE Intern at Zeta" in result.output
    again = runner.invoke(cli.app, [*args, "--company", "Zeta", "--title", "SDE Intern"])
    assert "Updated: SDE Intern at Zeta" in again.output
    with Session(get_engine()) as session:
        stored = session.exec(select(Job)).one()
        assert stored.source == "manual" and stored.jd_text == "Intern needed. Python."


def test_cli_add_reads_company_and_title_from_jd(db: Path, tmp_path: Path, monkeypatch) -> None:
    jd = tmp_path / "jd.txt"
    jd.write_text("Beta Corp is hiring a Backend Intern.")
    monkeypatch.setattr(
        commands,
        "extract_requirements",
        lambda text: JDRequirements(role="Backend Intern", company="Beta Corp"),
    )
    result = runner.invoke(cli.app, ["add", "--url", "https://x.test/1", "--jd", str(jd)])
    assert result.exit_code == 0, result.output
    assert "Added: Backend Intern at Beta Corp" in result.output


def test_cli_jobs_list(db: Path) -> None:
    assert "No jobs yet" in runner.invoke(cli.app, ["jobs", "list"]).output
    with Session(get_engine()) as session:
        upsert_jobs(session, [job(1), job(2, title="A" * 80)])
    result = runner.invoke(cli.app, ["jobs", "list"])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].split() == ["ID", "Company", "Title", "Location", "Posted", "Status"]
    assert "A" * 47 + "…" in result.output  # long titles are cut
    assert "2026-11-01" in result.output and "new" in result.output
    filtered = runner.invoke(cli.app, ["jobs", "list", "--status", "applied"])
    assert "No jobs yet" in filtered.output


def test_example_company_file_is_valid() -> None:
    from jobpilot.config import load_companies, load_settings

    root = Path(__file__).parent.parent / "data"
    companies = load_companies(root / "companies.yaml")
    assert {c.ats for c in companies} == {
        "greenhouse",
        "lever",
        "ashby",
        "smartrecruiters",
        "workable",
    }
    assert isinstance(companies[0], Company)
    assert "intern" in load_settings(root / "settings.yaml").title_keywords


# --- "posted in the last 24 hours" ---------------------------------------------


def test_first_seen_is_set_once_and_survives_refresh(db: Path) -> None:
    first = datetime(2026, 12, 1, 8, tzinfo=UTC)
    later = datetime(2026, 12, 2, 8, tzinfo=UTC)
    with Session(get_engine()) as session:
        upsert_jobs(session, [job(1)], now=first)
        upsert_jobs(session, [job(1)], now=later)
        stored = session.exec(select(Job)).one()
        assert as_utc(stored.first_seen_at) == first
        assert as_utc(stored.fetched_at) == later


def test_old_database_gets_first_seen_from_last_fetch(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE job (id INTEGER PRIMARY KEY, source TEXT, company TEXT, title TEXT, "
            "location TEXT, url TEXT, jd_text TEXT, posted_at DATETIME, fetched_at DATETIME, "
            "status TEXT, score FLOAT, notes TEXT)"
        )
        conn.execute(
            "INSERT INTO job VALUES (1, 'lever', 'Acme', 'Intern', NULL, 'u', 'jd', NULL, "
            "'2026-12-01 08:00:00.000000', 'new', NULL, NULL)"
        )
    with Session(get_engine()) as session:
        stored = session.exec(select(Job)).one()
        assert as_utc(stored.first_seen_at) == datetime(2026, 12, 1, 8, tzinfo=UTC)


def test_posted_within_uses_posting_date_then_first_seen(db: Path) -> None:
    now = datetime(2026, 12, 5, 8, tzinfo=UTC)
    with Session(get_engine()) as session:
        upsert_jobs(
            session,
            [
                job(1, posted_at=now - timedelta(hours=3)),  # fresh
                job(2, posted_at=now - timedelta(days=3)),  # old, though first seen today
                job(3, posted_at=None),  # no date: first seen today counts
            ],
            now=now - timedelta(hours=1),
        )
        upsert_jobs(session, [job(4, posted_at=None)], now=now - timedelta(days=2))
        recent = session.exec(select(Job).where(posted_within(24, now=now))).all()
        assert sorted(j.title for j in recent) == ["Intern 1", "Intern 3"]
