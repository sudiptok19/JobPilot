import plistlib
from datetime import timedelta
from pathlib import Path

import pytest
from sqlmodel import Session
from typer.testing import CliRunner

from jobpilot import cli, daily, schedule
from jobpilot.jobs.db import Job, get_engine, utcnow

# --- jobpilot daily --------------------------------------------------------------


def add_scored(session: Session, n: int, hours_ago: float, score: float, eligible: bool) -> None:
    now = utcnow()
    session.add(
        Job(
            source="greenhouse",
            company=f"Co{n}",
            title=f"Intern {n}",
            url=f"https://example.com/{n}",
            jd_text="jd",
            posted_at=now - timedelta(hours=hours_ago),
            fetched_at=now,
            first_seen_at=now,
            score=score,
            eligible=eligible,
        )
    )


def test_daily_runs_collect_then_score_and_lists_last_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JOBPILOT_DB", str(tmp_path / "jobs.db"))
    steps: list[str] = []
    notes: list[str] = []
    monkeypatch.setattr(daily, "collect_command", lambda: steps.append("collect"))
    monkeypatch.setattr(daily, "score_command", lambda limit: steps.append(f"score {limit}"))
    monkeypatch.setattr(daily, "send_notification", lambda title, msg: notes.append(msg))
    with Session(get_engine()) as session:
        add_scored(session, 1, hours_ago=2, score=80, eligible=True)
        add_scored(session, 2, hours_ago=5, score=60, eligible=True)
        add_scored(session, 3, hours_ago=3, score=95, eligible=False)  # ineligible
        add_scored(session, 4, hours_ago=72, score=99, eligible=True)  # too old
        session.commit()

    result = CliRunner().invoke(cli.app, ["daily", "--limit", "5"])
    assert result.exit_code == 0, result.output
    assert steps == ["collect", "score 5"]
    assert "Intern 1" in result.output and "Intern 2" in result.output
    assert "Intern 3" not in result.output and "Intern 4" not in result.output
    assert notes == ["Intern 1 at Co1, score 80 (+1 more). Run: jobpilot serve"]


def test_daily_with_nothing_new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBPILOT_DB", str(tmp_path / "jobs.db"))
    monkeypatch.setattr(daily, "collect_command", lambda: None)
    monkeypatch.setattr(daily, "score_command", lambda limit: None)
    notes: list[str] = []
    monkeypatch.setattr(daily, "send_notification", lambda title, msg: notes.append(msg))
    result = CliRunner().invoke(cli.app, ["daily", "--no-notify"])
    assert result.exit_code == 0, result.output
    assert "No new eligible jobs in the last 24 hours." in result.output
    assert notes == []


def test_notification_text_is_quoted() -> None:
    script = daily.notification_script("JobPilot", 'Say "hi" \\ bye')
    assert script == 'display notification "Say \\"hi\\" \\\\ bye" with title "JobPilot"'


# --- jobpilot schedule -------------------------------------------------------------


@pytest.mark.parametrize(("text", "expected"), [("08:00", (8, 0)), ("7:30", (7, 30))])
def test_parse_time(text: str, expected: tuple[int, int]) -> None:
    assert schedule.parse_time(text) == expected


@pytest.mark.parametrize("text", ["8", "24:00", "08:60", "eight"])
def test_parse_time_rejects_bad_input(text: str) -> None:
    with pytest.raises(ValueError):
        schedule.parse_time(text)


def test_plist_runs_daily_in_the_repo() -> None:
    uv = Path("/Users/me/.local/bin/uv")
    repo = Path("/Users/me/code/JobPilot")
    log = Path("/Users/me/Library/Logs/JobPilot/daily.log")
    job = plistlib.loads(schedule.plist_bytes(uv, repo, 8, 15, log))
    assert job["Label"] == "com.jobpilot.daily"
    assert job["ProgramArguments"] == [
        str(uv),
        "run",
        "--directory",
        str(repo),
        "jobpilot",
        "daily",
    ]
    assert job["WorkingDirectory"] == str(repo)
    assert job["StartCalendarInterval"] == {"Hour": 8, "Minute": 15}
    assert job["StandardOutPath"] == job["StandardErrorPath"] == str(log)
    assert job["EnvironmentVariables"]["PATH"].startswith("/Users/me/.local/bin:")
    assert job["RunAtLoad"] is False


def test_install_and_remove(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    class Done:
        returncode = 0
        stderr = ""

    def fake_launchctl(*args: str) -> Done:
        calls.append(args)
        return Done()

    plist = tmp_path / "LaunchAgents" / "com.jobpilot.daily.plist"
    monkeypatch.setattr(schedule, "PLIST_PATH", plist)
    monkeypatch.setattr(schedule, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(schedule, "LOG_PATH", tmp_path / "logs" / "daily.log")
    monkeypatch.setattr(schedule, "_launchctl", fake_launchctl)
    monkeypatch.setattr(schedule.sys, "platform", "darwin")
    monkeypatch.setattr(schedule.shutil, "which", lambda name: "/usr/local/bin/uv")
    runner = CliRunner()

    result = runner.invoke(cli.app, ["schedule", "install", "--at", "07:45"])
    assert result.exit_code == 0, result.output
    assert plistlib.loads(plist.read_bytes())["StartCalendarInterval"] == {"Hour": 7, "Minute": 45}
    assert calls[-1][0] == "bootstrap" and calls[-1][2] == str(plist)

    result = runner.invoke(cli.app, ["schedule", "status"])
    assert "Daily at 07:45, loaded." in result.output

    result = runner.invoke(cli.app, ["schedule", "remove"])
    assert result.exit_code == 0 and not plist.exists()
    assert calls[-1][0] == "bootout"

    bad = runner.invoke(cli.app, ["schedule", "install", "--at", "25:00"])
    assert bad.exit_code != 0 and "isn't a time" in bad.output
