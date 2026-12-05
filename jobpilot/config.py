"""User settings (data/settings.yaml) and the company list (data/companies.yaml)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_SETTINGS_PATH = Path("data/settings.yaml")
DEFAULT_COMPANIES_PATH = Path("data/companies.yaml")

Ats = Literal["greenhouse", "lever", "ashby", "smartrecruiters", "workable"]


class ConfigError(Exception):
    """A settings or companies file is missing or invalid."""


class Profile(BaseModel):
    """What the eligibility gate checks a job against."""

    model_config = ConfigDict(extra="forbid")

    grad_year: int = 2028
    degree: str = "B.Tech CSE"
    locations: list[str] = Field(
        default_factory=lambda: ["India", "Kolkata", "Bengaluru", "Bangalore"],
        description="A job is eligible if its location mentions one of these.",
    )
    remote_ok: bool = True
    remote_regions: list[str] = Field(
        default_factory=lambda: ["India", "APAC", "Asia", "Anywhere", "Worldwide", "Global"],
        description="Remote jobs must be open to one of these (or name no region at all).",
    )


class Weights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_match: float = 50
    nice_to_have: float = 15
    role_type: float = 20
    freshness: float = 15


class RoleTypes(BaseModel):
    """Words in a job title that make it a better or worse fit (whole words, any case)."""

    model_config = ConfigDict(extra="forbid")

    preferred: list[str] = Field(
        default_factory=lambda: [
            "software", "sde", "swe", "developer", "engineer", "engineering", "backend",
            "back-end", "frontend", "front-end", "full-stack", "full stack", "fullstack",
            "web", "mobile", "machine learning", "ml", "ai", "data engineer", "platform",
        ]
    )  # fmt: skip
    avoided: list[str] = Field(
        default_factory=lambda: [
            "sales", "support", "marketing", "finance", "accounting", "recruiting", "recruiter",
            "hr", "legal", "operations", "operator", "business development", "customer",
            "talent acquisition", "recruitment", "people partner", "content",
        ]
    )  # fmt: skip


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_keywords: list[str] = Field(
        default_factory=lambda: ["intern", "internship", "trainee", "summer"],
        description="Keep only job titles containing one of these words (case-insensitive).",
    )
    profile: Profile = Field(default_factory=Profile)
    weights: Weights = Field(default_factory=Weights)
    role_types: RoleTypes = Field(default_factory=RoleTypes)
    freshness_days: int = Field(
        default=60, description="Postings this many days old (or older) get 0 freshness."
    )


class Company(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    ats: Ats
    board: str = Field(description="Board name from the careers URL, e.g. greenhouse.io/<board>")
    country: str | None = Field(
        default=None,
        description="SmartRecruiters only: limit a big board to one country code, e.g. in",
    )


class CompanyList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companies: list[Company] = Field(default_factory=list)


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: the top level must be a mapping")
    return data


def load_settings(path: Path = DEFAULT_SETTINGS_PATH) -> Settings:
    """Settings from YAML; defaults if the file doesn't exist."""
    if not path.is_file():
        return Settings()
    try:
        return Settings.model_validate(_read_yaml(path))
    except ValueError as exc:
        raise ConfigError(f"{path}: {exc}") from None


def load_companies(path: Path = DEFAULT_COMPANIES_PATH) -> list[Company]:
    if not path.is_file():
        raise ConfigError(f"Company list not found: {path}")
    try:
        return CompanyList.model_validate(_read_yaml(path)).companies
    except ValueError as exc:
        raise ConfigError(f"{path}: {exc}") from None
