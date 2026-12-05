"""Extract structured requirements from a job description (LLM, JSON output)."""

from collections.abc import Callable

from pydantic import BaseModel, Field

from jobpilot.llm import complete_json


class JDRequirements(BaseModel):
    role: str = Field(description="Job title, e.g. 'Software Engineering Intern'.")
    company: str = Field(description="Company name, or 'Unknown' if not stated.")
    must_have: list[str] = Field(
        default_factory=list,
        description="Required skills/technologies, each a short term like 'Python' or 'REST APIs'.",
    )
    nice_to_have: list[str] = Field(
        default_factory=list, description="Preferred / bonus skills, short terms."
    )
    keywords: list[str] = Field(
        default_factory=list,
        description="Other important terms (domains, practices), short terms, max 15.",
    )
    eligibility_notes: list[str] = Field(
        default_factory=list,
        description="Graduation year, degree, location, work authorization, duration, stipend.",
    )


SYSTEM_PROMPT = """You extract requirements from internship and job descriptions.
Return only what the description states. Do not guess or add skills it does not mention.
Use short terms (1-3 words) for skills, e.g. "Python", "React", "REST APIs", "SQL".
Put a skill in must_have only if the description says it is required; otherwise nice_to_have.
"""

CompleteJson = Callable[..., BaseModel]


def extract_requirements(jd_text: str, llm: CompleteJson = complete_json) -> JDRequirements:
    jd_text = jd_text.strip()
    if not jd_text:
        raise ValueError("Job description is empty.")
    result = llm(SYSTEM_PROMPT, f"Job description:\n\n{jd_text}", JDRequirements, fast=True)
    assert isinstance(result, JDRequirements)
    return result
