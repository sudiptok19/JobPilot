from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.loader import load_master

EXAMPLE = Path(__file__).parent.parent / "data" / "master_resume.example.yaml"


@pytest.fixture
def master() -> MasterResume:
    """The made-up example resume (never the user's real one)."""
    return load_master(EXAMPLE)


@pytest.fixture
def reqs() -> JDRequirements:
    return JDRequirements(
        role="Software Engineering Intern",
        company="Acme Labs",
        must_have=["React", "Node.js", "REST APIs"],
        nice_to_have=["Docker", "Kubernetes"],
        keywords=["testing", "CI/CD"],
        eligibility_notes=["Graduating 2028"],
    )


class FakeLLM:
    """Stands in for jobpilot.llm.complete_json: returns canned replies by schema."""

    def __init__(self, replies: dict[type[BaseModel], BaseModel]) -> None:
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    def __call__(self, system: str, user: str, schema: type[BaseModel], **kw: Any) -> BaseModel:
        self.calls.append({"system": system, "user": user, "schema": schema, **kw})
        return self.replies[schema]


@pytest.fixture
def fake_llm() -> Callable[[dict[type[BaseModel], BaseModel]], FakeLLM]:
    return FakeLLM
