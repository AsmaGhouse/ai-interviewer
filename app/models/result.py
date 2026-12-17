"""InterviewResult ORM model."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import relationship

from app.models import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InterviewResult(Base):
    """Stores the evaluated scorecard for a completed interview session."""

    __tablename__ = "interview_results"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    overall_score = Column(Float, nullable=False)
    dimension_scores_json = Column(Text, nullable=False)
    feedback_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    session = relationship("InterviewSession", back_populates="result")
