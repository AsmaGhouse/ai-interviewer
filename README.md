# AI Interviewer — Resume-Aware Text and Video Interview Platform

AI Interviewer is a Python/FastAPI web application that helps job candidates practise for interviews using their uploaded PDF resume and target role. It supports both a **Text Interview** chatbot powered by **Groq** and an optional **Live Avatar Video Interview** integrated with **Beyond Presence** and **LiveKit**, with automatic text-mode fallback.

> **Practice & Learning Disclaimer:** This application is an interview-practice and learning tool, not an automated hiring decision system. Scores and feedback must not be used to accept, reject, or rank candidates.

---

## Architecture

```mermaid
flowchart TD
    A[Candidate browser] --> B[Web UI]
    B --> C[FastAPI backend]
    C --> D[Session service]
    C --> E[Resume service]
    E --> F[PyMuPDF extraction]
    F --> G[Groq LLM service]
    D --> G
    G --> H[Question & evaluation engine]
    H --> I[(SQLite database)]
    B --> J{Interview mode}
    J --> K[Text chat]
    K --> C
    J --> L[LiveKit audio/video]
    L --> M[Beyond Presence avatar]
    L --> N[Speech-to-text]
    N --> C
    C --> O[Scorecard service]
    O --> G
    O --> I
    B --> P[Results screen]
```

---

## Setup & Installation

1. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your credentials:
   ```env
   APP_ENV=development
   APP_SECRET_KEY=replace_with_a_strong_random_secret
   DATABASE_URL=sqlite:///./ai_interviewer.db
   UPLOAD_DIR=./uploads
   MAX_UPLOAD_MB=5
   INTERVIEW_QUESTION_COUNT=8
   RETENTION_HOURS=24

   GROQ_API_KEY=your_groq_api_key
   GROQ_MODEL=llama-3.3-70b-versatile

   # Optional for Video Avatar mode
   BEYOND_PRESENCE_API_KEY=
   BEYOND_PRESENCE_AVATAR_ID=
   LIVEKIT_URL=
   LIVEKIT_API_KEY=
   LIVEKIT_API_SECRET=
   ```

3. **Run the application:**
   ```bash
   uvicorn app.main:app --reload
   .venv\Scripts\python.exe -m uvicorn app.main:app --reload
  
   .venv\Scripts\python.exe -m pytest -v
   ```
   Open `http://127.0.0.1:8000` in your browser, or view interactive API docs at `http://127.0.0.1:8000/docs`.

---

## Running Tests

```bash
pytest -v
```

---

## API Overview (`/api/v1`)

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/sessions` | Create candidate session (returns `session_token`) |
| `GET` | `/api/v1/sessions/{session_id}` | Retrieve session status and details |
| `PATCH` | `/api/v1/sessions/{session_id}` | Update/confirm target role, experience, difficulty |
| `DELETE` | `/api/v1/sessions/{session_id}` | Delete session and all associated data |
| `POST` | `/api/v1/sessions/{session_id}/resume` | Upload & extract PDF resume (`multipart/form-data`) |
| `POST` | `/api/v1/sessions/{session_id}/resume/analyse` | Analyse resume with Groq |
| `GET` | `/api/v1/sessions/{session_id}/resume` | Get extracted resume profile |
| `POST` | `/api/v1/sessions/{session_id}/interview/start` | Start text or video interview |
| `POST` | `/api/v1/sessions/{session_id}/interview/answer` | Submit answer or skip question |
| `GET` | `/api/v1/sessions/{session_id}/interview/transcript` | Retrieve interview transcript |
| `POST` | `/api/v1/sessions/{session_id}/interview/end` | End interview early |
| `POST` | `/api/v1/sessions/{session_id}/evaluate` | Generate weighted scorecard |
| `GET` | `/api/v1/sessions/{session_id}/result` | Retrieve saved scorecard |
| `POST` | `/api/v1/sessions/{session_id}/video/session` | Initialise Beyond Presence + LiveKit session |

All `/api/v1/sessions/{session_id}*` endpoints require the `X-Session-Token` header returned when creating the session.

---

## Demo Steps

1. Enter a candidate name (e.g., `Alex Sharma`), target role (`Python Developer`), experience level, and difficulty.
2. Upload a text-readable PDF resume (<= 5 MB).
3. Review the extracted skills, experience, projects, and suggested topics; confirm or update the target role.
4. Choose **Text Interview** (or **Video Avatar Interview** if Beyond Presence & LiveKit keys are configured; otherwise it falls back cleanly to Text mode).
5. Answer each question one at a time, skip if needed, or end early.
6. View the weighted scorecard (Technical correctness 35%, Role relevance 20%, Problem-solving 15%, Communication clarity 15%, Resume alignment 15%), sample improved answer, and retry or delete the session.

---

## Known Limitations (MVP)

- **No OCR:** Scanned or image-only PDFs are rejected with a clear message; upload a text-readable PDF.
- **Provider Quotas:** Groq and Beyond Presence free-tier limits and model availability depend on your account/plan.
- **English Only:** Prompts and UI are designed for English mock interviews in this MVP.
