"""Save a tailored resume and describe what changed."""

import re
from pathlib import Path

from jobpilot.resume.tailored import TailoredBullet, TailoredResume

DEFAULT_OUTPUT_ROOT = Path("output")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "unknown"


def output_dir(tailored: TailoredResume, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    return root / f"{slugify(tailored.jd.company)}-{slugify(tailored.jd.role)}"


def save(tailored: TailoredResume, root: Path = DEFAULT_OUTPUT_ROOT) -> Path:
    folder = output_dir(tailored, root)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "tailored.json"
    path.write_text(tailored.model_dump_json(indent=2), encoding="utf-8")
    return path


def format_report(tailored: TailoredResume) -> str:
    jd = tailored.jd
    lines = [
        f"Job: {jd.role} at {jd.company}",
        f"  must-have:    {', '.join(jd.must_have) or '-'}",
        f"  nice-to-have: {', '.join(jd.nice_to_have) or '-'}",
    ]
    if jd.eligibility_notes:
        lines.append(f"  eligibility:  {'; '.join(jd.eligibility_notes)}")
    for section in ("experience", "projects", "leadership"):
        entries = getattr(tailored, section)
        if not entries:
            continue
        lines.append(f"\n{section.upper()}")
        for entry in entries:
            heading = f"{entry.title}, {entry.org}" if entry.org else entry.title
            lines.append(f"  {heading}")
            lines.extend(_bullet_lines(b) for b in entry.bullets)
    if tailored.achievements:
        lines.append("\nACHIEVEMENTS")
        lines.extend(f"  = {a.text}" for a in tailored.achievements)
    top_skills = [*tailored.skills.languages[:4], *tailored.skills.frameworks[:4]]
    lines.append(f"\nSKILLS (first in each group): {', '.join(top_skills)}")
    return "\n".join(lines)


def _bullet_lines(bullet: TailoredBullet) -> str:
    if not bullet.rephrased:
        return f"    = [{bullet.source_id}] {bullet.text}"
    return f"    ~ [{bullet.source_id}]\n        was: {bullet.original}\n        now: {bullet.text}"
