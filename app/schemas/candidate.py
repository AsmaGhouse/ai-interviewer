"""Candidate and session schemas."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

ExperienceLevel = Literal["Fresher", "0-2 years", "3-5 years", "6+ years"]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]


class SessionCreateRequest(BaseModel):
    """Payload to create a new interview session."""

    candidate_name: str = Field(..., min_length=2, max_length=80)
    target_role: str = Field(..., min_length=2, max_length=100)
    experience_level: Optional[ExperienceLevel] = "0-2 years"
    difficulty: Optional[DifficultyLevel] = "intermediate"
    consent_given: bool = True

    @field_validator("candidate_name", "target_role", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("difficulty", mode="before")
    @classmethod
    def normalize_difficulty(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class SessionUpdateRequest(BaseModel):
    """Payload to confirm or update target role / settings before interview."""

    target_role: Optional[str] = Field(default=None, min_length=2, max_length=100)
    experience_level: Optional[ExperienceLevel] = None
    difficulty: Optional[DifficultyLevel] = None

    @field_validator("target_role", mode="before")
    @classmethod
    def strip_role(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            return value.strip()
        return value


class SessionResponse(BaseModel):
    """Public representation of an interview session."""

    session_id: str
    session_token: Optional[str] = None
    candidate_name: str
    target_role: str
    experience_level: Optional[str] = None
    difficulty: Optional[str] = None
    mode: Optional[str] = None
    status: str
    consent_given: bool = True
    current_question_index: int = 0
    total_questions: int = 0
    created_at: datetime
    completed_at: Optional[datetime] = None
