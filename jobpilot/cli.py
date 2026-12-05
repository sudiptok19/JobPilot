"""JobPilot command-line interface."""

import os
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from jobpilot.console import fail, table
from jobpilot.daily import daily_command
from jobpilot.jobs.commands import add_command, collect_command, jobs_app, score_command
from jobpilot.llm import LLMError
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import extract_requirements
from jobpilot.resume.loader import DEFAULT_MASTER_PATH, MasterResumeError, load_master
from jobpilot.resume.render import RenderError, RenderResult, render
from jobpilot.resume.report import DEFAULT_OUTPUT_ROOT, format_report, save
from jobpilot.resume.tailor import tailor
from jobpilot.schedule import schedule_app

app = typer.Typer(help="JobPilot: find internships, tailor your resume, track applications.")
resume_app = typer.Typer(help="Work with your master resume.")
app.add_typer(resume_app, name="resume")
app.add_typer(jobs_app, name="jobs")
app.command("collect")(collect_command)
app.command("add")(add_command)
app.command("score")(score_command)
app.command("daily")(daily_command)
app.add_typer(schedule_app, name="schedule")


@app.callback()
def main() -> None:
    """JobPilot CLI."""


@app.command()
def hello(name: Annotated[str, typer.Option(help="Who to greet.")] = "there") -> None:
    """Check that the CLI is installed and working."""
    typer.echo(f"Hello {name}, JobPilot is ready to fly.")


@resume_app.command("check")
def resume_check(
    path: Annotated[
        Path, typer.Option("--path", "-p", help="Master resume YAML.")
    ] = DEFAULT_MASTER_PATH,
) -> None:
    """Validate the master resume and print a summary."""
    try:
        master = load_master(path)
    except MasterResumeError as exc:
        fail(str(exc))
    typer.secho(f"OK: {path} is valid.", fg=typer.colors.GREEN)
    typer.echo(_summary(master))


@app.command("tailor")
def tailor_command(
    jd: Annotated[Path, typer.Option("--jd", help="Job description text file.")],
    master_path: Annotated[
        Path, typer.Option("--master", help="Master resume YAML.")
    ] = DEFAULT_MASTER_PATH,
    out: Annotated[Path, typer.Option("--out", help="Output folder.")] = DEFAULT_OUTPUT_ROOT,
    no_pdf: Annotated[bool, typer.Option("--no-pdf", help="Skip rendering the PDF.")] = False,
) -> None:
    """Tailor your master resume to a job description and render the PDF."""
    if not jd.is_file():
        fail(f"Job description file not found: {jd}")
    try:
        master = load_master(master_path)
        typer.echo("Reading the job description...")
        reqs = extract_requirements(jd.read_text(encoding="utf-8"))
        typer.echo("Choosing and rephrasing bullets...")
        tailored = tailor(master, reqs)
    except (MasterResumeError, LLMError, ValueError) as exc:
        fail(str(exc))
    path = save(tailored, out)
    typer.echo("\n" + format_report(tailored))
    for warning in tailored.warnings:
        typer.secho(f"warning: {warning}", fg=typer.colors.YELLOW)
    typer.secho(f"\nSaved {path}", fg=typer.colors.GREEN)
    if not no_pdf:
        _render_and_report(path, master)


@app.command("render")
def render_command(
    tailored_json: Annotated[Path, typer.Argument(help="A tailored.json from `jobpilot tailor`.")],
    master_path: Annotated[
        Path, typer.Option("--master", help="Master resume YAML.")
    ] = DEFAULT_MASTER_PATH,
) -> None:
    """Render (or re-render) a tailored.json to PDF, e.g. after editing it by hand."""
    if not tailored_json.is_file():
        fail(f"File not found: {tailored_json}")
    try:
        master = load_master(master_path)
    except MasterResumeError as exc:
        fail(str(exc))
    _render_and_report(tailored_json, master)


