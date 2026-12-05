"""Load and validate the master resume YAML, with errors that point at YAML lines."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from jobpilot.models import Loc, MasterResume

DEFAULT_MASTER_PATH = Path("data/master_resume.yaml")


class MasterResumeError(Exception):
    """The master resume file is missing, is not valid YAML, or fails validation."""


def load_master(path: str | Path = DEFAULT_MASTER_PATH) -> MasterResume:
    """Read ``path`` and return a validated MasterResume, or raise MasterResumeError."""
    path = Path(path)
    if not path.is_file():
        raise MasterResumeError(
            f"Master resume not found: {path}\n"
            "  Copy data/master_resume.example.yaml to data/master_resume.yaml and fill it in."
        )
    text = path.read_text(encoding="utf-8")
    data, root = _parse_yaml(text, path)
    if not isinstance(data, dict):
        raise MasterResumeError(
            f"{path}: the top level must be a mapping (basics:, projects:, ...)"
        )
    try:
        return MasterResume.model_validate(data)
    except ValidationError as exc:
        raise MasterResumeError(_format_errors(path, exc, root)) from None


def _parse_yaml(text: str, path: Path) -> tuple[Any, yaml.Node | None]:
    """Return the parsed data and the node tree (which keeps line numbers)."""
    try:
        return yaml.safe_load(text), yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark else ""
        raise MasterResumeError(f"{path}: invalid YAML{where}: {exc}") from None


def _format_errors(path: Path, exc: ValidationError, root: yaml.Node | None) -> str:
    lines = [f"Invalid master resume: {path}"]
    for err in exc.errors():
        ctx = err.get("ctx") or {}
        locs: list[Loc] = ctx.get("locs") or [tuple(err["loc"])]
        for loc in locs:
            line = _line_for(root, loc)
            prefix = f"line {line}: " if line else ""
            lines.append(f"  - {prefix}{_loc_str(loc) or '(top level)'}: {err['msg']}")
    return "\n".join(lines)


def _loc_str(loc: Loc) -> str:
    """("projects", 0, "bullets", 1) -> "projects[0].bullets[1]"."""
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def _line_for(node: yaml.Node | None, loc: Loc) -> int | None:
    """1-based line of the deepest YAML node on ``loc`` that exists.

    If a required key is missing, this returns the line of its parent, which is
    where the user needs to add it.
    """
    if node is None:
        return None
    for part in loc:
        child = _child(node, part)
        if child is None:
            break
        node = child
    return node.start_mark.line + 1


def _child(node: yaml.Node, part: str | int) -> yaml.Node | None:
    if isinstance(node, yaml.MappingNode) and isinstance(part, str):
        for key, value in node.value:
            if key.value == part:
                return value
    if isinstance(node, yaml.SequenceNode) and isinstance(part, int):
        if 0 <= part < len(node.value):
            return node.value[part]
    return None
