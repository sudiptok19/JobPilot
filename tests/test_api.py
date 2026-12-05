"""Phase 6: the dashboard API, with FastAPI's TestClient. No real LLM, real Typst."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from jobpilot.api import app as api
from jobpilot.api.stats import week_start
from jobpilot.config import Settings
from jobpilot.jobs.db import Job, JobIn, JobStatus, get_engine, upsert_jobs, utcnow
from jobpilot.jobs.parse import ParsedJob
from jobpilot.llm import LLMError
from jobpilot.models import MasterResume
from jobpilot.resume.tailored import LLMBullet, LLMEntry, LLMTailoring
from tests.conftest import FakeLLM

NOW = utcnow()
# Unchanged master bullet from data/master_resume.example.yaml.
TASKFLOW_1 = "Built a Kanban task manager with a React front end and a Node.js/Express REST API"


def parsed(**kw) -> ParsedJob:
    data = {
        "role": "Software Engineering Intern",
        "company": "Acme Labs",
        "must_have": ["React", "Node.js", "Kubernetes"],
        "nice_to_have": [],
        "keywords": [],
        "eligibility_notes": [],
        "location_type": "onsite",
    }
    return ParsedJob(**{**data, **kw})


def tailoring() -> LLMTailoring:
    return LLMTailoring(
        entries=[
            LLMEntry(
                entry_id="taskflow",
                bullets=[LLMBullet(source_id="taskflow-1", text=TASKFLOW_1)],
            )
        ],
        achievement_ids=["ach-leetcode"],
        skills=["React", "Node.js"],
    )


def jin(n: int, **kw) -> JobIn:
    data = {
        "source": "greenhouse",
        "company": "Acme",
        "title": f"Software Intern {n}",
        "location": "Bengaluru, India",
        "url": f"https://example.com/jobs/{n}",
        "jd_text": f"Description {n}: React and Node.js",
        "posted_at": NOW - timedelta(days=n),
    }
    return JobIn(**{**data, **kw})


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM({ParsedJob: parsed(), LLMTailoring: tailoring()})


@pytest.fixture
def client(tmp_path: Path, master: MasterResume, llm: FakeLLM) -> TestClient:
    engine = get_engine(tmp_path / "jobs.db")
    app = api.create_app(engine)
    app.dependency_overrides[api.get_llm] = lambda: llm
    app.dependency_overrides[api.get_master] = lambda: master
    app.dependency_overrides[api.get_settings] = lambda: Settings()
    app.dependency_overrides[api.get_output_root] = lambda: tmp_path / "output"
    with Session(engine) as session:
        upsert_jobs(session, [jin(n) for n in range(1, 6)])
        for job, score in zip(
            session.exec(select(Job).order_by(Job.id)).all(), [40, 90, 70, 10, 0], strict=True
        ):
            job.score, job.eligible = score, score > 0
            session.add(job)
        session.commit()
    return TestClient(app)


def test_list_jobs_sorted_filtered_paginated(client: TestClient) -> None:
    page = client.get("/jobs").json()
    assert page["total"] == 5
    assert [j["score"] for j in page["items"]] == [90, 70, 40, 10, 0]

    page = client.get("/jobs", params={"min_score": 50, "limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert [j["score"] for j in page["items"]] == [70]

    assert client.get("/jobs", params={"eligible": False}).json()["total"] == 1
    assert client.get("/api/jobs").json()["total"] == 5  # same routes under /api
    assert client.get("/jobs", params={"sort": "bogus"}).status_code == 422


def test_list_jobs_posted_within_hours(client: TestClient) -> None:
    page = client.get("/jobs", params={"posted_within_hours": 36}).json()
    assert [j["title"] for j in page["items"]] == ["Software Intern 1"]  # posted a day ago
    assert client.get("/jobs", params={"posted_within_hours": 0}).status_code == 422


def test_status_filter_accepts_several(client: TestClient) -> None:
    client.patch("/jobs/1", json={"status": "shortlisted"})
    client.patch("/jobs/2", json={"status": "applied"})
    page = client.get("/jobs", params=[("status", "shortlisted"), ("status", "applied")]).json()
    assert {j["id"] for j in page["items"]} == {1, 2}


def test_get_job_detail_and_404(client: TestClient) -> None:
    job = client.get("/jobs/1").json()
    assert job["jd_text"].startswith("Description 1")
    assert job["parsed"] is None
    assert job["posted_at"].endswith(("Z", "+00:00"))
    assert client.get("/jobs/999").status_code == 404


def test_moving_to_applied_sets_applied_at_once(client: TestClient) -> None:
    job = client.patch("/jobs/1", json={"status": "applied"}).json()
    assert job["status"] == "applied"
    first = job["applied_at"]
    assert first is not None

    job = client.patch("/jobs/1", json={"status": "interview"}).json()
    assert job["applied_at"] == first  # moving further keeps the original date

    job = client.patch("/jobs/2", json={"status": "rejected"}).json()
    assert job["applied_at"] is None  # rejected without applying (e.g. withdrawn)


def test_patch_notes_and_applied_at(client: TestClient) -> None:
    when = "2026-11-02T10:00:00Z"
    job = client.patch("/jobs/3", json={"notes": "Ping recruiter", "applied_at": when}).json()
    assert job["notes"] == "Ping recruiter"
    assert job["applied_at"].startswith("2026-11-02T10:00:00")
    assert job["status"] == "new"  # untouched
    job = client.patch("/jobs/3", json={"applied_at": None, "notes": ""}).json()
    assert (job["applied_at"], job["notes"]) == (None, None)
    assert client.patch("/jobs/3", json={"status": None}).status_code == 422
    assert client.patch("/jobs/3", json={"status": "hired"}).status_code == 422


def test_tailor_renders_pdf_and_serves_it(client: TestClient, llm: FakeLLM) -> None:
    result = client.post("/jobs/2/tailor")
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["one_page"] and body["pages"] == 1
    assert body["pdf_url"].startswith("/files/jobs/2/") and body["pdf_url"].endswith(".pdf")
    assert "React" in body["coverage"]["matched"]
    assert "Kubernetes" in body["coverage"]["not_in_master"]

    pdf = client.get(body["pdf_url"])
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    assert client.get("/jobs/2").json()["resume_url"] == body["pdf_url"]

    schemas = [c["schema"] for c in llm.calls]
    assert schemas == [ParsedJob, LLMTailoring]  # unparsed job: parse first
    assert all("alex@example.com" not in c["user"] for c in llm.calls)  # no basics sent


def test_tailor_reuses_cached_parse(client: TestClient, llm: FakeLLM, tmp_path: Path) -> None:
    with Session(get_engine(tmp_path / "jobs.db")) as session:
        job = session.get(Job, 1)
        assert job is not None
        job.parsed = parsed().model_dump_json()
        session.add(job)
        session.commit()
    assert client.post("/jobs/1/tailor").status_code == 200
    assert [c["schema"] for c in llm.calls] == [LLMTailoring]


def test_tailor_reports_llm_failure(client: TestClient) -> None:
    def broken(*args, **kw):
        raise LLMError("429 rate limited")

    client.app.dependency_overrides[api.get_llm] = lambda: broken  # type: ignore[attr-defined]
    result = client.post("/jobs/1/tailor")
    assert result.status_code == 502
    assert "429" in result.json()["detail"]


def test_files_cannot_escape_output_folder(client: TestClient, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("nope")
    assert client.get("/files/../secret.txt").status_code == 404
    assert client.get("/files/%2E%2E/secret.txt").status_code == 404
    assert client.get("/files/missing.pdf").status_code == 404


def test_manual_job_is_parsed_and_scored(client: TestClient, llm: FakeLLM) -> None:
    jd = "Acme Labs is hiring a Software Engineering Intern in Bengaluru. React, Node.js."
    job = client.post("/jobs/manual", json={"jd_text": jd, "location": "Bengaluru"}).json()
    assert (job["company"], job["title"], job["source"]) == (
        "Acme Labs",
        "Software Engineering Intern",
        "manual",
    )
    assert job["url"].startswith("manual:")
    assert job["parsed"]["must_have"] == ["React", "Node.js", "Kubernetes"]
    assert job["eligible"] is True and job["score"] > 0
    assert job["score_why"].startswith("skills 2/3")

    again = client.post("/jobs/manual", json={"jd_text": jd, "company": "Acme"}).json()
    assert again["id"] == job["id"]  # same pasted text: updated, not duplicated
    assert again["company"] == "Acme"
    assert client.post("/jobs/manual", json={"jd_text": "too short"}).status_code == 422


def test_followups_and_stats(client: TestClient, tmp_path: Path) -> None:
    with Session(get_engine(tmp_path / "jobs.db")) as session:
        plan = {
            1: (JobStatus.applied, 10),  # 10 days, no answer -> follow up
            2: (JobStatus.applied, 2),  # too recent
            3: (JobStatus.interview, 12),
            4: (JobStatus.rejected, 20),
        }
        for job_id, (status, days_ago) in plan.items():
            job = session.get(Job, job_id)
            assert job is not None
            job.status, job.applied_at = status, NOW - timedelta(days=days_ago)
            session.add(job)
        session.commit()

    due = client.get("/followups").json()
    assert [j["id"] for j in due] == [1]
    assert [j["id"] for j in client.get("/followups", params={"days": 1}).json()] == [1, 2]

    stats = client.get("/stats").json()
    assert stats["by_status"]["applied"] == 2
    assert stats["by_status"]["new"] == 1
    assert stats["applied_total"] == 4
    assert stats["responded"] == 2  # the interview and the rejection
    assert stats["response_rate"] == 0.5
    assert stats["followups_due"] == 1
    assert len(stats["per_week"]) == 8
    assert sum(w["count"] for w in stats["per_week"]) == 4
    assert stats["per_week"][-1]["week_start"] == week_start(NOW.date()).isoformat()
    assert [s["count"] for s in stats["funnel"]] == [4, 1, 1, 0]


def test_week_start_is_monday() -> None:
    assert week_start(datetime(2026, 12, 5, tzinfo=UTC).date()).isoformat() == "2026-11-30"


def test_openapi_docs_list_every_endpoint(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in ["/jobs", "/jobs/{job_id}", "/jobs/{job_id}/tailor", "/jobs/manual",
                 "/files/{path}", "/stats", "/followups"]:  # fmt: skip
        assert path in paths
    assert not any(p.startswith("/api") for p in paths)


def test_serve_listens_on_localhost_only(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn
    from typer.testing import CliRunner

    from jobpilot.cli import app as cli_app

    calls: list[dict] = []
    monkeypatch.setattr(uvicorn, "run", lambda target, **kw: calls.append({"target": target, **kw}))
    result = CliRunner().invoke(cli_app, ["serve", "--port", "8123"])
    assert result.exit_code == 0, result.output
    assert calls == [
        {
            "target": "jobpilot.api.app:create_app",
            "factory": True,
            "host": "127.0.0.1",
            "port": 8123,
            "reload": False,
        }
    ]


# --- Phase 7: endpoints for the browser extension ------------------------------------


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://stripe.com/jobs/search?gh_jid=8194291", "8194291"),
        ("https://job-boards.greenhouse.io/stripe/jobs/8194291", "8194291"),
        ("https://boards.greenhouse.io/embed/job_app?for=stripe&token=8194291", "8194291"),
        (
            "https://jobs.lever.co/palantir/774cf5c9-bf6a-4d77-bf60-d50ef1beb1a0/apply",
            "774cf5c9-bf6a-4d77-bf60-d50ef1beb1a0",
        ),
        (
            "https://jobs.ashbyhq.com/ramp/B39CEB08-a0a7-4f8b-a760-2fb88e209956/application",
            "b39ceb08-a0a7-4f8b-a760-2fb88e209956",
        ),
        ("https://example.com/careers", None),
    ],
)
def test_posting_key(url: str, key: str | None) -> None:
    from jobpilot.jobs.match import posting_key

    assert posting_key(url) == key


def test_match_finds_job_from_application_page(client: TestClient, tmp_path: Path) -> None:
    lever = "https://jobs.lever.co/palantir/774cf5c9-bf6a-4d77-bf60-d50ef1beb1a0"
    with Session(get_engine(tmp_path / "jobs.db")) as session:
        upsert_jobs(
            session,
            [
                jin(10, url="https://stripe.com/jobs/search?gh_jid=8194291", company="Stripe"),
                jin(11, url="https://stripe.com/jobs/search?gh_jid=81942910", company="Other"),
                jin(12, url=lever, company="Palantir"),
            ],
        )

    def match(url: str):
        return client.get("/jobs/match", params={"url": url})

    assert match("https://job-boards.greenhouse.io/stripe/jobs/8194291#app").json()["company"] == (
        "Stripe"
    )
    assert match(lever + "/apply").json()["company"] == "Palantir"
    assert match(lever).json()["company"] == "Palantir"
    assert match("https://job-boards.greenhouse.io/x/jobs/999").status_code == 404
    assert match("https://example.com/careers").status_code == 404


def test_profile_comes_from_master_resume(client: TestClient) -> None:
    profile = client.get("/profile").json()
    assert profile["first_name"] == "Alex"
    assert profile["last_name"] == "Example"
    assert profile["email"] == "alex@example.com"
    assert profile["linkedin"] == "https://linkedin.com/in/alex-example"
    assert profile["github"] == "https://github.com/alex-example"
    assert profile["school"] == "Example Institute of Technology"
    assert profile["graduation_year"] == 2028
