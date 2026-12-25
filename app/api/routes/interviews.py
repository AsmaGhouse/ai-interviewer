"""Interview execution, transcript, and video session routes."""

import json

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.api.routes.sessions import get_authorized_session
from app.core.security import rate_limiter
from app.models import get_db
from app.models.message import InterviewMessage
from app.models.session import InterviewSession
from app.schemas.interview import (
    StartInterviewRequest,
    StartInterviewResponse,
    SubmitAnswerRequest,
    SubmitAnswerResponse,
    TranscriptMessage,
    TranscriptResponse,
    VideoSessionRequest,
    VideoSessionResponse,
)
from app.services.avatar_service import create_video_session, verify_beyond_presence_key
from app.services.groq_service import groq_service
from app.services.interview_service import end_interview, start_interview, submit_answer

router = APIRouter(prefix="/sessions", tags=["interviews"])
video_router = APIRouter(tags=["video"])


@router.post("/{session_id}/interview/start", response_model=StartInterviewResponse)
def start_interview_endpoint(
    payload: StartInterviewRequest,
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> StartInterviewResponse:
    """Start or restart the interview in text or video mode."""
    rate_limiter.check(f"llm:{session.id}")
    return start_interview(
        db=db,
        session=session,
        mode=payload.mode,
        consent_given=payload.consent_given,
    )


@router.post("/{session_id}/interview/answer", response_model=SubmitAnswerResponse)
def submit_answer_endpoint(
    payload: SubmitAnswerRequest,
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> SubmitAnswerResponse:
    """Submit a candidate's text or transcribed answer (or skip)."""
    rate_limiter.check(f"interview:{session.id}")
    return submit_answer(
        db=db,
        session=session,
        question_id=payload.question_id,
        answer_text=payload.answer_text,
        skipped=payload.skipped,
    )


@router.get("/{session_id}/interview/transcript", response_model=TranscriptResponse)
def get_transcript_endpoint(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> TranscriptResponse:
    """Retrieve the saved interview transcript."""
    messages = (
        db.query(InterviewMessage)
        .filter(InterviewMessage.session_id == session.id)
        .order_by(InterviewMessage.sequence_number)
        .all()
    )
    return TranscriptResponse(
        session_id=session.id,
        status=session.status,
        mode=session.mode,
        messages=[
            TranscriptMessage(
                id=m.id,
                question_id=m.question_id,
                speaker=m.speaker,  # type: ignore[arg-type]
                message_text=m.message_text,
                sequence_number=m.sequence_number,
                skipped=m.skipped,
                created_at=m.created_at,
            )
            for m in messages
        ],
    )


@router.post("/{session_id}/interview/end")
def end_interview_endpoint(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> dict:
    """End the interview and preserve all recorded answers."""
    updated = end_interview(db=db, session=session)
    return {
        "session_id": updated.id,
        "status": updated.status,
        "completed_at": updated.completed_at,
    }


@router.post("/{session_id}/video/session", response_model=VideoSessionResponse)
def create_video_session_endpoint(
    payload: VideoSessionRequest,
    session: InterviewSession = Depends(get_authorized_session),
) -> VideoSessionResponse:
    """Initialise a Beyond Presence + LiveKit video session or return text fallback."""
    rate_limiter.check(f"video:{session.id}")
    questions = []
    if session.plan_json:
        try:
            questions = [q.get("question", "") for q in json.loads(session.plan_json) if q.get("question")]
        except Exception:
            questions = []
    return create_video_session(
        session_id=session.id,
        consent_given=payload.consent_given,
        target_role=session.target_role,
        candidate_name=session.candidate_name,
        questions=questions,
    )


@video_router.get("/video/verify")
def verify_video_provider_endpoint() -> dict:
    """Verify Beyond Presence API key using GET /v1/auth/verify and list available avatars."""
    return verify_beyond_presence_key()


@router.post("/{session_id}/interview/transcribe")
async def transcribe_answer_endpoint(
    file: UploadFile = File(...),
    session: InterviewSession = Depends(get_authorized_session),
) -> dict:
    """Transcribe a spoken candidate answer using Groq Whisper."""
    rate_limiter.check(f"stt:{session.id}")
    audio_bytes = await file.read()
    text = groq_service.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=file.filename or "answer.webm",
    )
    return {"text": text}
