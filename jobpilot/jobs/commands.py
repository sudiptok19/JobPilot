"""CLI commands for jobs: collect, add, jobs list."""

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from sqlmodel import Session

from jobpilot.config import (
    DEFAULT_COMPANIES_PATH,
    DEFAULT_SETTINGS_PATH,
    ConfigError,
    load_companies,
    load_settings,
)
from jobpilot.console import fail, table
from jobpilot.jobs.collect import CompanyResult, collect_all
from jobpilot.jobs.db import JobIn, JobStatus, get_engine, list_jobs, upsert_jobs
from jobpilot.llm import LLMError
from jobpilot.resume.jd_extract import extract_requirements

jobs_app = typer.Typer(help="Browse collected jobs.")


def collect_command(
    companies_path: Annotated[
        Path, typer.Option("--companies", help="Company list YAML.")
    ] = DEFAULT_COMPANIES_PATH,
    settings_path: Annotated[
        Path, typer.Option("--settings", help="Settings YAML.")
    ] = DEFAULT_SETTINGS_PATH,
) -> None:
    """Collect internship postings from every company's public job board."""
    try:
        companies = load_companies(companies_path)
        settings = load_settings(settings_path)
    except ConfigError as exc:
        fail(str(exc))
    if not companies:
        fail(f"No companies in {companies_path}. Add some first.")
    typer.echo(f"Checking {len(companies)} job boards...")
    results = asyncio.run(collect_all(companies, settings.title_keywords))
    with Session(get_engine()) as session:
        total_new = total_updated = 0
        for result in results:
            new, updated = upsert_jobs(session, result.kept) if result.kept else (0, 0)
            total_new += new
            total_updated += updated
            _print_result(result, new, updated)
    typer.secho(f"\nDone: {total_new} new, {total_updated} already known.", fg=typer.colors.GREEN)


def _print_result(result: CompanyResult, new: int, updated: int) -> None:
    name = result.company.name
    if result.error:
        typer.secho(f"  {name}: {result.error}", fg=typer.colors.YELLOW)
        return
    typer.echo(
        f"  {name}: {result.fetched} open roles, {len(result.kept)} internships "
        f"({new} new, {updated} already known)"
    )


def add_command(
    url: Annotated[str, typer.Option("--url", help="Link to the job posting.")],
    jd: Annotated[Path, typer.Option("--jd", help="Text file with the job description.")],
    company: Annotated[
        str | None, typer.Option(help="Company (read from the JD if omitted).")
    ] = None,
    title: Annotated[
        str | None, typer.Option(help="Job title (read from the JD if omitted).")
    ] = None,
    location: Annotated[str | None, typer.Option(help="Location.")] = None,
) -> None:
    """Add a job you found anywhere (LinkedIn, Internshala, Unstop...) by pasting its JD."""
    if not jd.is_file():
        fail(f"Job description file not found: {jd}")
    jd_text = jd.read_text(encoding="utf-8").strip()
    if not jd_text:
        fail(f"{jd} is empty.")
    if company is None or title is None:
        typer.echo("Reading company and title from the job description...")
        try:
            reqs = extract_requirements(jd_text)
        except LLMError as exc:
            fail(f"{exc}\nOr pass --company and --title yourself.")
        company = company or reqs.company
        title = title or reqs.role
    job = JobIn(
        source="manual", company=company, title=title, location=location, url=url, jd_text=jd_text
    )
    with Session(get_engine()) as session:
        new, _ = upsert_jobs(session, [job])
    verb = "Added" if new else "Updated"
    typer.secho(f"{verb}: {title} at {company}", fg=typer.colors.GREEN)


@jobs_app.command("list")
def list_command(
    status: Annotated[JobStatus | None, typer.Option(help="Only jobs with this status.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", help="How many to show.")] = 50,
) -> None:
    """List collected jobs, newest postings first."""
    with Session(get_engine()) as session:
        jobs = list_jobs(session, status=status, limit=limit)
    if not jobs:
        typer.echo("No jobs yet. Run `jobpilot collect` or `jobpilot add`.")
        return
    rows = [
        [
            str(j.id),
            j.company,
            j.title,
            j.location or "-",
            j.posted_at.strftime("%Y-%m-%d") if j.posted_at else "-",
            j.status.value,
        ]
        for j in jobs
    ]
    headers = ["ID", "Company", "Title", "Location", "Posted", "Status"]
    typer.echo(table(rows, headers, max_widths=[5, 18, 48, 28, 10, 11]))
