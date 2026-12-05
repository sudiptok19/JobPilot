"""Demo mode: the whole pipeline on made-up data with a fake LLM. No API key needed.

`jobpilot demo` seeds a throwaway database with sample postings, parses and scores
them, and tailors a resume for the best one using data/master_resume.example.yaml.
`jobpilot demo --serve` then opens the dashboard on that data.

DemoLLM stands in for Gemini. It's deterministic and offline: it pulls known tech
terms out of a description, and "tailors" by picking the top-ranked bullets unchanged.
So the output is plainer than the real thing, but every step runs for real.
"""

import json
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlmodel import Session

from jobpilot.config import load_settings
from jobpilot.jobs.db import Job, JobIn, get_engine, upsert_jobs, utcnow
from jobpilot.jobs.parse import ParsedJob, get_parsed, parse_pending
from jobpilot.jobs.score import score_all, top_jobs
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.loader import load_master
from jobpilot.resume.pipeline import PipelineResult, tailor_and_render
from jobpilot.resume.tailored import LLMBullet, LLMEntry, LLMTailoring
from jobpilot.resume.terms import KNOWN_TECH, canonical
from jobpilot.resume.validator import MAX_ACHIEVEMENTS, MAX_BULLETS_PER_ENTRY, MAX_ENTRIES

REPO = Path(__file__).resolve().parents[1]
DEMO_MASTER_PATH = REPO / "data" / "master_resume.example.yaml"
DEMO_SETTINGS_PATH = REPO / "data" / "settings.yaml"
DEMO_ROOT = Path("output/demo")
DEMO_DB_PATH = DEMO_ROOT / "jobpilot.db"

_NICE_HEADING = re.compile(r"^\s*(nice to have|preferred|bonus|good to have)", re.I | re.M)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#./-]*")


class DemoLLM:
    """A fake `complete_json`: same signature, canned-but-sensible answers."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, system: str, user: str, schema: type[BaseModel], **kw: Any) -> BaseModel:
        self.calls += 1
        if schema is LLMTailoring:
            return _tailoring(json.loads(user))
        if issubclass(schema, JDRequirements):
            return _requirements(user.removeprefix("Job description:").strip(), schema)
        raise ValueError(f"DemoLLM doesn't know how to answer with {schema.__name__}")


def tech_terms(text: str) -> list[str]:
    """Known tech terms in the text, as written there, in order of appearance."""
    tokens = [t.rstrip(".,;:") for t in _TOKEN.findall(text)]
    found: dict[str, str] = {}
    for i in range(len(tokens)):
        for size in (3, 2, 1):
            phrase = " ".join(tokens[i : i + size])
            key = canonical(phrase)
            if key in KNOWN_TECH and key not in found:
                found[key] = phrase
                break
    return list(found.values())


def _requirements(jd: str, schema: type[JDRequirements]) -> JDRequirements:
    lines = [line.strip().lstrip("-• ").strip() for line in jd.splitlines() if line.strip()]
    split = _NICE_HEADING.search(jd)
    required, nice = (jd[: split.start()], jd[split.start() :]) if split else (jd, "")
    must = tech_terms(required)
    data: dict[str, Any] = {
        "role": lines[0] if lines else "Unknown role",
        "company": lines[1].split(" - ")[0] if len(lines) > 1 else "Unknown company",
        "must_have": must,
        "nice_to_have": [t for t in tech_terms(nice) if t not in must],
        "keywords": [],
        "eligibility_notes": [line for line in lines if re.search(r"graduat|degree", line, re.I)],
    }
    if schema is ParsedJob:
        data.update(_eligibility(jd))
    return schema(**data)


def _eligibility(jd: str) -> dict[str, Any]:
    grad_lines = [line for line in jd.splitlines() if re.search(r"graduat", line, re.I)]
    years = sorted({int(y) for line in grad_lines for y in re.findall(r"\b20[2-3]\d\b", line)})
    degree = re.search(r"(PhD|Ph\.D|Master'?s|B\.Tech[^,\n]*|Bachelor'?s[^,\n]*)", jd)
    lowered = jd.lower()
    kind = next((k for k in ("remote", "hybrid") if k in lowered), "onsite")
    stipend = re.search(r"stipend\s*:?\s*([^\n]+)", jd, re.I)
    return {
        "grad_years_allowed": years,
        "degree_required": degree.group(0).strip() if degree else None,
        "location_type": kind,
        "stipend": stipend.group(1).strip() if stipend else None,
    }


def _tailoring(payload: dict) -> LLMTailoring:
    """Keep the pre-ranked entries in order, bullets unchanged, within the usual limits."""
    used = dict.fromkeys(MAX_ENTRIES, 0)
    entries = []
    for entry in payload["entries"]:
        section = entry["section"]
        if used[section] >= MAX_ENTRIES[section]:
            continue
        used[section] += 1
        bullets = [LLMBullet(**b) for b in entry["bullets"][:MAX_BULLETS_PER_ENTRY]]
        entries.append(LLMEntry(entry_id=entry["entry_id"], bullets=bullets))
    wanted = {canonical(t) for t in payload["job"]["must_have"] + payload["job"]["nice_to_have"]}
    skills = sorted(payload["skills"], key=lambda s: canonical(s) not in wanted)
    return LLMTailoring(
        entries=entries,
        achievement_ids=[a["source_id"] for a in payload["achievements"][:MAX_ACHIEVEMENTS]],
        skills=skills,
    )


# --- sample postings (all made up) ------------------------------------------------------

_JOBS = [
    (
        "Brightlane Technologies",
        "Software Engineering Intern (Full-Stack)",
        "Bengaluru, India",
        1,
        """Software Engineering Intern (Full-Stack)
