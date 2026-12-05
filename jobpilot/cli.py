"""JobPilot command-line interface."""

from pathlib import Path
from typing import Annotated

import typer

from jobpilot.models import MasterResume
from jobpilot.resume.loader import DEFAULT_MASTER_PATH, MasterResumeError, load_master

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
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from None
    typer.secho(f"OK: {path} is valid.", fg=typer.colors.GREEN)
    typer.echo(_summary(master))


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
