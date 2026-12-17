"""Question plan and follow-up generation service."""

import json
from pathlib import Path
from typing import List, Optional

from app.core.config import get_settings
from app.core.security import wrap_untrusted_text
from app.schemas.interview import InterviewQuestion
from app.schemas.resume import ResumeAnalysis
from app.services.groq_service import GroqService, groq_service

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "question_generation.txt"


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def generate_interview_plan(
    target_role: str,
    experience_level: str,
    difficulty: str,
    resume_analysis: ResumeAnalysis,
    num_questions: int | None = None,
    llm: GroqService | None = None,
) -> List[InterviewQuestion]:
    """Generate a balanced, deduplicated interview question plan."""
    settings = get_settings()
    count = num_questions or settings.INTERVIEW_QUESTION_COUNT
    client = llm or groq_service
    system_prompt = _load_prompt()

    profile_summary = json.dumps(resume_analysis.model_dump(exclude={"truncated", "truncation_notice"}), indent=2)
    user_prompt = (
        f"Generate exactly {count} interview questions.\n"
        f"Target role: {target_role}\n"
        f"Experience level: {experience_level}\n"
        f"Difficulty: {difficulty}\n\n"
        f"{wrap_untrusted_text('resume_profile', profile_summary)}"
    )

    raw_json = client.chat_json(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.3)
    raw_questions = raw_json.get("questions", [])

    questions: List[InterviewQuestion] = []
    seen_texts = set()
    for idx, item in enumerate(raw_questions, start=1):
        if not isinstance(item, dict):
            continue
        item_copy = dict(item)
        item_copy["question_id"] = f"q{len(questions) + 1}"
        if item_copy.get("difficulty") not in ("beginner", "intermediate", "advanced"):
            item_copy["difficulty"] = difficulty if difficulty in ("beginner", "intermediate", "advanced") else "intermediate"
        if item_copy.get("category") not in ("technical", "project", "behavioural", "problem_solving"):
            item_copy["category"] = "technical"
        validated = InterviewQuestion.model_validate(item_copy)
        norm = validated.question.strip().lower()
        if norm and norm not in seen_texts:
            seen_texts.add(norm)
            questions.append(validated)
        if len(questions) >= count:
            break

    if not questions:
        raise ValueError("No valid questions were generated.")
    return questions


def maybe_generate_follow_up(
    target_role: str,
    difficulty: str,
    current_question: InterviewQuestion,
    answer_text: str,
    asked_questions: List[str],
    llm: GroqService | None = None,
) -> Optional[InterviewQuestion]:
    """Optionally generate a single clarifying follow-up when an answer is brief or unclear."""
    if current_question.question_id.endswith("_followup"):
        return None
    words = [w for w in answer_text.split() if w.strip()]
    if len(words) >= 25:
        return None

    client = llm or groq_service
    system_prompt = _load_prompt()
    user_prompt = (
        f"Decide if a single brief follow-up question is needed to clarify the candidate's answer.\n"
        f"Target role: {target_role}\n"
        f"Difficulty: {difficulty}\n"
        f"Current question ({current_question.question_id}): {current_question.question}\n"
        f"{wrap_untrusted_text('last_answer', answer_text)}\n"
        f"{wrap_untrusted_text('previous_questions', json.dumps(asked_questions))}"
    )
    try:
        raw_json = client.chat_json(system_prompt=system_prompt, user_prompt=user_prompt, temperature=0.2)
    except Exception:
        return None

    if not raw_json.get("needs_follow_up") or not isinstance(raw_json.get("question"), dict):
        return None

    q_data = dict(raw_json["question"])
    q_data["question_id"] = f"{current_question.question_id}_followup"
    if q_data.get("difficulty") not in ("beginner", "intermediate", "advanced"):
        q_data["difficulty"] = current_question.difficulty
    if q_data.get("category") not in ("technical", "project", "behavioural", "problem_solving"):
        q_data["category"] = current_question.category

    follow_up = InterviewQuestion.model_validate(q_data)
    if follow_up.question.strip().lower() in {q.strip().lower() for q in asked_questions}:
        return None
    return follow_up
