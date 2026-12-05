"""The whole Phase 2-3 pipeline in one call: requirements -> tailored resume -> checked PDF."""

from dataclasses import dataclass
from pathlib import Path

from jobpilot.llm import complete_json
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.render import RenderResult, render
from jobpilot.resume.report import save
from jobpilot.resume.tailor import CompleteJson, tailor


@dataclass
class PipelineResult:
    tailored_json: Path
    render: RenderResult
    warnings: list[str]


def tailor_and_render(
    master: MasterResume,
    reqs: JDRequirements,
    out_root: Path,
    llm: CompleteJson = complete_json,
) -> PipelineResult:
    """Tailor the master resume to ``reqs``, save tailored.json under ``out_root``, render it."""
    tailored = tailor(master, reqs, llm)
    path = save(tailored, out_root)
    return PipelineResult(path, render(path, master), list(tailored.warnings))
