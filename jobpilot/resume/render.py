"""Render a tailored resume to PDF with Typst, then check the PDF.

Checks after rendering:
- the PDF is exactly one page;
- keyword coverage: which of the job's must-have skills that you genuinely have
  (anywhere in your master resume) actually appear in the PDF text.
"""

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pypdf
import typst

from jobpilot.models import MasterResume
from jobpilot.resume.tailored import TailoredResume
from jobpilot.resume.terms import canonical, terms_in_text

DEFAULT_TEMPLATE = Path(__file__).resolve().parents[2] / "templates" / "resume.typ"


class RenderError(Exception):
    """Typst could not compile the resume."""


@dataclass
class Coverage:
    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # you have it, but it's not in the PDF
    not_in_master: list[str] = field(default_factory=list)  # a learning to-do, not a fix

    def summary(self) -> str:
        have = len(self.matched) + len(self.missing)
        line = f"Keyword coverage: {len(self.matched)}/{have} must-haves you have are in the PDF"
        if self.missing:
            line += f"; missing: {', '.join(self.missing)}"
        return line


@dataclass
class RenderResult:
    pdf_path: Path
    pages: int
    text: str
    coverage: Coverage

    @property
    def one_page(self) -> bool:
        return self.pages == 1


def pdf_filename(name: str, company: str) -> str:
    """'Sudipta Karmakar', 'Acme Labs' -> 'Sudipta_Karmakar_Resume_Acme_Labs.pdf'."""

    def clean(s: str) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_") or "Unknown"

    parts = name.split()
    first, last = (parts[0], parts[-1]) if len(parts) > 1 else (name, "")
    stem = "_".join(p for p in (clean(first), clean(last) if last else "") if p)
    return f"{stem}_Resume_{clean(company)}.pdf"


def compile_pdf(tailored: TailoredResume, template: Path = DEFAULT_TEMPLATE) -> bytes:
    try:
        return typst.compile(
            str(template), sys_inputs={"data": tailored.model_dump_json()}, pdf_tags=True
        )
    except Exception as exc:  # typst raises its own error types; report them uniformly
        raise RenderError(f"Typst failed to compile {template.name}: {exc}") from exc


def pdf_text(pdf: bytes) -> tuple[int, str]:
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    return len(reader.pages), "\n".join(page.extract_text() or "" for page in reader.pages)


def master_terms(master: MasterResume) -> set[str]:
    """Everything you can genuinely claim: bullet tags and text, skills, project stacks."""
    terms: set[str] = set()
    for _, bullet in master.iter_bullets():
        terms |= {canonical(t) for t in bullet.tags} | terms_in_text(bullet.text)
    terms |= {canonical(s) for s in master.skills.all()}
    for section in ("experience", "projects", "leadership"):
        for entry in getattr(master, section):
            terms |= {canonical(s) for s in entry.stack}
    return terms


def keyword_coverage(text: str, must_have: list[str], master: MasterResume) -> Coverage:
    in_pdf = terms_in_text(" ".join(text.split()))
    have = master_terms(master)
    coverage = Coverage()
    for term in must_have:
        key = canonical(term)
        if key in in_pdf:
            coverage.matched.append(term)
        elif key in have:
            coverage.missing.append(term)
        else:
            coverage.not_in_master.append(term)
    return coverage


def render(
    tailored_json_path: Path, master: MasterResume, template: Path = DEFAULT_TEMPLATE
) -> RenderResult:
    """Render tailored.json to a PDF next to it and run the checks."""
    tailored = TailoredResume.model_validate_json(tailored_json_path.read_text(encoding="utf-8"))
    pdf = compile_pdf(tailored, template)
    pdf_path = tailored_json_path.parent / pdf_filename(tailored.basics.name, tailored.jd.company)
    pdf_path.write_bytes(pdf)
    pages, text = pdf_text(pdf)
    coverage = keyword_coverage(text, tailored.jd.must_have, master)
    return RenderResult(pdf_path=pdf_path, pages=pages, text=text, coverage=coverage)
