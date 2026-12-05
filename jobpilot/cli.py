"""JobPilot command-line interface."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from jobpilot.llm import LLMError
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import extract_requirements
from jobpilot.resume.loader import DEFAULT_MASTER_PATH, MasterResumeError, load_master
from jobpilot.resume.report import DEFAULT_OUTPUT_ROOT, format_report, save
from jobpilot.resume.tailor import tailor

app = typer.Typer(help="JobPilot: find internships, tailor your resume, track applications.")
resume_app = typer.Typer(help="Work with your master resume.")
app.add_typer(resume_app, name="resume")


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
        _fail(str(exc))
    typer.secho(f"OK: {path} is valid.", fg=typer.colors.GREEN)
    typer.echo(_summary(master))


@app.command("tailor")
def tailor_command(
    jd: Annotated[Path, typer.Option("--jd", help="Job description text file.")],
    master_path: Annotated[
        Path, typer.Option("--master", help="Master resume YAML.")
    ] = DEFAULT_MASTER_PATH,
    out: Annotated[Path, typer.Option("--out", help="Output folder.")] = DEFAULT_OUTPUT_ROOT,
) -> None:
    """Tailor your master resume to a job description."""
    if not jd.is_file():
        _fail(f"Job description file not found: {jd}")
    try:
        master = load_master(master_path)
        typer.echo("Reading the job description...")
        reqs = extract_requirements(jd.read_text(encoding="utf-8"))
        typer.echo("Choosing and rephrasing bullets...")
        tailored = tailor(master, reqs)
    except (MasterResumeError, LLMError, ValueError) as exc:
        _fail(str(exc))
    path = save(tailored, out)
    typer.echo("\n" + format_report(tailored))
    for warning in tailored.warnings:
        typer.secho(f"warning: {warning}", fg=typer.colors.YELLOW)
    typer.secho(f"\nSaved {path}", fg=typer.colors.GREEN)


def _fail(message: str) -> NoReturn:
    typer.secho(message, fg=typer.colors.RED, err=True)
    raise typer.Exit(code=1)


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
