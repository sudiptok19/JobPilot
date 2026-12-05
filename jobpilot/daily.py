"""`jobpilot daily`: collect, score, and show what was posted in the last day.

Meant to run every morning from the macOS schedule (`jobpilot schedule install`),
but works by hand too. It only reads public job boards: nothing is applied to.
"""

import subprocess
import sys
from typing import Annotated

import typer
from sqlmodel import Session

from jobpilot.jobs.commands import collect_command, print_jobs, score_command
from jobpilot.jobs.db import Job, get_engine, utcnow
from jobpilot.jobs.score import top_jobs

MAX_SHOWN = 15


def daily_command(
    hours: Annotated[float, typer.Option("--hours", help="How far back counts as new.")] = 24,
    limit: Annotated[
        int, typer.Option("--limit", help="Parse at most this many new descriptions (LLM calls).")
    ] = 30,
    notify: Annotated[
        bool, typer.Option("--notify/--no-notify", help="Show a macOS notification.")
    ] = True,
) -> None:
    """Collect and score jobs, then list eligible ones posted in the last 24 hours."""
    typer.secho(f"JobPilot daily run, {utcnow():%Y-%m-%d %H:%M} UTC", bold=True)
    collect_command()
    typer.echo()
    score_command(limit=limit)
    with Session(get_engine()) as session:
        jobs = top_jobs(session, n=MAX_SHOWN, within_hours=hours)
    typer.echo()
    if jobs:
        typer.secho(f"Eligible jobs posted in the last {hours:g} hours:", bold=True)
        print_jobs(jobs)
    else:
        typer.echo(f"No new eligible jobs in the last {hours:g} hours.")
    if notify:
        send_notification("JobPilot", summary(jobs, hours))


def summary(jobs: list[Job], hours: float) -> str:
    if not jobs:
        return f"No new eligible internships in the last {hours:g} hours."
    best = jobs[0]
    more = f" (+{len(jobs) - 1} more)" if len(jobs) > 1 else ""
    return f"{best.title} at {best.company}, score {best.score:.0f}{more}. Run: jobpilot serve"


def notification_script(title: str, message: str) -> str:
    """AppleScript for a notification, with the text safely quoted."""

    def quote(text: str) -> str:
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    return f"display notification {quote(message)} with title {quote(title)}"


def send_notification(title: str, message: str) -> None:
    """Best effort: a missing notification must never fail the daily run."""
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(
            ["osascript", "-e", notification_script(title, message)],
            check=False,
            capture_output=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        pass
