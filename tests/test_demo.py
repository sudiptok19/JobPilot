"""Phase 8: demo mode runs the whole pipeline offline, with no API key."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from typer.testing import CliRunner

from jobpilot.api import app as api
from jobpilot.cli import app as cli_app
from jobpilot.demo import DemoLLM, run_demo, tech_terms
from jobpilot.jobs.db import get_engine
from jobpilot.jobs.parse import parse_job_text
from jobpilot.resume.jd_extract import JDRequirements, extract_requirements

JD = """Backend Engineering Intern
Quillstack - Remote (India)

Requirements
- Python and REST APIs, PostgreSQL
- Graduating 2027 or 2028

Nice to have
- Docker, Python
"""


def test_tech_terms_keep_original_spelling() -> None:
    assert tech_terms("React, Node.js and REST APIs; also react") == [
        "React",
        "Node.js",
        "REST APIs",
    ]


def test_demo_llm_parses_a_description() -> None:
    parsed = parse_job_text(JD, DemoLLM())
    assert (parsed.role, parsed.company) == ("Backend Engineering Intern", "Quillstack")
    assert parsed.must_have == ["Python", "REST APIs", "PostgreSQL"]
    assert parsed.nice_to_have == ["Docker"]  # Python is already a must-have
    assert parsed.grad_years_allowed == [2027, 2028]
    assert parsed.location_type == "remote"
    reqs = extract_requirements(JD, DemoLLM())
    assert type(reqs) is JDRequirements


def test_demo_llm_rejects_unknown_schemas() -> None:
    class Other(BaseModel):
        x: int

    with pytest.raises(ValueError, match="doesn't know"):
        DemoLLM()("system", "user", Other)


def test_run_demo_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    result = run_demo(tmp_path)
    assert result.best.title == "Software Engineering Intern (Full-Stack)"
    ineligible = {j.title for j in result.ranked if not j.eligible}
    assert ineligible == {"Machine Learning Research Intern", "Software Engineer Intern"}
    assert result.tailored.render.one_page
    assert not result.tailored.render.coverage.missing
    assert result.tailored.warnings == []  # bullets kept unchanged: nothing to revert
    assert (tmp_path / result.best.resume_path).is_file()  # type: ignore[operator]
    run_demo(tmp_path)  # running again starts fresh instead of failing


def test_demo_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(cli_app, ["demo"])
    assert result.exit_code == 0, result.output
    assert "Best fit: Software Engineering Intern (Full-Stack)" in result.output
    assert "(1 page)" in result.output
    assert "ineligible: needs a PhD degree" in result.output


def test_api_demo_mode_uses_fake_llm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBPILOT_DEMO", "1")
    monkeypatch.chdir(tmp_path)  # demo output goes to ./output/demo
    client = TestClient(api.create_app(get_engine(tmp_path / "demo.db")))
    assert client.get("/profile").json()["first_name"] == "Alex"
    job = client.post("/jobs/manual", json={"jd_text": JD, "location": "Remote - India"}).json()
    assert job["company"] == "Quillstack" and job["eligible"]
    tailored = client.post(f"/jobs/{job['id']}/tailor").json()
    assert tailored["one_page"]
    assert client.get(tailored["pdf_url"]).status_code == 200
