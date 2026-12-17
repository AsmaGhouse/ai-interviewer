"""Evaluation and scorecard routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.routes.sessions import get_authorized_session
from app.core.security import rate_limiter
from app.models import get_db
from app.models.result import InterviewResult
from app.models.session import InterviewSession
from app.schemas.evaluation import ScorecardResponse
from app.services.scoring_service import generate_scorecard

router = APIRouter(prefix="/sessions", tags=["results"])


@router.post("/{session_id}/evaluate", response_model=ScorecardResponse)
def evaluate_session_endpoint(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> ScorecardResponse:
    """Evaluate the interview transcript and generate the weighted scorecard."""
    rate_limiter.check(f"llm:{session.id}")
    return generate_scorecard(db=db, session=session)


@router.get("/{session_id}/result", response_model=ScorecardResponse)
def get_result_endpoint(
    session: InterviewSession = Depends(get_authorized_session),
    db: Session = Depends(get_db),
) -> ScorecardResponse:
    """Retrieve a previously generated scorecard."""
    result = (
        db.query(InterviewResult)
        .filter(InterviewResult.session_id == session.id)
        .first()
    )
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "RESULT_NOT_FOUND",
                "message": "Scorecard has not been generated yet for this session.",
            },
        )
    return ScorecardResponse.model_validate_json(result.feedback_json)
