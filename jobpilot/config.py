"""User settings (data/settings.yaml) and the company list (data/companies.yaml)."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

DEFAULT_SETTINGS_PATH = Path("data/settings.yaml")
DEFAULT_COMPANIES_PATH = Path("data/companies.yaml")

Ats = Literal["greenhouse", "lever", "ashby"]


class ConfigError(Exception):
    """A settings or companies file is missing or invalid."""


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title_keywords: list[str] = Field(
        default_factory=lambda: ["intern", "internship", "trainee", "summer"],
        description="Keep only job titles containing one of these words (case-insensitive).",
    )


class Company(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    ats: Ats
    board: str = Field(description="Board name from the careers URL, e.g. greenhouse.io/<board>")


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
