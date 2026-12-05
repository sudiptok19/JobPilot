"""`jobpilot schedule`: run `jobpilot daily` every morning with macOS launchd.

`install` writes ~/Library/LaunchAgents/com.jobpilot.daily.plist and loads it for
your user only. `remove` unloads and deletes it. If the Mac is asleep at the set
time, launchd runs the job when it wakes.
"""

import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from jobpilot.console import fail

LABEL = "com.jobpilot.daily"
REPO = Path(__file__).resolve().parents[1]
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG_DIR = Path.home() / "Library" / "Logs" / "JobPilot"
LOG_PATH = LOG_DIR / "daily.log"

schedule_app = typer.Typer(help="Run `jobpilot daily` every morning (macOS).")


def parse_time(value: str) -> tuple[int, int]:
    """'08:00' or '8:30' -> (hour, minute)."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(f"'{value}' isn't a time like 08:00")
    return int(match[1]), int(match[2])


def plist_bytes(uv: Path, repo: Path, hour: int, minute: int, log: Path) -> bytes:
    """The launchd job: `uv run jobpilot daily` in the repo, once a day."""
    path = os.pathsep.join(
        [str(uv.parent), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
    )
    job = {
        "Label": LABEL,
        "ProgramArguments": [str(uv), "run", "--directory", str(repo), "jobpilot", "daily"],
        "WorkingDirectory": str(repo),
        "EnvironmentVariables": {"PATH": path},
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "RunAtLoad": False,
    }
    return plistlib.dumps(job)


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def _require_macos() -> None:
    if sys.platform != "darwin":
        fail("The schedule uses macOS launchd. On Linux, add `jobpilot daily` to crontab instead.")


@schedule_app.command("install")
def install_command(
    at: Annotated[str, typer.Option("--at", help="Time of day, 24-hour, e.g. 08:00.")] = "08:00",
) -> None:
    """Run `jobpilot daily` every day at the given time."""
    _require_macos()
    try:
        hour, minute = parse_time(at)
    except ValueError as exc:
        fail(str(exc))
    uv = shutil.which("uv")
    if uv is None:
        fail("Can't find `uv` on your PATH.")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    PLIST_PATH.write_bytes(plist_bytes(Path(uv).resolve(), REPO, hour, minute, LOG_PATH))
    _launchctl("bootout", f"{_domain()}/{LABEL}")  # replace an older schedule, if any
    result = _launchctl("bootstrap", _domain(), str(PLIST_PATH))
    if result.returncode != 0:
        fail(f"launchctl couldn't load the schedule: {result.stderr.strip()}")
    typer.secho(f"Scheduled: `jobpilot daily` every day at {hour:02d}:{minute:02d}.", fg="green")
    typer.echo(f"  Log: {LOG_PATH}\n  Run it now: launchctl kickstart {_domain()}/{LABEL}")
    typer.echo("  Remove it: uv run jobpilot schedule remove")


@schedule_app.command("remove")
def remove_command() -> None:
    """Stop the daily run and delete its launchd file."""
    _require_macos()
    _launchctl("bootout", f"{_domain()}/{LABEL}")
    if PLIST_PATH.exists():
        PLIST_PATH.unlink()
        typer.secho("Removed the daily schedule.", fg="green")
    else:
        typer.echo("No daily schedule was installed.")


@schedule_app.command("status")
def status_command() -> None:
    """Show whether the daily run is installed, when it runs, and the last log lines."""
    _require_macos()
    if not PLIST_PATH.exists():
        typer.echo("Not installed. Set it up: uv run jobpilot schedule install --at 08:00")
        return
    when = plistlib.loads(PLIST_PATH.read_bytes())["StartCalendarInterval"]
    loaded = _launchctl("print", f"{_domain()}/{LABEL}").returncode == 0
    state = "loaded" if loaded else "NOT loaded (run `schedule install` again)"
    typer.echo(f"Daily at {when['Hour']:02d}:{when['Minute']:02d}, {state}.")
    if LOG_PATH.exists():
        tail = LOG_PATH.read_text(errors="replace").splitlines()[-10:]
        typer.echo(f"Last lines of {LOG_PATH}:\n" + "\n".join(f"  {line}" for line in tail))
