"""InterviewMessage ORM model."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.models import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InterviewMessage(Base):
    """Represents a single turn (question or answer) in an interview transcript."""

    __tablename__ = "interview_messages"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id = Column(String(32), nullable=False)
    speaker = Column(String(20), nullable=False)  # interviewer | candidate
    message_text = Column(Text, nullable=False)
    sequence_number = Column(Integer, nullable=False)
    skipped = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    session = relationship("InterviewSession", back_populates="messages")
