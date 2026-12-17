"""Session management routes and shared session authorization dependency."""

import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.logging import logger
from app.core.security import create_session_token, rate_limiter, verify_session_token
from app.models import get_db
from app.models.session import InterviewSession
from app.schemas.candidate import (
    SessionCreateRequest,
    SessionResponse,
    SessionUpdateRequest,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _validate_uuid(session_id: str) -> None:
    try:
        uuid.UUID(session_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_SESSION_ID", "message": "Invalid session ID format."},
        ) from exc


def get_authorized_session(
    session_id: str,
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    db: Session = Depends(get_db),
) -> InterviewSession:
    """Validate session_id, verify ownership token, and return the InterviewSession."""
    _validate_uuid(session_id)
    session = db.query(InterviewSession).filter(InterviewSession.id == session_id).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Interview session not found."},
        )
    if not verify_session_token(session_id, x_session_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "UNAUTHORIZED", "message": "Invalid or missing session token."},
        )
    return session


def _to_session_response(
    session: InterviewSession, token: Optional[str] = None
) -> SessionResponse:
    total_questions = 0
    if session.plan_json:
        try:
            total_questions = len(json.loads(session.plan_json))
        except Exception:
            total_questions = 0
    return SessionResponse(
        session_id=session.id,
        session_token=token,
        candidate_name=session.candidate_name,
        target_role=session.target_role,
        experience_level=session.experience_level,
        difficulty=session.difficulty,
        mode=session.mode,
        status=session.status,
        consent_given=session.consent_given,
        current_question_index=session.current_question_index,
        total_questions=total_questions,
        created_at=session.created_at,
        completed_at=session.completed_at,
    )


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> SessionResponse:
    """Create a new candidate interview session."""
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"create_session:{client_ip}")

    session = InterviewSession(
        candidate_name=payload.candidate_name,
        target_role=payload.target_role,
        experience_level=payload.experience_level,
        difficulty=payload.difficulty,
        consent_given=payload.consent_given,
        status="created",
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    token = create_session_token(session.id)
    logger.info("Created interview session id=%s", session.id)
    return _to_session_response(session, token=token)


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session: InterviewSession = Depends(get_authorized_session),
) -> SessionResponse:
    """Retrieve current status and details for an authorized session."""
    return _to_session_response(session)


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(
    payload: SessionUpdateRequest,
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> SessionResponse:
    """Confirm or update target role, experience level, or difficulty."""
    if payload.target_role is not None:
        session.target_role = payload.target_role
    if payload.experience_level is not None:
        session.experience_level = payload.experience_level
    if payload.difficulty is not None:
        session.difficulty = payload.difficulty
    db.commit()
    db.refresh(session)
    return _to_session_response(session)


@router.delete("/{session_id}", status_code=status.HTTP_200_OK)
def delete_session(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> dict:
    """Delete a candidate session and all associated resume/transcript/result data."""
    session_id = session.id
    db.delete(session)
    db.commit()
    logger.info("Deleted interview session id=%s", session_id)
    return {"deleted": True, "session_id": session_id}
