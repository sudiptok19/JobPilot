"""Schemas for tailoring: what the LLM returns, and the validated result saved to disk."""

from pydantic import BaseModel, Field

from jobpilot.models import Basics, Certification, Education, Skills
from jobpilot.resume.jd_extract import JDRequirements

# --- What the LLM is asked to return ---------------------------------------


class LLMBullet(BaseModel):
    source_id: str = Field(description="The id of the master bullet this line comes from.")
    text: str = Field(description="The bullet, rephrased or unchanged.")


class LLMEntry(BaseModel):
    entry_id: str = Field(description="The id of the project/experience/leadership entry.")
    bullets: list[LLMBullet]


class LLMTailoring(BaseModel):
    entries: list[LLMEntry] = Field(description="Chosen entries, most relevant first.")
    achievement_ids: list[str] = Field(
        default_factory=list, description="Ids of achievements to show, most relevant first."
    )
    skills: list[str] = Field(
        default_factory=list,
        description="Skills from the candidate's skill list, most relevant to the job first.",
    )


# --- The validated result (output/<company>-<role>/tailored.json) ----------


class TailoredBullet(BaseModel):
    source_id: str
    text: str
    original: str

    @property
    def rephrased(self) -> bool:
        return self.text != self.original


class TailoredEntry(BaseModel):
    id: str
    title: str
    org: str | None = None
    start: str | None = None
    end: str | None = None
    link: str | None = None
    stack: list[str] = Field(default_factory=list)
    bullets: list[TailoredBullet]


class TailoredResume(BaseModel):
    jd: JDRequirements
    basics: Basics
    education: list[Education]
    experience: list[TailoredEntry] = Field(default_factory=list)
    projects: list[TailoredEntry] = Field(default_factory=list)
    leadership: list[TailoredEntry] = Field(default_factory=list)
    achievements: list[TailoredBullet] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    skills: Skills
    warnings: list[str] = Field(default_factory=list)
