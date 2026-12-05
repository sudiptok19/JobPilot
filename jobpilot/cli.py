"""JobPilot command-line interface."""

import typer

app = typer.Typer(help="JobPilot: find internships, tailor your resume, track applications.")


@app.callback()
def main() -> None:
    """JobPilot CLI."""


@app.command()
def hello(name: str = typer.Option("there", help="Who to greet.")) -> None:
    """Check that the CLI is installed and working."""
    typer.echo(f"Hello {name}, JobPilot is ready to fly.")


if __name__ == "__main__":
    app()
