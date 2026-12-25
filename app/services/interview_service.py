"""Interview orchestration service managing state transitions and persistence."""

import json
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings

from app.models.message import InterviewMessage
from app.models.result import InterviewResult
from app.models.session import InterviewSession
from app.schemas.interview import (
    InterviewQuestion,
    StartInterviewResponse,
    SubmitAnswerResponse,
)
from app.schemas.resume import ResumeAnalysis
from app.services.groq_service import GroqService, groq_service
from app.services.question_service import generate_interview_plan, maybe_generate_follow_up


def _next_sequence_number(db: Session, session_id: str) -> int:
    last = (
        db.query(InterviewMessage)
        .filter(InterviewMessage.session_id == session_id)
        .order_by(InterviewMessage.sequence_number.desc())
        .first()
    )
    return (last.sequence_number + 1) if last else 1


def _load_plan(session: InterviewSession) -> List[InterviewQuestion]:
    if not session.plan_json:
        return []
    raw = json.loads(session.plan_json)
    return [InterviewQuestion.model_validate(item) for item in raw]


def start_interview(
    db: Session,
    session: InterviewSession,
    mode: str,
    consent_given: bool = True,
    llm: GroqService | None = None,
) -> StartInterviewResponse:
    """Start or restart an interview session, generating the question plan and first question."""
    if not session.resume_profile or not session.resume_profile.analysis_json:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "RESUME_NOT_ANALYSED",
                "message": "Please upload and analyse a resume before starting the interview.",
            },
        )

    if mode == "video" and not consent_given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CONSENT_REQUIRED",
                "message": "Explicit consent is required before starting a video interview.",
            },
        )

    analysis = ResumeAnalysis.model_validate_json(session.resume_profile.analysis_json)
    questions = generate_interview_plan(
        target_role=session.target_role,
        experience_level=session.experience_level or "0-2 years",
        difficulty=session.difficulty or "intermediate",
        resume_analysis=analysis,
        llm=llm,
    )

    # Clear previous transcript/result if retrying
    db.query(InterviewMessage).filter(InterviewMessage.session_id == session.id).delete()
    db.query(InterviewResult).filter(InterviewResult.session_id == session.id).delete()

    session.mode = mode
    session.consent_given = consent_given
    session.status = "in_progress"
    session.completed_at = None
    session.current_question_index = 0
    session.plan_json = json.dumps([q.model_dump() for q in questions])

    first_q = questions[0]
    intro_message = (
        f"Hello {session.candidate_name}! I am your AI mock interviewer for the "
        f"{session.target_role} role. I will ask you {len(questions)} questions one at a time, "
        "covering your resume, technical concepts, problem-solving, and communication. "
        "You can answer each question, skip if needed, or end the interview at any time."
    )

    db.add(
        InterviewMessage(
            session_id=session.id,
            question_id="intro",
            speaker="interviewer",
            message_text=intro_message,
            sequence_number=1,
        )
    )
    db.add(
        InterviewMessage(
            session_id=session.id,
            question_id=first_q.question_id,
            speaker="interviewer",
            message_text=first_q.question,
            sequence_number=2,
        )
    )
    db.commit()
    db.refresh(session)

    return StartInterviewResponse(
        session_id=session.id,
        mode=mode,  # type: ignore[arg-type]
        status=session.status,
        intro_message=intro_message,
        current_question=first_q,
        question_number=1,
        total_questions=len(questions),
    )


