from pathlib import Path

import pytest
from typer.testing import CliRunner

from jobpilot import cli
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.render import (
    RenderError,
    compile_pdf,
    keyword_coverage,
    pdf_filename,
    pdf_text,
    render,
)
from jobpilot.resume.report import save
from jobpilot.resume.tailor import tailor
from jobpilot.resume.tailored import (
    LLMBullet,
    LLMEntry,
    LLMTailoring,
    TailoredBullet,
    TailoredEntry,
    TailoredResume,
)
from tests.conftest import EXAMPLE


@pytest.fixture
def tailored(master: MasterResume, reqs: JDRequirements, fake_llm) -> TailoredResume:
    reply = LLMTailoring(
        entries=[
            LLMEntry(entry_id="campus-it", bullets=[LLMBullet(source_id="campus-it-1", text="x")]),
            LLMEntry(
                entry_id="taskflow",
                bullets=[
                    LLMBullet(source_id="taskflow-1", text="Built a React task manager"),
                    LLMBullet(source_id="taskflow-3", text="Wrote 40 Jest tests"),
                ],
            ),
            LLMEntry(
                entry_id="coding-club", bullets=[LLMBullet(source_id="coding-club-1", text="y")]
            ),
        ],
        achievement_ids=["ach-leetcode"],
        skills=["React"],
    )
    return tailor(master, reqs, llm=fake_llm({LLMTailoring: reply}))


@pytest.fixture
def tailored_json(tailored: TailoredResume, tmp_path: Path) -> Path:
    return save(tailored, tmp_path)


def test_renders_exactly_one_page(tailored_json: Path, master: MasterResume) -> None:
    result = render(tailored_json, master)
    assert result.pages == 1 and result.one_page
    assert result.pdf_path.name == "Alex_Example_Resume_Acme_Labs.pdf"
    assert result.pdf_path.parent == tailored_json.parent
    assert result.pdf_path.read_bytes().startswith(b"%PDF")


def test_text_is_selectable_and_in_reading_order(tailored: TailoredResume) -> None:
    _, text = pdf_text(compile_pdf(tailored))
    flat = " ".join(text.split())
    order = [
        "Alex Example",
        "alex@example.com",
        "EDUCATION",
        "EXPERIENCE",
        "Student Developer",
        "PROJECTS",
        "TaskFlow",
        "Built a React task manager",
        "TECHNICAL SKILLS",
        "ACHIEVEMENTS",
        "LEADERSHIP & VOLUNTEERING",
        "CERTIFICATIONS",
    ]
    positions = [flat.find(s) for s in order]
    assert -1 not in positions, dict(zip(order, positions, strict=True))
    assert positions == sorted(positions)
    assert "Jan 2025 – Mar 2025" in flat  # dates formatted
    assert "Aug 2025 – Present" in flat


def test_overflow_is_detected(tailored: TailoredResume) -> None:
    long = "Wrote a very long bullet about building and testing things " * 3
    bullets = [TailoredBullet(source_id=f"b{i}", text=long, original=long) for i in range(60)]
    big = tailored.model_copy(
        update={"projects": [TailoredEntry(id="p", title="Huge", bullets=bullets)]}
    )
    pages, _ = pdf_text(compile_pdf(big))
    assert pages > 1


def test_broken_template_raises_render_error(tailored: TailoredResume, tmp_path: Path) -> None:
    bad = tmp_path / "bad.typ"
    bad.write_text("#let x = (")
    with pytest.raises(RenderError, match="bad.typ"):
        compile_pdf(tailored, bad)


@pytest.mark.parametrize(
    ("name", "company", "expected"),
    [
        ("Sudipta Karmakar", "Acme Labs", "Sudipta_Karmakar_Resume_Acme_Labs.pdf"),
        ("Ana Maria Lopez", "X.ai (India)", "Ana_Lopez_Resume_X_ai_India.pdf"),
        ("Cher", "Bright/Lane", "Cher_Resume_Bright_Lane.pdf"),
    ],
)
def test_pdf_filename(name: str, company: str, expected: str) -> None:
    assert pdf_filename(name, company) == expected


def test_keyword_coverage(master: MasterResume) -> None:
    text = "Built a React app with a\nNode.js backend"  # line break mid-phrase is fine
    coverage = keyword_coverage(text, ["React", "NodeJS", "Docker", "Kubernetes"], master)
    assert coverage.matched == ["React", "NodeJS"]
    assert coverage.missing == ["Docker"]  # in the master resume, not on this page
    assert coverage.not_in_master == ["Kubernetes"]
    assert coverage.summary() == (
        "Keyword coverage: 2/3 must-haves you have are in the PDF; missing: Docker"
    )


def test_cli_render(tailored_json: Path) -> None:
    result = CliRunner().invoke(cli.app, ["render", str(tailored_json), "--master", str(EXAMPLE)])
    assert result.exit_code == 0, result.output
    assert "(1 page)" in result.output
    assert "Keyword coverage:" in result.output
    assert (tailored_json.parent / "Alex_Example_Resume_Acme_Labs.pdf").is_file()


def test_cli_render_missing_file(tmp_path: Path) -> None:
    result = CliRunner().invoke(cli.app, ["render", str(tmp_path / "nope.json")])
    assert result.exit_code == 1 and "not found" in result.output
