"""Security helpers: session ownership tokens, filename sanitization, rate limiting."""

import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Deque, Dict, Optional

import jwt
from fastapi import HTTPException, status

from app.core.config import get_settings

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def create_session_token(session_id: str) -> str:
    """Create a deterministic HMAC-SHA256 ownership token for a session ID."""
    secret = get_settings().APP_SECRET_KEY.encode("utf-8")
    return hmac.new(secret, session_id.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash."""
    if "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_auth_token(user_id: str, email: str, full_name: str, is_demo: bool = False) -> str:
    """Create a signed JWT auth token for user login or demo access."""
    now = int(time.time())
    payload = {
        "sub": user_id,
        "email": email,
        "name": full_name,
        "demo": is_demo,
        "iat": now,
        "exp": now + 60 * 60 * 24 * 7,
    }
    return jwt.encode(payload, get_settings().APP_SECRET_KEY, algorithm="HS256")


def decode_auth_token(token: Optional[str]) -> Optional[dict]:
    """Decode and verify a signed JWT auth token, returning None if invalid."""
    if not token:
        return None
    try:
        return jwt.decode(token, get_settings().APP_SECRET_KEY, algorithms=["HS256"])
    except Exception:
        return None


def verify_session_token(session_id: str, token: str | None) -> bool:
    """Verify the ownership token for a given session ID."""
    if not token:
        return False
    expected = create_session_token(session_id)
    return hmac.compare_digest(expected, token)


def sanitize_filename(filename: str | None) -> str:
    """Return a safe display filename without directory traversal."""
    if not filename:
        return "resume.pdf"
    base = Path(filename).name.strip()
    cleaned = _SAFE_FILENAME_RE.sub("_", base)
    return cleaned[:120] or "resume.pdf"


def wrap_untrusted_text(label: str, text: str) -> str:
    """Wrap candidate-supplied text in explicit delimiters so prompts treat it as data."""
    safe_text = text.replace("```", "'''")
    return f"<{label}>\n{safe_text}\n</{label}>"


class RateLimiter:
    """Simple in-memory sliding-window rate limiter keyed by client/session."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        """Raise 429 if the caller exceeded the allowed request rate."""
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Too many requests. Please wait a moment and try again.",
                },
            )
        bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded rate-limit buckets (useful for tests)."""
        self._hits.clear()


rate_limiter = RateLimiter(
    max_requests=get_settings().RATE_LIMIT_REQUESTS,
    window_seconds=get_settings().RATE_LIMIT_WINDOW_SECONDS,
)
