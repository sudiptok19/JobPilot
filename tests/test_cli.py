from typer.testing import CliRunner

from jobpilot.cli import app

runner = CliRunner()


def test_hello_default() -> None:
    result = runner.invoke(app, ["hello"])
    assert result.exit_code == 0
    assert "JobPilot is ready" in result.output


def test_hello_with_name() -> None:
    result = runner.invoke(app, ["hello", "--name", "Sudipta"])
    assert result.exit_code == 0
    assert "Hello Sudipta" in result.output
