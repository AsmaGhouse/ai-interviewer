"""Authentication routes: sign up, login, one-click demo access, and logout."""

import re
import uuid
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import (
    create_auth_token,
    decode_auth_token,
    hash_password,
    verify_password,
)
from app.models import get_db
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
AUTH_COOKIE_NAME = "ai_auth_token"


class SignUpRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("full_name", mode="before")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().lower()
        if not isinstance(v, str) or not _EMAIL_RE.match(v):
            raise ValueError("Please enter a valid email address.")
        return v


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


def _set_auth_cookie(response: Response, token: str) -> None:
    is_prod = get_settings().APP_ENV.lower() == "production"
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
        path="/",
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignUpRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Create a new user account and sign them in."""
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "EMAIL_ALREADY_EXISTS",
                "message": "An account with this email already exists. Please log in instead.",
            },
        )

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_auth_token(user.id, user.email, user.full_name, is_demo=False)
    _set_auth_cookie(response, token)
    logger.info("New user account created user_id=%s", user.id)
    return {
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "is_demo": False,
        }
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Verify email and password and sign the user in."""
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "INVALID_CREDENTIALS",
                "message": "Invalid email or password. Please check your credentials and try again.",
            },
        )

    token = create_auth_token(user.id, user.email, user.full_name, is_demo=False)
    _set_auth_cookie(response, token)
    logger.info("User logged in user_id=%s", user.id)
    return {
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "is_demo": False,
        }
    }


@router.post("/demo")
def demo_login(response: Response) -> dict:
    """One-click demo access so reviewers/HR can test the full app without signing up."""
    demo_id = f"demo-{uuid.uuid4().hex[:8]}"
    token = create_auth_token(demo_id, "demo@ai-interviewer.local", "Demo Reviewer", is_demo=True)
    _set_auth_cookie(response, token)
    return {
        "user": {
            "id": demo_id,
            "full_name": "Demo Reviewer",
            "email": "demo@ai-interviewer.local",
            "is_demo": True,
        }
    }


@router.post("/logout")
def logout(response: Response) -> dict:
    """Clear the authentication cookie."""
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    return {"logged_out": True}


@router.get("/me")
def get_current_user(
    ai_auth_token: Optional[str] = Cookie(default=None),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    """Return the currently authenticated user or demo session."""
    token = ai_auth_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    claims = decode_auth_token(token)
    if not claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "NOT_AUTHENTICATED", "message": "Please log in to continue."},
        )
    return {
        "user": {
            "id": claims.get("sub"),
            "full_name": claims.get("name"),
            "email": claims.get("email"),
            "is_demo": bool(claims.get("demo", False)),
        }
    }
