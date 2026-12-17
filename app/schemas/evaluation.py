"""Evaluation and scorecard schemas."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class QuestionEvaluation(BaseModel):
    """LLM evaluation for a single question-answer pair."""

    question_id: str
    score: float = Field(default=0.0, ge=0.0, le=10.0)
    max_score: float = Field(default=10.0, gt=0.0)
    technical_correctness: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    role_relevance: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    problem_solving: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    communication_clarity: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    resume_alignment: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    evidence: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    improvements: List[str] = Field(default_factory=list)
    not_enough_evidence: bool = False


class DimensionScore(BaseModel):
    """One of the 5 weighted rubric dimensions."""

    dimension: str
    weight: int
    score: Optional[float] = None
    not_enough_evidence: bool = False
    explanation: str


class QuestionFeedbackItem(BaseModel):
    """Per-question feedback shown on the scorecard."""

    question_id: str
    question: str
    answer_summary: str
    score: float
    max_score: float = 10.0
    feedback: str
    skipped: bool = False


class SampleAnswerImprovement(BaseModel):
    """An illustrative example of how one answer could be improved."""

    question_id: str
    question: str
    sample_answer: str
    why_it_works: str


class ScorecardResponse(BaseModel):
    """Complete interview scorecard."""

    session_id: str
    candidate_name: str
    target_role: str
    interview_date: datetime
    mode: str
    overall_score: float
    dimensions: List[DimensionScore]
    strengths: List[str]
    improvement_areas: List[str]
    question_feedback: List[QuestionFeedbackItem]
    suggested_topics: List[str]
    sample_improvement: Optional[SampleAnswerImprovement] = None
    disclaimer: str = (
        "This scorecard is generated for interview practice and learning purposes only. "
        "It is not an automated hiring decision or an objective measure of employability. "
        "AI-generated feedback may be imperfect and should be reviewed critically."
    )
