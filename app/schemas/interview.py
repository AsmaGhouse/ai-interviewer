"""Interview flow, questions, transcript, and video session schemas."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

QuestionCategory = Literal["technical", "project", "behavioural", "problem_solving"]
InterviewMode = Literal["text", "video"]


class InterviewQuestion(BaseModel):
    """A single structured interview question."""

    question_id: str
    question: str
    category: QuestionCategory = "technical"
    difficulty: Literal["beginner", "intermediate", "advanced"] = "intermediate"
    reason: str = ""


class StartInterviewRequest(BaseModel):
    """Payload to start text or video interview mode."""

    mode: InterviewMode = "text"
    consent_given: bool = True


class StartInterviewResponse(BaseModel):
    """Response when an interview starts."""

    session_id: str
    mode: InterviewMode
    status: str
    intro_message: str
    current_question: InterviewQuestion
    question_number: int
    total_questions: int


class SubmitAnswerRequest(BaseModel):
    """Payload to submit an answer (or skip) for the current question."""

    question_id: str = Field(..., min_length=1, max_length=32)
    answer_text: str = Field(default="", max_length=8000)
    skipped: bool = False

    @field_validator("answer_text", mode="before")
    @classmethod
    def strip_answer(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return ""


class SubmitAnswerResponse(BaseModel):
    """Response after recording an answer and selecting the next question."""

    session_id: str
    question_id: str
    recorded: bool = True
    is_complete: bool = False
    is_follow_up: bool = False
    next_question: Optional[InterviewQuestion] = None
    question_number: int
    total_questions: int


class TranscriptMessage(BaseModel):
    """A single message in the interview transcript."""

    id: str
    question_id: str
    speaker: Literal["interviewer", "candidate"]
    message_text: str
    sequence_number: int
    skipped: bool = False
    created_at: datetime


class TranscriptResponse(BaseModel):
    """Full transcript for an interview session."""

    session_id: str
    status: str
    mode: Optional[str] = None
    messages: List[TranscriptMessage] = Field(default_factory=list)


class VideoSessionRequest(BaseModel):
    """Payload to initialise a Beyond Presence + LiveKit video session."""

    consent_given: bool = False


class VideoSessionResponse(BaseModel):
    """Video session connection details or graceful fallback instruction."""

    available: bool
    provider: str = "beyond_presence"
    room_name: Optional[str] = None
    livekit_url: Optional[str] = None
    livekit_token: Optional[str] = None
    avatar_id: Optional[str] = None
    beyond_presence_session_id: Optional[str] = None
    embed_url: Optional[str] = None
    fallback_mode: str = "text"
    message: str
