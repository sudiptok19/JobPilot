from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from jobpilot.cli import app
from jobpilot.resume.loader import MasterResumeError, load_master

EXAMPLE = Path(__file__).parent.parent / "data" / "master_resume.example.yaml"

MINIMAL = """\
basics:
  name: Test Person
  email: test@example.com
education:
  - school: Test University
    degree: B.Tech CSE
    start: 2024-08
    end: 2028-06
projects:
  - id: alpha
    title: Alpha
    bullets:
      - id: alpha-1
        text: Built Alpha in Python
        tags: [Python, Backend]
        priority: 1
      - id: alpha-2
        text: Tested Alpha with pytest
        tags: [testing]
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "master.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def line_of(text: str, needle: str, occurrence: int = 1) -> int:
    """1-based line number of the n-th line containing ``needle``."""
    hits = [i + 1 for i, line in enumerate(text.splitlines()) if needle in line]
    return hits[occurrence - 1]


# --- valid loads ---------------------------------------------------------


def test_example_file_is_valid() -> None:
    master = load_master(EXAMPLE)
    assert len(master.projects) == 2
    assert master.projects[0].stack == ["React", "Node.js", "Express", "JWT"]
    assert len(master.bullet_by_id()) == len(master.iter_bullets())


def test_minimal_load_normalizes_fields(tmp_path: Path) -> None:
    master = load_master(write(tmp_path, MINIMAL))
    bullets = master.bullet_by_id()
    assert bullets["alpha-1"].tags == ["python", "backend"]
    assert bullets["alpha-2"].priority == 2  # default
    assert master.education[0].start == "2024-08"
    assert master.experience == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("2026", "2026"), ("2026-08", "2026-08"), ("present", "Present"), ("2026-08-15", "2026-08")],
)
def test_date_formats(tmp_path: Path, raw: str, expected: str) -> None:
    text = MINIMAL.replace("end: 2028-06", f"end: {raw}")
    assert load_master(write(tmp_path, text)).education[0].end == expected


# --- validation errors ---------------------------------------------------


def test_duplicate_bullet_id_reports_both_lines(tmp_path: Path) -> None:
    text = MINIMAL.replace("id: alpha-2", "id: alpha-1")
    with pytest.raises(MasterResumeError) as exc:
        load_master(write(tmp_path, text))
    msg = str(exc.value)
    assert "Duplicate bullet id 'alpha-1'" in msg
    assert f"line {line_of(text, 'id: alpha-1', 1)}:" in msg
    assert f"line {line_of(text, 'id: alpha-1', 2)}:" in msg


def test_leadership_bullets_are_counted_and_checked(tmp_path: Path) -> None:
    text = MINIMAL + (
        "leadership:\n"
        "  - id: club\n"
        "    title: Core Member\n"
        "    bullets:\n"
        "      - id: alpha-1\n"
        "        text: Ran sessions\n"
    )
    with pytest.raises(MasterResumeError, match="Duplicate bullet id 'alpha-1'"):
        load_master(write(tmp_path, text))


def test_certifications_and_skill_groups(tmp_path: Path) -> None:
    text = MINIMAL + (
        "certifications:\n"
        "  - name: Power BI for Beginners\n"
        "    issuer: Simplilearn\n"
        "    date: 2026-10\n"
        "skills:\n"
        "  languages: [Python]\n"
        "  databases: [MySQL]\n"
        "  coursework: [DBMS]\n"
    )
    master = load_master(write(tmp_path, text))
    assert master.certifications[0].date == "2026-10"
    assert master.skills.all() == ["Python", "MySQL", "DBMS"]


def test_duplicate_id_across_sections(tmp_path: Path) -> None:
    text = MINIMAL + "achievements:\n  - id: alpha-2\n    text: Won a prize\n"
    with pytest.raises(MasterResumeError, match="Duplicate bullet id 'alpha-2'"):
        load_master(write(tmp_path, text))


def test_missing_required_field_points_at_parent(tmp_path: Path) -> None:
    text = MINIMAL.replace("  name: Test Person\n", "")
    with pytest.raises(MasterResumeError) as exc:
        load_master(write(tmp_path, text))
    msg = str(exc.value)
    assert "basics.name: Field required" in msg
    assert f"line {line_of(text, 'email:')}:" in msg  # first line of the basics block


def test_out_of_range_priority_points_at_value(tmp_path: Path) -> None:
    text = MINIMAL.replace("priority: 1", "priority: 5")
    with pytest.raises(MasterResumeError) as exc:
        load_master(write(tmp_path, text))
    msg = str(exc.value)
    assert "projects[0].bullets[0].priority" in msg
    assert f"line {line_of(text, 'priority: 5')}:" in msg


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    text = MINIMAL.replace("    bullets:", "    bulets:")
    with pytest.raises(MasterResumeError) as exc:
        load_master(write(tmp_path, text))
    msg = str(exc.value)
    assert "bulets" in msg and "Extra inputs are not permitted" in msg
    assert "projects[0].bullets: Field required" in msg


def test_bad_date(tmp_path: Path) -> None:
    text = MINIMAL.replace("start: 2024-08", "start: Aug 2024")
    with pytest.raises(MasterResumeError, match="date must look like"):
        load_master(write(tmp_path, text))


def test_invalid_yaml_reports_line(tmp_path: Path) -> None:
    text = MINIMAL.replace("tags: [testing]", "tags: [testing")
    with pytest.raises(MasterResumeError, match=r"invalid YAML \(line \d+\)"):
        load_master(write(tmp_path, text))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(MasterResumeError, match="not found"):
        load_master(tmp_path / "nope.yaml")


def test_example_yaml_parses_as_plain_yaml() -> None:
    # Guards against YAML surprises such as unquoted values turning into dates/floats.
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    assert isinstance(data["basics"]["phone"], str)


# --- CLI -----------------------------------------------------------------

runner = CliRunner()


def test_cli_resume_check_ok() -> None:
    result = runner.invoke(app, ["resume", "check", "--path", str(EXAMPLE)])
    assert result.exit_code == 0, result.output
    assert "Projects" in result.output and "Bullets" in result.output


def test_cli_resume_check_error(tmp_path: Path) -> None:
    path = write(tmp_path, MINIMAL.replace("id: alpha-2", "id: alpha-1"))
    result = runner.invoke(app, ["resume", "check", "--path", str(path)])
    assert result.exit_code == 1
    assert "Duplicate bullet id" in result.output
