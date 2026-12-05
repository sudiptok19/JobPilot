"""Small terminal-output helpers shared by CLI modules."""

from typing import NoReturn

import typer


def fail(message: str) -> NoReturn:
    typer.secho(message, fg=typer.colors.RED, err=True)
    raise typer.Exit(code=1)


def table(rows: list[list[str]], headers: list[str], max_widths: list[int]) -> str:
    """A plain fixed-width table; cells longer than their max width are cut with '…'."""

    def cut(text: str, width: int) -> str:
        return text if len(text) <= width else text[: width - 1] + "…"

    cells = [[cut(c, w) for c, w in zip(row, max_widths, strict=True)] for row in [headers, *rows]]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]
    lines = [
        "  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in cells
    ]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)
