"""Resume upload, PDF extraction, and Groq analysis routes."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.routes.sessions import get_authorized_session
from app.core.logging import logger
from app.core.security import rate_limiter, sanitize_filename
from app.models import get_db
from app.models.session import InterviewSession, ResumeProfile
from app.schemas.resume import (
    ResumeAnalysis,
    ResumeProfileResponse,
    ResumeUploadResponse,
)
from app.services.pdf_service import extract_pdf_text
from app.services.resume_analysis_service import analyse_resume_text

router = APIRouter(prefix="/sessions", tags=["resumes"])


@router.post("/{session_id}/resume", response_model=ResumeUploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> ResumeUploadResponse:
    """Upload and validate a PDF resume, extract its text, and store it privately."""
    rate_limiter.check(f"upload:{session.id}")

    raw_bytes = await file.read()
    extracted = extract_pdf_text(
        data=raw_bytes,
        filename=file.filename,
        content_type=file.content_type,
    )
    safe_name = sanitize_filename(file.filename)

    if session.resume_profile:
        session.resume_profile.file_name = safe_name
        session.resume_profile.extracted_text = extracted.text
        session.resume_profile.analysis_json = None
    else:
        profile = ResumeProfile(
            session_id=session.id,
            file_name=safe_name,
            extracted_text=extracted.text,
        )
        db.add(profile)

    session.status = "resume_uploaded"
    db.commit()
    logger.info("Resume uploaded and extracted session_id=%s chars=%d", session.id, extracted.char_count)

    return ResumeUploadResponse(
        session_id=session.id,
        file_name=safe_name,
        char_count=extracted.char_count,
        status=session.status,
        truncated=extracted.truncated,
        truncation_notice=extracted.truncation_notice,
    )


@router.post("/{session_id}/resume/analyse", response_model=ResumeProfileResponse)
def analyse_resume(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> ResumeProfileResponse:
    """Analyse the uploaded resume with Groq and persist structured JSON."""
    rate_limiter.check(f"llm:{session.id}")

    if not session.resume_profile or not session.resume_profile.extracted_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "RESUME_NOT_UPLOADED",
                "message": "Please upload a PDF resume before running analysis.",
            },
        )

    analysis = analyse_resume_text(
        resume_text=session.resume_profile.extracted_text,
        target_role=session.target_role,
    )
    session.resume_profile.analysis_json = analysis.model_dump_json()
    session.status = "analysed"
    db.commit()
    db.refresh(session.resume_profile)

    return ResumeProfileResponse(
        session_id=session.id,
        file_name=session.resume_profile.file_name,
        analysis=analysis,
        created_at=session.resume_profile.created_at,
    )


@router.get("/{session_id}/resume", response_model=ResumeProfileResponse)
def get_resume_profile(
    session: InterviewSession = Depends(get_authorized_session),
) -> ResumeProfileResponse:
    """Retrieve the extracted and analysed resume profile."""
    if not session.resume_profile or not session.resume_profile.analysis_json:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "RESUME_PROFILE_NOT_FOUND",
                "message": "Resume analysis is not available yet for this session.",
            },
        )

    analysis = ResumeAnalysis.model_validate_json(session.resume_profile.analysis_json)
    return ResumeProfileResponse(
        session_id=session.id,
        file_name=session.resume_profile.file_name,
        analysis=analysis,
        created_at=session.resume_profile.created_at,
    )