def _render_and_report(tailored_json: Path, master: MasterResume) -> None:
    try:
        result = render(tailored_json, master)
    except (RenderError, ValidationError) as exc:
        fail(str(exc))
    _render_report(result)


def _render_report(result: RenderResult) -> None:
    if result.one_page:
        typer.secho(f"PDF: {result.pdf_path} (1 page)", fg=typer.colors.GREEN)
    else:
        typer.secho(
            f"PDF: {result.pdf_path} has {result.pages} pages. Trim it: fewer bullets per "
            "entry or fewer entries (edit tailored.json, then `jobpilot render`).",
            fg=typer.colors.RED,
        )
    coverage = result.coverage
    color = typer.colors.GREEN if not coverage.missing else typer.colors.YELLOW
    typer.secho(coverage.summary(), fg=color)
    if coverage.missing:
        typer.echo(
            "  You have these but they're not on this page: consider a bullet that shows them."
        )
    if coverage.not_in_master:
        typer.echo(
            f"  Not in your master resume (a learning to-do, don't add it): "
            f"{', '.join(coverage.not_in_master)}"
        )


@app.command("demo")
def demo_command(
    serve: Annotated[
        bool, typer.Option("--serve", help="Then open the dashboard on the demo data.")
    ] = False,
    port: Annotated[int, typer.Option(help="Port for --serve.")] = 8000,
) -> None:
    """Try JobPilot on made-up jobs with a fake LLM: no API key, nothing personal."""
    from jobpilot.demo import DEMO_DB_PATH, DEMO_ROOT, run_demo

    typer.echo("Demo: 5 made-up postings, the example resume, and a fake offline LLM.\n")
    result = run_demo()
    rows = [
        [f"{j.score:.0f}" if j.score is not None else "-", j.company, j.title, j.score_why or ""]
        for j in result.ranked
    ]
    typer.echo(table(rows, ["Score", "Company", "Title", "Why"], max_widths=[5, 24, 40, 70]))
    typer.echo(f"\nBest fit: {result.best.title} at {result.best.company}")
    _render_report(result.tailored.render)
    typer.echo(f"\nAll demo files are in {DEMO_ROOT}/ ({result.llm_calls} fake LLM calls, $0).")
    if serve:
        os.environ["JOBPILOT_DB"] = str(DEMO_DB_PATH)
        os.environ["JOBPILOT_DEMO"] = "1"
        serve_command(port=port, reload=False)
    else:
        typer.echo("Next: `jobpilot demo --serve` to click around the dashboard on this data.")


@app.command("serve")
def serve_command(
    port: Annotated[int, typer.Option(help="Port for the API.")] = 8000,
    reload: Annotated[bool, typer.Option(help="Restart when code changes.")] = False,
) -> None:
    """Start the dashboard API on http://localhost:PORT (docs at /docs).

    For the web dashboard during development, also run `npm run dev` in web/.
    """
    import uvicorn

    typer.echo(f"JobPilot API: http://localhost:{port}  (docs: http://localhost:{port}/docs)")
    uvicorn.run(
        "jobpilot.api.app:create_app", factory=True, host="127.0.0.1", port=port, reload=reload
    )


def _summary(master: MasterResume) -> str:
    bullets = master.iter_bullets()
    top = sum(1 for _, b in bullets if b.priority == 1)
    tags = {tag for _, b in bullets for tag in b.tags}
    rows = [
        ("Name", master.basics.name),
        ("Education", len(master.education)),
        ("Experience", len(master.experience)),
        ("Projects", len(master.projects)),
        ("Leadership", len(master.leadership)),
        ("Achievements", len(master.achievements)),
        ("Certifications", len(master.certifications)),
        ("Bullets", f"{len(bullets)} ({top} priority-1)"),
        ("Distinct tags", len(tags)),
        ("Skills", len(master.skills.all())),
    ]
    return "\n".join(f"  {label:<16}{value}" for label, value in rows)


if __name__ == "__main__":
    app()
