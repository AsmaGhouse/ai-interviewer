"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import auth, interviews, results, resumes, sessions
from app.core.config import get_settings
from app.core.logging import logger
from app.models import SessionLocal, init_db
from app.services.groq_service import GroqServiceError
from app.services.interview_service import cleanup_expired_sessions
from app.services.pdf_service import PDFValidationError

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
TEMPLATES_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database, run retention cleanup, and check production config."""
    settings = get_settings()
    _ = settings.upload_path
    init_db()
    if settings.APP_ENV.lower() == "production" and settings.APP_SECRET_KEY == "change_me":
        logger.warning("APP_SECRET_KEY is using the default placeholder in production mode")
    db = SessionLocal()
    try:
        removed = cleanup_expired_sessions(db)
        if removed:
            logger.info("Cleaned up %d expired interview session(s)", removed)
    finally:
        db.close()
    logger.info("AI Interviewer started env=%s", settings.APP_ENV)
    yield


app = FastAPI(
    title="AI Interviewer",
    description="Resume-aware text and video mock interview platform.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Attach standard security headers to all HTTP responses."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = 'camera=(self "https://bey.chat"), microphone=(self "https://bey.chat")'
    return response

# Mount only frontend static assets; NEVER mount uploads/
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@app.exception_handler(PDFValidationError)
async def pdf_error_handler(request: Request, exc: PDFValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(GroqServiceError)
async def groq_error_handler(request: Request, exc: GroqServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
        payload = {"error": exc.detail}
    else:
        payload = {"error": {"code": "HTTP_ERROR", "message": str(exc.detail)}}
    return JSONResponse(status_code=exc.status_code, content=payload)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Please check your input fields and try again.",
                "details": exc.errors(),
            }
        },
    )


# Register API v1 routes
app.include_router(auth.router, prefix="/api/v1")
app.include_router(sessions.router, prefix="/api/v1")
app.include_router(resumes.router, prefix="/api/v1")
app.include_router(interviews.router, prefix="/api/v1")
app.include_router(interviews.video_router, prefix="/api/v1")
app.include_router(results.router, prefix="/api/v1")


@app.get("/health", tags=["health"])
def health_check() -> dict:
    """Simple health check endpoint reporting non-sensitive configuration status."""
    settings = get_settings()
    return {
        "status": "ok",
        "groq_configured": settings.groq_configured,
        "video_configured": settings.video_configured,
    }


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def landing(request: Request) -> HTMLResponse:
    """Serve the SaaS landing page."""
    return templates.TemplateResponse(request, "landing.html")


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_page(request: Request) -> HTMLResponse:
    """Serve the login page."""
    return templates.TemplateResponse(request, "login.html")


@app.get("/signup", response_class=HTMLResponse, include_in_schema=False)
async def signup_page(request: Request) -> HTMLResponse:
    """Serve the sign up page."""
    return templates.TemplateResponse(request, "signup.html")


@app.get("/interview", response_class=HTMLResponse, include_in_schema=False)
@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
async def interview_app(request: Request) -> HTMLResponse:
    """Serve the interactive 6-step interview workspace."""
    return templates.TemplateResponse(request, "index.html")
