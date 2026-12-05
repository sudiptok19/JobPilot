"""Pre-rank master resume bullets against a job's requirements. Pure Python, no LLM.

Score = 3 per must-have match + 1.5 per nice-to-have match + 1 per keyword match,
plus a small bonus for the bullet's own priority. A bullet matches a term if the term
is one of its tags or appears in its text (after normalization, see terms.py).
"""

from dataclasses import dataclass, field

from jobpilot.models import Bullet, Entry, MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.terms import canonical, terms_in_text

WEIGHTS = {"must_have": 3.0, "nice_to_have": 1.5, "keywords": 1.0}
PRIORITY_BONUS = {1: 0.5, 2: 0.25, 3: 0.0}


@dataclass(frozen=True)
class RankedBullet:
    bullet: Bullet
    section: str  # "experience" | "projects" | "leadership" | "achievements"
    entry: Entry | None  # None for achievements
    score: float
    matched: tuple[str, ...] = field(default_factory=tuple)


def bullet_terms(bullet: Bullet) -> set[str]:
    return {canonical(tag) for tag in bullet.tags} | terms_in_text(bullet.text)


def score_bullet(bullet: Bullet, reqs: JDRequirements) -> tuple[float, list[str]]:
    have = bullet_terms(bullet)
    score = PRIORITY_BONUS[bullet.priority]
    matched: list[str] = []
    seen: set[str] = set()
    for group, weight in WEIGHTS.items():
        for term in getattr(reqs, group):
            key = canonical(term)
            if key in have and key not in seen:
                seen.add(key)
                matched.append(term)
                score += weight
    return score, matched


def rank_bullets(master: MasterResume, reqs: JDRequirements) -> list[RankedBullet]:
    """All bullets, best first. Ties keep the master file's order."""
    ranked: list[RankedBullet] = []
    for loc, bullet in master.iter_bullets():
        section = str(loc[0])
        entry = getattr(master, section)[loc[1]] if section != "achievements" else None
        score, matched = score_bullet(bullet, reqs)
        ranked.append(RankedBullet(bullet, section, entry, score, tuple(matched)))
    return sorted(ranked, key=lambda r: -r.score)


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
