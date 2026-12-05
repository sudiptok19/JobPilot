"""Data models for JobPilot.

The master resume is the single source of truth for every tailored resume.
Each bullet has a stable ``id`` so later phases can prove that every line in a
tailored resume came from this file.
"""

import re
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

_DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")


def _normalize_date(value: Any) -> Any:
    """Accept 2026, "2026-08", a YAML date or "present"; return "YYYY[-MM]" or "Present"."""
    if isinstance(value, date):
        return value.strftime("%Y-%m")
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if isinstance(value, str):
        value = value.strip()
        if value.lower() == "present":
            return "Present"
        if not _DATE_RE.match(value):
            raise ValueError(f"date must look like 2026 or 2026-08 or 'present', got {value!r}")
    return value


def _normalize_tags(value: Any) -> Any:
    """Lowercase and strip tags so matching is case-insensitive."""
    if isinstance(value, list):
        return [str(tag).strip().lower() for tag in value]
    return value


YearMonth = Annotated[str, BeforeValidator(_normalize_date)]
Tags = Annotated[list[str], BeforeValidator(_normalize_tags)]
NonEmptyStr = Annotated[str, Field(min_length=1)]


class StrictModel(BaseModel):
    """Base model: reject unknown keys (catches typos like `bulets:`) and trim strings."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Link(StrictModel):
    label: NonEmptyStr
    url: NonEmptyStr


class Basics(StrictModel):
    name: NonEmptyStr
    email: NonEmptyStr
    phone: str | None = None
    location: str | None = None
    links: list[Link] = Field(default_factory=list)


class Education(StrictModel):
    school: NonEmptyStr
    degree: NonEmptyStr
    location: str | None = None
    start: YearMonth | None = None
    end: YearMonth | None = None
    score: str | None = None


class Bullet(StrictModel):
    id: NonEmptyStr
    text: NonEmptyStr
    tags: Tags = Field(default_factory=list)
    priority: int = Field(default=2, ge=1, le=3, description="1 = strongest, 3 = filler")


class Entry(StrictModel):
    """A project, job, internship, hackathon or leadership/volunteer role."""

    id: NonEmptyStr
    title: NonEmptyStr
    org: str | None = None
    start: YearMonth | None = None
    end: YearMonth | None = None
    link: str | None = None
    stack: list[str] = Field(default_factory=list, description="Tech shown next to the title")
    bullets: list[Bullet] = Field(min_length=1)


class Certification(StrictModel):
    name: NonEmptyStr
    issuer: str | None = None
    date: YearMonth | None = None
    link: str | None = None


class Skills(StrictModel):
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    databases: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    concepts: list[str] = Field(default_factory=list)
    coursework: list[str] = Field(default_factory=list)

    def all(self) -> list[str]:
        return [
            *self.languages,
            *self.frameworks,
            *self.databases,
            *self.tools,
            *self.concepts,
            *self.coursework,
        ]


ENTRY_SECTIONS = ("experience", "projects", "leadership")


Loc = tuple[str | int, ...]


class MasterResume(StrictModel):
    basics: Basics
    education: list[Education] = Field(min_length=1)
    experience: list[Entry] = Field(default_factory=list)
    projects: list[Entry] = Field(default_factory=list)
    leadership: list[Entry] = Field(default_factory=list)
    achievements: list[Bullet] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    skills: Skills = Field(default_factory=Skills)

    def iter_bullets(self) -> list[tuple[Loc, Bullet]]:
        """Every bullet in the file, with its location (e.g. ("projects", 0, "bullets", 1))."""
        found: list[tuple[Loc, Bullet]] = []
        for section in ENTRY_SECTIONS:
            entries: list[Entry] = getattr(self, section)
            for i, entry in enumerate(entries):
                for j, bullet in enumerate(entry.bullets):
                    found.append(((section, i, "bullets", j), bullet))
        for k, bullet in enumerate(self.achievements):
            found.append((("achievements", k), bullet))
        return found

    def bullet_by_id(self) -> dict[str, Bullet]:
        return {bullet.id: bullet for _, bullet in self.iter_bullets()}

    @model_validator(mode="after")
    def _unique_ids(self) -> "MasterResume":
        _raise_on_duplicates(
            "duplicate_bullet_id",
            "Duplicate bullet id '{id}': bullet ids must be unique across the whole file",
            [(bullet.id, (*loc, "id")) for loc, bullet in self.iter_bullets()],
        )
        _raise_on_duplicates(
            "duplicate_entry_id",
            "Duplicate entry id '{id}': experience/project/leadership ids must be unique",
            [
                (entry.id, (section, i, "id"))
                for section in ENTRY_SECTIONS
                for i, entry in enumerate(getattr(self, section))
            ],
        )
        return self


def _raise_on_duplicates(kind: str, message: str, items: list[tuple[str, Loc]]) -> None:
    """Raise a PydanticCustomError naming the first duplicated id and every place it appears.

    The locations go in the error context so the loader can point at YAML line numbers.
    """
    seen: dict[str, list[Loc]] = {}
    for item_id, loc in items:
        seen.setdefault(item_id, []).append(loc)
    for item_id, locs in seen.items():
        if len(locs) > 1:
            raise PydanticCustomError(kind, message, {"id": item_id, "locs": locs})
