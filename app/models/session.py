"""InterviewSession and ResumeProfile ORM models."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.models import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InterviewSession(Base):
    """Represents a candidate's interview session."""

    __tablename__ = "interview_sessions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    candidate_name = Column(String(80), nullable=False)
    target_role = Column(String(100), nullable=False)
    experience_level = Column(String(32), nullable=True, default="0-2 years")
    difficulty = Column(String(20), nullable=True, default="intermediate")
    mode = Column(String(16), nullable=True)  # text | video
    status = Column(
        String(32), nullable=False, default="created"
    )  # created | resume_uploaded | analysed | in_progress | completed | failed
    consent_given = Column(Boolean, nullable=False, default=True)
    plan_json = Column(Text, nullable=True)
    current_question_index = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    resume_profile = relationship(
        "ResumeProfile",
        back_populates="session",
        uselist=False,
        cascade="all, delete-orphan",
    )
    messages = relationship(
        "InterviewMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="InterviewMessage.sequence_number",
    )
    result = relationship(
        "InterviewResult",
        back_populates="session",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ResumeProfile(Base):
    """Stores extracted resume text and structured AI analysis for a session."""

    __tablename__ = "resume_profiles"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    file_name = Column(String(128), nullable=False)
    extracted_text = Column(Text, nullable=True)
    analysis_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    session = relationship("InterviewSession", back_populates="resume_profile")
