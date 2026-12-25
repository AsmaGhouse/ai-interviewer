"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_ENV_FILE = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Central configuration for the AI Interviewer application."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_SECRET_KEY: str = "change_me"
    DATABASE_URL: str = "sqlite:///./ai_interviewer.db"
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_MB: int = 5
    INTERVIEW_QUESTION_COUNT: int = 8
    RETENTION_HOURS: int = 24

    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_TIMEOUT_SECONDS: float = 30.0
    GROQ_MAX_RETRIES: int = 2
    MAX_RESUME_CHARS: int = 12000

    BEYOND_PRESENCE_API_KEY: str = ""
    BEYOND_PRESENCE_AVATAR_ID: str = ""
    BEYOND_PRESENCE_API_URL: str = "https://api.bey.dev/v1"

    LIVEKIT_URL: str = ""
    LIVEKIT_API_KEY: str = ""
    LIVEKIT_API_SECRET: str = ""

    STT_PROVIDER: str = ""
    STT_API_KEY: str = ""
    TTS_PROVIDER: str = ""
    TTS_API_KEY: str = ""

    RATE_LIMIT_REQUESTS: int = 60
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    ALLOWED_ORIGINS: str = "http://127.0.0.1:8000,http://localhost:8000"

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return max(1, self.MAX_UPLOAD_MB) * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def groq_configured(self) -> bool:
        return bool(self.GROQ_API_KEY.strip())

    @property
    def video_configured(self) -> bool:
        return bool(self.BEYOND_PRESENCE_API_KEY.strip())


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
