"""Check the LLM's tailoring against the master resume. Nothing invented gets through.

- Unknown ids, or bullets listed under the wrong entry, are dropped.
- A rephrased bullet that adds a number or a tech term its source bullet doesn't
  have is replaced by the original text (with a warning).
- Skills not in the master resume are dropped.
- Caps: entries per section and bullets per entry.
"""

import re
from dataclasses import dataclass, field

from jobpilot.models import ENTRY_SECTIONS, Bullet, Entry, MasterResume, Skills
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.tailored import LLMBullet, LLMTailoring, TailoredBullet, TailoredEntry
from jobpilot.resume.terms import KNOWN_TECH, canonical, terms_in_text

MAX_ENTRIES = {"experience": 3, "projects": 3, "leadership": 2}
MAX_BULLETS_PER_ENTRY = 3
MAX_ACHIEVEMENTS = 4
MAX_GROWTH_CHARS = 60  # a rephrase may not be much longer than the original

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass
class ValidatedTailoring:
    entries: dict[str, list[TailoredEntry]]
    achievements: list[TailoredBullet]
    skills: Skills
    warnings: list[str] = field(default_factory=list)


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text)}


def watched_terms(master: MasterResume, reqs: JDRequirements) -> set[str]:
    """Terms a rephrase may not introduce: known tech, the job's terms, the resume's own."""
    vocab = set(KNOWN_TECH)
    vocab |= {canonical(t) for t in [*reqs.must_have, *reqs.nice_to_have, *reqs.keywords]}
    vocab |= {canonical(t) for _, b in master.iter_bullets() for t in b.tags}
    vocab |= {canonical(s) for s in master.skills.all()}
    return vocab


def check_rephrase(source: Bullet, new_text: str, vocab: set[str]) -> tuple[str, str | None]:
    """Return (text to use, reason it was reverted or None)."""
    new_text = " ".join(new_text.split())
    if not new_text:
        return source.text, "empty rephrase"
    if len(new_text) > len(source.text) + MAX_GROWTH_CHARS:
        return source.text, "rephrase is much longer than the original"
    added_numbers = numbers_in(new_text) - numbers_in(source.text)
    if added_numbers:
        return source.text, f"added number(s) {', '.join(sorted(added_numbers))}"
    allowed = terms_in_text(source.text) | {canonical(t) for t in source.tags}
    added_terms = (terms_in_text(new_text) & vocab) - allowed
    if added_terms:
        return source.text, f"added term(s) {', '.join(sorted(added_terms))}"
    return new_text, None


def validate(
    llm_out: LLMTailoring, master: MasterResume, reqs: JDRequirements
) -> ValidatedTailoring:
    warnings: list[str] = []
    vocab = watched_terms(master, reqs)
    entries = _validate_entries(llm_out, master, vocab, warnings)
    achievements = _validate_achievements(llm_out.achievement_ids, master, warnings)
    skills = _validate_skills(llm_out.skills, master.skills, warnings)
    return ValidatedTailoring(entries, achievements, skills, warnings)


def _entry_index(master: MasterResume) -> dict[str, tuple[str, Entry]]:
    return {e.id: (s, e) for s in ENTRY_SECTIONS for e in getattr(master, s)}


def _validate_entries(
    llm_out: LLMTailoring, master: MasterResume, vocab: set[str], warnings: list[str]
) -> dict[str, list[TailoredEntry]]:
    index = _entry_index(master)
    result: dict[str, list[TailoredEntry]] = {s: [] for s in ENTRY_SECTIONS}
    used_ids: set[str] = set()
    for item in llm_out.entries:
        if item.entry_id not in index:
            warnings.append(f"dropped unknown entry id '{item.entry_id}'")
            continue
        section, entry = index[item.entry_id]
        if any(e.id == entry.id for e in result[section]):
            warnings.append(f"dropped duplicate entry '{entry.id}'")
            continue
        if len(result[section]) >= MAX_ENTRIES[section]:
            warnings.append(f"dropped '{entry.id}': more than {MAX_ENTRIES[section]} {section}")
            continue
        bullets = _validate_bullets(item.bullets, entry, vocab, used_ids, warnings)
        if bullets:
            result[section].append(_tailored_entry(entry, bullets))
        else:
            warnings.append(f"dropped '{entry.id}': no valid bullets")
    return result


def _validate_bullets(
    items: list[LLMBullet], entry: Entry, vocab: set[str], used_ids: set[str], warnings: list[str]
) -> list[TailoredBullet]:
    own = {b.id: b for b in entry.bullets}
    out: list[TailoredBullet] = []
    for item in items:
        source = own.get(item.source_id)
        if source is None:
            warnings.append(f"dropped bullet '{item.source_id}': not a bullet of '{entry.id}'")
            continue
        if source.id in used_ids:
            warnings.append(f"dropped duplicate bullet '{source.id}'")
            continue
        if len(out) >= MAX_BULLETS_PER_ENTRY:
            warnings.append(f"dropped '{source.id}': more than {MAX_BULLETS_PER_ENTRY} bullets")
            continue
        text, reason = check_rephrase(source, item.text, vocab)
        if reason:
            warnings.append(f"reverted '{source.id}' to original: {reason}")
        used_ids.add(source.id)
        out.append(TailoredBullet(source_id=source.id, text=text, original=source.text))
    return out


def _tailored_entry(entry: Entry, bullets: list[TailoredBullet]) -> TailoredEntry:
    return TailoredEntry(
        id=entry.id,
        title=entry.title,
        org=entry.org,
        start=entry.start,
        end=entry.end,
        link=entry.link,
        stack=entry.stack,
        bullets=bullets,
    )


def _validate_achievements(
    ids: list[str], master: MasterResume, warnings: list[str]
) -> list[TailoredBullet]:
    known = {b.id: b for b in master.achievements}
    out: list[TailoredBullet] = []
    for achievement_id in ids:
        bullet = known.get(achievement_id)
        if bullet is None:
            warnings.append(f"dropped unknown achievement id '{achievement_id}'")
        elif all(a.source_id != bullet.id for a in out) and len(out) < MAX_ACHIEVEMENTS:
            out.append(TailoredBullet(source_id=bullet.id, text=bullet.text, original=bullet.text))
    return out


def _validate_skills(ordered: list[str], master_skills: Skills, warnings: list[str]) -> Skills:
    """Keep every master skill in its group; move the ones the LLM ranked to the front."""
    rank: dict[str, int] = {}
    known = {canonical(s) for s in master_skills.all()}
    for skill in ordered:
        key = canonical(skill)
        if key not in known:
            warnings.append(f"dropped skill not in master resume: '{skill}'")
        rank.setdefault(key, len(rank))
    groups = {}
    for name, values in master_skills.model_dump().items():
        groups[name] = sorted(values, key=lambda s: rank.get(canonical(s), len(rank) + 1))
    return Skills(**groups)