Brightlane Technologies - Bengaluru (Hybrid)

Build features end to end, from React front ends to Node.js and Express REST APIs.

Requirements
- Pursuing a B.Tech in Computer Science, graduating 2027 or 2028
- Experience with React, JavaScript and Node.js
- Comfortable with Git and SQL

Nice to have
- Docker, TypeScript, AWS
Stipend: INR 40,000/month""",
    ),
    (
        "Quillstack",
        "Backend Engineering Intern",
        "Remote - India",
        3,
        """Backend Engineering Intern
Quillstack - Remote (India)

Help us build the APIs behind our note-taking app.

Requirements
- Python and REST APIs
- PostgreSQL or another SQL database
- Graduating 2028

Preferred
- Docker, Redis, Kubernetes""",
    ),
    (
        "Northwind Robotics",
        "Machine Learning Research Intern",
        "Pune, India",
        2,
        """Machine Learning Research Intern
Northwind Robotics - Pune (Onsite)

Requirements
- Currently enrolled in a PhD program in Machine Learning
- PyTorch, Python, computer vision research""",
    ),
    (
        "Harbor Payments",
        "Software Engineer Intern",
        "New York, NY",
        4,
        """Software Engineer Intern
Harbor Payments - New York (Onsite)

Requirements
- Java or Go, distributed systems
- Graduating 2027""",
    ),
    (
        "Brightlane Technologies",
        "Sales Development Intern",
        "Bengaluru, India",
        10,
        """Sales Development Intern
Brightlane Technologies - Bengaluru (Onsite)

Requirements
- Excellent communication, CRM tools such as Salesforce
- Graduating 2027 or 2028""",
    ),
]


def demo_jobs() -> list[JobIn]:
    now = utcnow()
    return [
        JobIn(
            source="demo",
            company=company,
            title=title,
            location=location,
            url=f"https://example.com/demo/jobs/{i}",
            jd_text=jd,
            posted_at=now.replace(microsecond=0) - timedelta(days=days_ago),
        )
        for i, (company, title, location, days_ago, jd) in enumerate(_JOBS, start=1)
    ]


# --- the whole run ------------------------------------------------------------------------


@dataclass
class DemoResult:
    ranked: list[Job]  # every demo job, best score first (ineligible ones last)
    best: Job
    tailored: PipelineResult
    llm_calls: int


def run_demo(root: Path = DEMO_ROOT) -> DemoResult:
    """Fresh demo database under ``root``: seed, parse, score, tailor the best job."""
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / DEMO_DB_PATH.name
    db_path.unlink(missing_ok=True)
    master = load_master(DEMO_MASTER_PATH)
    settings = load_settings(DEMO_SETTINGS_PATH)
    llm = DemoLLM()
    with Session(get_engine(db_path)) as session:
        upsert_jobs(session, demo_jobs())
        parse_pending(session, llm=llm)
        score_all(session, master, settings)
        ranked = top_jobs(session, n=len(_JOBS), include_ineligible=True)
        best = ranked[0]
        assert best.id is not None and best.eligible
        reqs = get_parsed(best)
        assert reqs is not None
        tailored = tailor_and_render(master, reqs, root / "jobs" / str(best.id), llm)
        best.resume_path = tailored.render.pdf_path.relative_to(root).as_posix()
        session.add(best)
        session.commit()
        for job in ranked:
            session.refresh(job)
            session.expunge(job)
    return DemoResult(ranked=ranked, best=best, tailored=tailored, llm_calls=llm.calls)