def submit_answer(
    db: Session,
    session: InterviewSession,
    question_id: str,
    answer_text: str,
    skipped: bool = False,
    llm: GroqService | None = None,
) -> SubmitAnswerResponse:
    """Persist candidate's answer and advance to follow-up or next question."""
    if session.status != "in_progress":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INTERVIEW_NOT_IN_PROGRESS",
                "message": "The interview is not currently in progress.",
            },
        )

    if not skipped and not answer_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "EMPTY_ANSWER",
                "message": "Please enter an answer or choose Skip Question.",
            },
        )

    plan = _load_plan(session)
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "NO_QUESTION_PLAN",
                "message": "Interview question plan not found.",
            },
        )

    # Idempotency check: prevent duplicate answer submission for the same question_id
    existing_answer = (
        db.query(InterviewMessage)
        .filter(
            InterviewMessage.session_id == session.id,
            InterviewMessage.question_id == question_id,
            InterviewMessage.speaker == "candidate",
        )
        .first()
    )
    if existing_answer:
        idx = min(session.current_question_index, len(plan) - 1)
        is_complete = session.current_question_index >= len(plan)
        return SubmitAnswerResponse(
            session_id=session.id,
            question_id=question_id,
            recorded=True,
            is_complete=is_complete,
            is_follow_up=False,
            next_question=None if is_complete else plan[idx],
            question_number=min(session.current_question_index + 1, len(plan)),
            total_questions=len(plan),
        )

    # Determine the active question (either planned or the latest interviewer follow-up)
    last_interviewer_msg = (
        db.query(InterviewMessage)
        .filter(
            InterviewMessage.session_id == session.id,
            InterviewMessage.speaker == "interviewer",
        )
        .order_by(InterviewMessage.sequence_number.desc())
        .first()
    )
    if not last_interviewer_msg or last_interviewer_msg.question_id != question_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "QUESTION_MISMATCH",
                "message": "Submitted question_id does not match the current active question.",
            },
        )

    # Persist candidate answer BEFORE requesting next question / follow-up
    seq = _next_sequence_number(db, session.id)
    stored_text = "Skipped by candidate." if skipped else answer_text.strip()
    db.add(
        InterviewMessage(
            session_id=session.id,
            question_id=question_id,
            speaker="candidate",
            message_text=stored_text,
            sequence_number=seq,
            skipped=skipped,
        )
    )
    db.commit()

    current_idx = session.current_question_index
    current_planned_q = plan[current_idx] if current_idx < len(plan) else plan[-1]

    # Check if a follow-up is appropriate (only for non-skipped main questions)
    if not skipped and not question_id.endswith("_followup"):
        asked = [
            m.message_text
            for m in db.query(InterviewMessage)
            .filter(
                InterviewMessage.session_id == session.id,
                InterviewMessage.speaker == "interviewer",
            )
            .all()
        ]
        follow_up = maybe_generate_follow_up(
            target_role=session.target_role,
            difficulty=session.difficulty or "intermediate",
            current_question=current_planned_q,
            answer_text=stored_text,
            asked_questions=asked,
            llm=llm,
        )
        if follow_up is not None:
            db.add(
                InterviewMessage(
                    session_id=session.id,
                    question_id=follow_up.question_id,
                    speaker="interviewer",
                    message_text=follow_up.question,
                    sequence_number=_next_sequence_number(db, session.id),
                )
            )
            db.commit()
            return SubmitAnswerResponse(
                session_id=session.id,
                question_id=question_id,
                recorded=True,
                is_complete=False,
                is_follow_up=True,
                next_question=follow_up,
                question_number=current_idx + 1,
                total_questions=len(plan),
            )

    # Advance to the next planned question
    next_idx = current_idx + 1
    session.current_question_index = next_idx

    if next_idx >= len(plan):
        session.status = "completed"
        session.completed_at = datetime.now(timezone.utc)
        db.commit()
        return SubmitAnswerResponse(
            session_id=session.id,
            question_id=question_id,
            recorded=True,
            is_complete=True,
            is_follow_up=False,
            next_question=None,
            question_number=len(plan),
            total_questions=len(plan),
        )

    next_q = plan[next_idx]
    db.add(
        InterviewMessage(
            session_id=session.id,
            question_id=next_q.question_id,
            speaker="interviewer",
            message_text=next_q.question,
            sequence_number=_next_sequence_number(db, session.id),
        )
    )
    db.commit()

    return SubmitAnswerResponse(
        session_id=session.id,
        question_id=question_id,
        recorded=True,
        is_complete=False,
        is_follow_up=False,
        next_question=next_q,
        question_number=next_idx + 1,
        total_questions=len(plan),
    )


def end_interview(db: Session, session: InterviewSession) -> InterviewSession:
    """End an interview early or normally, preserving all saved answers."""
    if session.status not in ("in_progress", "completed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_STATE",
                "message": "Interview cannot be ended in its current state.",
            },
        )
    if session.status != "completed":
        session.status = "completed"
        session.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(session)
    return session


def cleanup_expired_sessions(db: Session, retention_hours: Optional[int] = None) -> int:
    """Delete interview sessions older than RETENTION_HOURS for privacy compliance."""
    hours = retention_hours if retention_hours is not None else get_settings().RETENTION_HOURS
    if hours <= 0:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    expired = db.query(InterviewSession).filter(InterviewSession.created_at < cutoff).all()
    count = len(expired)
    for sess in expired:
        db.delete(sess)
    if count:
        db.commit()
    return count
