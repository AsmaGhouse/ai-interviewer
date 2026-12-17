"""Resume extraction and analysis schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class ExperienceItem(BaseModel):
    """A single work experience entry supported by the resume."""

    title: Optional[str] = None
    organisation: Optional[str] = None
    duration: Optional[str] = None
    evidence: str = ""

    @field_validator("evidence", mode="before")
    @classmethod
    def coerce_evidence(cls, v):
        return "" if v is None else str(v)


class ProjectItem(BaseModel):
    """A project entry supported by the resume."""

    name: str
    description: str = ""
    technologies: List[str] = Field(default_factory=list)

    @field_validator("description", mode="before")
    @classmethod
    def coerce_description(cls, v):
        return "" if v is None else str(v)

    @field_validator("technologies", mode="before")
    @classmethod
    def coerce_technologies(cls, v):
        return [] if v is None else v


class ResumeAnalysis(BaseModel):
    """Structured resume profile extracted by Groq and validated with Pydantic."""

    summary: str = ""
    skills: List[str] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    education: List[str] = Field(default_factory=list)
    unclear_or_missing: List[str] = Field(default_factory=list)
    recommended_topics: List[str] = Field(default_factory=list)
    truncated: bool = False
    truncation_notice: Optional[str] = None

    @field_validator("summary", mode="before")
    @classmethod
    def coerce_summary(cls, v):
        return "" if v is None else str(v)

    @field_validator(
        "skills",
        "experience",
        "projects",
        "education",
        "unclear_or_missing",
        "recommended_topics",
        mode="before",
    )
    @classmethod
    def coerce_lists(cls, v):
        return [] if v is None else v


class ResumeUploadResponse(BaseModel):
    """Response returned after uploading and validating a PDF resume."""

    session_id: str
    file_name: str
    char_count: int
    status: str
    truncated: bool = False
    truncation_notice: Optional[str] = None


class ResumeProfileResponse(BaseModel):
    """Response returning the stored resume analysis."""

    session_id: str
    file_name: str
    analysis: ResumeAnalysis
    created_at: datetime
