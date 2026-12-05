"""Tailor the master resume to a job: rank bullets, ask the LLM to choose and rephrase,
then validate. Only bullets, entry titles and skills are sent to the LLM, never basics.
"""

import json
from collections.abc import Callable

from pydantic import BaseModel

from jobpilot.llm import complete_json
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.rank import RankedBullet, rank_bullets
from jobpilot.resume.tailored import LLMTailoring, TailoredResume
from jobpilot.resume.validator import (
    MAX_ACHIEVEMENTS,
    MAX_BULLETS_PER_ENTRY,
    MAX_ENTRIES,
    validate,
)

MAX_CANDIDATES = 25

SYSTEM_PROMPT = f"""You tailor a student's resume to one job description.

You receive the job's requirements and candidate bullets from the student's master resume,
each with an id. Choose the most relevant entries and bullets for this job.

Rules, all strict:
- Use only the bullets given. Return each with its exact source_id, under its own entry_id.
- You may only rephrase: reorder words, shorten, or use the job's wording for something
  the bullet already says. Never add facts, tools, technologies, numbers, metrics, scope
  or skills that the bullet does not state. If unsure, return the bullet unchanged.
- Plain, specific language. No buzzwords such as "spearheaded", "leveraged", "synergy".
- At most {MAX_ENTRIES["projects"]} projects, {MAX_ENTRIES["experience"]} experience entries,
  {MAX_ENTRIES["leadership"]} leadership entries, {MAX_BULLETS_PER_ENTRY} bullets per entry,
  {MAX_ACHIEVEMENTS} achievements.
- skills: reorder the student's skill list, most relevant first. Only use skills from it.
"""

CompleteJson = Callable[..., BaseModel]


def build_prompt(master: MasterResume, reqs: JDRequirements, ranked: list[RankedBullet]) -> str:
    candidates = ranked[:MAX_CANDIDATES]
    entries: dict[str, dict] = {}
    achievements = []
    for r in candidates:
        line = {"source_id": r.bullet.id, "text": r.bullet.text}
        if r.entry is None:
            achievements.append(line)
            continue
        entry = entries.setdefault(
            r.entry.id,
            {"entry_id": r.entry.id, "section": r.section, "title": r.entry.title, "bullets": []},
        )
        entry["bullets"].append(line)
    payload = {
        "job": reqs.model_dump(),
        "entries": list(entries.values()),
        "achievements": achievements,
        "skills": master.skills.all(),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def tailor(
    master: MasterResume, reqs: JDRequirements, llm: CompleteJson = complete_json
) -> TailoredResume:
    ranked = rank_bullets(master, reqs)
    llm_out = llm(SYSTEM_PROMPT, build_prompt(master, reqs, ranked), LLMTailoring)
    assert isinstance(llm_out, LLMTailoring)
    checked = validate(llm_out, master, reqs)
    return TailoredResume(
        jd=reqs,
        basics=master.basics,
        education=master.education,
        experience=checked.entries["experience"],
        projects=checked.entries["projects"],
        leadership=checked.entries["leadership"],
        achievements=checked.achievements,
        certifications=master.certifications,
        skills=checked.skills,
        warnings=checked.warnings,
    )
