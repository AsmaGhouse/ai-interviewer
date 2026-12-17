"""Resume analysis service using Groq and Pydantic validation."""

from pathlib import Path

from app.core.security import wrap_untrusted_text
from app.schemas.resume import ResumeAnalysis
from app.services.groq_service import GroqService, groq_service

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "resume_analysis.txt"


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def analyse_resume_text(
    resume_text: str,
    target_role: str,
    truncated: bool = False,
    truncation_notice: str | None = None,
    llm: GroqService | None = None,
) -> ResumeAnalysis:
    """Send extracted resume text and target role to Groq and validate structured JSON."""
    client = llm or groq_service
    system_prompt = _load_prompt()
    user_prompt = (
        f"{wrap_untrusted_text('target_role', target_role)}\n\n"
        f"{wrap_untrusted_text('resume_text', resume_text)}"
    )
    raw_json = client.chat_json(system_prompt=system_prompt, user_prompt=user_prompt)
    analysis = ResumeAnalysis.model_validate(raw_json)
    analysis.truncated = truncated
    analysis.truncation_notice = truncation_notice
    return analysis
