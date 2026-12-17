"""Groq LLM client wrapper with retries, timeouts, and JSON repair."""

import json
import re
import time
from typing import Any, Dict, Optional

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    Groq,
    RateLimitError,
)

from app.core.config import get_settings
from app.core.logging import logger


class GroqServiceError(Exception):
    """Base error raised by the Groq service."""

    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _extract_json_object(raw: str) -> Dict[str, Any]:
    """Parse JSON from a model response, stripping markdown fences if present."""
    text = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Fallback: locate outermost braces
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            parsed = json.loads(text[start : end + 1])
        else:
            raise
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object from LLM")
    return parsed


class GroqService:
    """Thin, resilient wrapper around the official Groq Python SDK."""

    @property
    def _settings(self):
        return get_settings()

    def is_configured(self) -> bool:
        return self._settings.groq_configured

    def _get_client(self) -> Groq:
        if not self._settings.GROQ_API_KEY:
            raise GroqServiceError(
                "GROQ_NOT_CONFIGURED",
                "GROQ_API_KEY is not configured on the server.",
                status_code=503,
            )
        return Groq(
            api_key=self._settings.GROQ_API_KEY.strip(),
            timeout=self._settings.GROQ_TIMEOUT_SECONDS,
        )

    @staticmethod
    def _pick_fallback_model(client: Groq, failed_model: str) -> Optional[str]:
        """Query Groq /models to find an enabled chat model if the configured one is 404."""
        try:
            models_resp = client.models.list()
            ids = [
                m.id
                for m in getattr(models_resp, "data", [])
                if getattr(m, "id", None)
                and m.id != failed_model
                and not any(
                    skip in m.id.lower()
                    for skip in ("whisper", "tts", "guard", "safeguard", "prompt-guard", "orpheus")
                )
            ]
            if not ids:
                return None
            preferred = [
                "llama-3.3-70b-versatile",
                "llama-3.1-8b-instant",
                "openai/gpt-oss-120b",
                "openai/gpt-oss-20b",
                "qwen/qwen3-32b",
                "mixtral-8x7b-32768",
                "gemma2-9b-it",
            ]
            for cand in preferred:
                if cand in ids:
                    return cand
            return ids[0]
        except Exception:
            return None

    def _call_completion(
        self,
        client: Groq,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> str:
        model = (self._settings.GROQ_MODEL or "llama-3.1-8b-instant").strip()
        max_retries = max(0, self._settings.GROQ_MAX_RETRIES)
        backoff = 1.0
        use_json_mode = True
        tried_fallback_model = False

        for attempt in range(max_retries + 2):
            try:
                kwargs: Dict[str, Any] = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": temperature,
                }
                if use_json_mode:
                    kwargs["response_format"] = {"type": "json_object"}

                response = client.chat.completions.create(**kwargs)
                req_id = getattr(response, "id", "unknown")
                logger.info("Groq request completed request_id=%s model=%s", req_id, model)
                content = response.choices[0].message.content or ""
                return content
            except AuthenticationError as exc:
                logger.error("Groq authentication failed")
                raise GroqServiceError(
                    "GROQ_AUTH_ERROR",
                    "Groq authentication failed. Please verify GROQ_API_KEY in .env.",
                    status_code=502,
                ) from exc
            except RateLimitError as exc:
                logger.warning("Groq rate limit hit attempt=%d", attempt + 1)
                if attempt >= max_retries:
                    raise GroqServiceError(
                        "GROQ_RATE_LIMIT",
                        "The AI service is temporarily rate-limited. Your progress is saved; please retry shortly.",
                        status_code=503,
                    ) from exc
            except (APITimeoutError, APIConnectionError) as exc:
                logger.warning("Groq transient network/timeout error attempt=%d", attempt + 1)
                if attempt >= max_retries:
                    raise GroqServiceError(
                        "GROQ_TIMEOUT",
                        "The AI service timed out. Your progress is saved; please retry.",
                        status_code=504,
                    ) from exc
            except APIStatusError as exc:
                status = getattr(exc, "status_code", 502)
                body = getattr(exc, "body", None)
                err_msg = ""
                if isinstance(body, dict):
                    err_info = body.get("error") if isinstance(body.get("error"), dict) else body
                    err_msg = str(err_info.get("message") or "")
                logger.warning(
                    "Groq API status error status=%s attempt=%d detail=%s",
                    status,
                    attempt + 1,
                    err_msg[:200],
                )
                # If json_object mode triggered a 400 (e.g. json_validate_failed), retry once without it
                if status == 400 and use_json_mode:
                    use_json_mode = False
                    continue

                if status in (401, 403):
                    raise GroqServiceError(
                        "GROQ_AUTH_ERROR",
                        "Groq authentication failed. Please verify GROQ_API_KEY in .env.",
                        status_code=502,
                    ) from exc
                if status == 404:
                    if not tried_fallback_model:
                        fallback = self._pick_fallback_model(client, model)
                        if fallback:
                            logger.info(
                                "Switching from unavailable Groq model=%s to enabled model=%s",
                                model,
                                fallback,
                            )
                            model = fallback
                            tried_fallback_model = True
                            continue
                    raise GroqServiceError(
                        "GROQ_MODEL_NOT_FOUND",
                        f"Groq model '{model}' was not found or is not enabled for your key.",
                        status_code=502,
                    ) from exc
                if status == 413:
                    raise GroqServiceError(
                        "GROQ_PAYLOAD_TOO_LARGE",
                        "The resume text is too large for the selected Groq model's token limit.",
                        status_code=413,
                    ) from exc
                if status in (400, 422) or attempt >= max_retries:
                    detail = f" ({err_msg})" if err_msg else ""
                    raise GroqServiceError(
                        "GROQ_PROVIDER_ERROR",
                        f"The AI service returned an error{detail}. Please try again.",
                        status_code=502,
                    ) from exc

            time.sleep(backoff)
            backoff *= 2.0

        raise GroqServiceError(
            "GROQ_UNAVAILABLE",
            "The AI service is currently unavailable.",
            status_code=503,
        )

    def transcribe_audio(self, audio_bytes: bytes, filename: str = "answer.webm") -> str:
        """Transcribe spoken candidate audio using Groq Whisper."""
        if not audio_bytes:
            raise GroqServiceError(
                "EMPTY_AUDIO",
                "No audio was recorded. Please speak into your microphone and try again.",
                status_code=400,
            )
        client = self._get_client()
        for whisper_model in ("whisper-large-v3-turbo", "whisper-large-v3"):
            try:
                resp = client.audio.transcriptions.create(
                    file=(filename, audio_bytes),
                    model=whisper_model,
                    language="en",
                )
                text = getattr(resp, "text", "") or ""
                return text.strip()
            except APIStatusError as exc:
                status = getattr(exc, "status_code", 502)
                if status == 404 and whisper_model == "whisper-large-v3-turbo":
                    continue
                logger.warning("Groq Whisper error status=%s", status)
                raise GroqServiceError(
                    "GROQ_STT_ERROR",
                    "Could not transcribe audio. Please try speaking again or type your answer.",
                    status_code=502,
                ) from exc
            except Exception as exc:
                logger.warning("Groq Whisper unexpected error: %s", type(exc).__name__)
                raise GroqServiceError(
                    "GROQ_STT_ERROR",
                    "Could not transcribe audio. Please try speaking again or type your answer.",
                    status_code=502,
                ) from exc
        return ""

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        """Request a JSON object from Groq, retrying once with a repair prompt if malformed."""
        client = self._get_client()
        raw = self._call_completion(client, system_prompt, user_prompt, temperature=temperature)
        try:
            return _extract_json_object(raw)
        except Exception:
            logger.warning("Groq returned malformed JSON; attempting single repair call")
            repair_prompt = (
                "Your previous response was not valid JSON. "
                "Return ONLY a valid JSON object matching the requested schema, with no extra text.\n\n"
                f"Previous output:\n{raw[:2000]}"
            )
            repaired_raw = self._call_completion(
                client, system_prompt, repair_prompt, temperature=0.0
            )
            try:
                return _extract_json_object(repaired_raw)
            except Exception as exc:
                logger.error("Groq JSON repair failed")
                raise GroqServiceError(
                    "GROQ_MALFORMED_RESPONSE",
                    "The AI returned an unexpected format. Please retry.",
                    status_code=502,
                ) from exc


groq_service = GroqService()
