"""API and end-to-end workflow tests with mocked Groq and Beyond Presence providers."""

from unittest.mock import patch

from tests.conftest import make_pdf_bytes


def _mock_groq_router(system_prompt: str, user_prompt: str, temperature: float = 0.2):
    """Deterministic mock for GroqService.chat_json based on prompt content."""
    if "resume information extractor" in system_prompt:
        return {
            "summary": "Python developer with FastAPI and SQL experience.",
            "skills": ["Python", "FastAPI", "SQLite"],
            "experience": [
                {
                    "title": "Backend Intern",
                    "organisation": "Acme Labs",
                    "duration": "6 months",
                    "evidence": "Built REST APIs with FastAPI.",
                }
            ],
            "projects": [
                {
                    "name": "Task Tracker",
                    "description": "REST API with SQLite.",
                    "technologies": ["Python", "FastAPI"],
                }
            ],
            "education": ["B.Sc. Computer Science"],
            "unclear_or_missing": [],
            "recommended_topics": ["FastAPI", "SQL indexing"],
        }
    if "mock interviewer" in system_prompt:
        if "Decide if a single brief follow-up" in user_prompt:
            return {"needs_follow_up": False, "question": None}
        return {
            "questions": [
                {
                    "question_id": "q1",
                    "question": "Explain how FastAPI validates request payloads using Pydantic.",
                    "category": "technical",
                    "difficulty": "intermediate",
                    "reason": "Relevant to Python Developer role and resume.",
                },
                {
                    "question_id": "q2",
                    "question": "Tell me about your Task Tracker project and a challenge you solved.",
                    "category": "project",
                    "difficulty": "intermediate",
                    "reason": "Grounded in resume project.",
                },
            ]
        }
    if "objective interview practice evaluator" in system_prompt:
        return {
            "question_id": "q1",
            "score": 8.0,
            "max_score": 10.0,
            "technical_correctness": 85.0,
            "role_relevance": 80.0,
            "problem_solving": 75.0,
            "communication_clarity": 85.0,
            "resume_alignment": 80.0,
            "evidence": ["Mentioned Pydantic BaseModel validation."],
            "strengths": ["Clear explanation of schema validation."],
            "improvements": ["Add an example of custom field validators."],
            "not_enough_evidence": False,
        }
    if "interview coach" in system_prompt:
        return {
            "sample_answer": "FastAPI uses Pydantic models to parse and validate JSON bodies automatically.",
            "why_it_works": "Concise and technically accurate.",
        }
    return {}


def test_health_and_ui(client):
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert "groq_configured" in health
    assert "video_configured" in health
    home = client.get("/")
    assert home.status_code == 200
    assert "AI Interviewer" in home.text
    assert "Practice Smarter." in home.text
    assert "/interview" in home.text


def test_session_auth_and_validation(client):
    bad = client.post("/api/v1/sessions", json={"candidate_name": "A", "target_role": "Dev"})
    assert bad.status_code == 422

    created = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "Python Developer"},
    )
    assert created.status_code == 201
    data = created.json()
    sid = data["session_id"]
    token = data["session_token"]

    # Missing token rejected
    unauth = client.get(f"/api/v1/sessions/{sid}")
    assert unauth.status_code == 403

    # Valid token succeeds
    auth = client.get(f"/api/v1/sessions/{sid}", headers={"X-Session-Token": token})
    assert auth.status_code == 200
    assert auth.json()["candidate_name"] == "Alex"


def test_end_to_end_text_interview_workflow(client):
    # 1. Create session
    res = client.post(
        "/api/v1/sessions",
        json={
            "candidate_name": "Alex Sharma",
            "target_role": "Python Developer",
            "experience_level": "0-2 years",
            "difficulty": "intermediate",
        },
    )
    assert res.status_code == 201
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    # 2. Reject invalid file
    bad_upload = client.post(
        f"/api/v1/sessions/{sid}/resume",
        headers=headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_upload.status_code == 400
    assert bad_upload.json()["error"]["code"] == "INVALID_FILE_TYPE"

    # 3. Upload valid PDF
    pdf_bytes = make_pdf_bytes(
        "Alex Sharma - Python Developer. Skills: Python, FastAPI, SQLite. "
        "Built Task Tracker REST API using FastAPI and SQLAlchemy."
    )
    up = client.post(
        f"/api/v1/sessions/{sid}/resume",
        headers=headers,
        files={"file": ("alex.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 200
    assert up.json()["status"] == "resume_uploaded"

    with patch("app.services.groq_service.GroqService.chat_json", side_effect=_mock_groq_router):
        # 4. Analyse resume
        analysed = client.post(f"/api/v1/sessions/{sid}/resume/analyse", headers=headers)
        assert analysed.status_code == 200
        assert "Python" in analysed.json()["analysis"]["skills"]

        # 5. Start text interview
        started = client.post(
            f"/api/v1/sessions/{sid}/interview/start",
            headers=headers,
            json={"mode": "text", "consent_given": True},
        )
        assert started.status_code == 200
        q1_id = started.json()["current_question"]["question_id"]

        # Empty answer rejected
        empty_ans = client.post(
            f"/api/v1/sessions/{sid}/interview/answer",
            headers=headers,
            json={"question_id": q1_id, "answer_text": "   ", "skipped": False},
        )
        assert empty_ans.status_code == 400

        # Submit q1 answer
        ans1 = client.post(
            f"/api/v1/sessions/{sid}/interview/answer",
            headers=headers,
            json={
                "question_id": q1_id,
                "answer_text": "FastAPI uses Pydantic BaseModel schemas to validate incoming JSON payloads and types.",
                "skipped": False,
            },
        )
        assert ans1.status_code == 200
        assert ans1.json()["is_complete"] is False
        q2_id = ans1.json()["next_question"]["question_id"]

        # Duplicate q1 answer is idempotent (does not advance or fail)
        dup = client.post(
            f"/api/v1/sessions/{sid}/interview/answer",
            headers=headers,
            json={"question_id": q1_id, "answer_text": "duplicate", "skipped": False},
        )
        assert dup.status_code == 200

        # Skip q2
        ans2 = client.post(
            f"/api/v1/sessions/{sid}/interview/answer",
            headers=headers,
            json={"question_id": q2_id, "answer_text": "", "skipped": True},
        )
        assert ans2.status_code == 200
        assert ans2.json()["is_complete"] is True

        # 6. Check transcript
        transcript = client.get(f"/api/v1/sessions/{sid}/interview/transcript", headers=headers)
        assert transcript.status_code == 200
        assert len(transcript.json()["messages"]) >= 4

        # 7. Generate and retrieve scorecard
        evaluated = client.post(f"/api/v1/sessions/{sid}/evaluate", headers=headers)
        assert evaluated.status_code == 200
        sc = evaluated.json()
        assert sc["overall_score"] > 0
        assert sc["question_feedback"][1]["skipped"] is True
        assert sc["question_feedback"][1]["score"] == 0.0

        fetched = client.get(f"/api/v1/sessions/{sid}/result", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["overall_score"] == sc["overall_score"]

    # 8. Delete session
    deleted = client.delete(f"/api/v1/sessions/{sid}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/sessions/{sid}", headers=headers).status_code == 404


def test_video_session_fallback_when_unconfigured(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("BEYOND_PRESENCE_API_KEY", "")
    monkeypatch.setenv("LIVEKIT_URL", "")
    get_settings.cache_clear()

    res = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "Data Analyst"},
    )
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    vid = client.post(
        f"/api/v1/sessions/{sid}/video/session",
        headers=headers,
        json={"consent_given": True},
    )
    get_settings.cache_clear()
    assert vid.status_code == 200
    assert vid.json()["available"] is False
    assert vid.json()["fallback_mode"] == "text"

    # Verify video mode interview start is preserved and /interview HTML includes video panel
    workspace = client.get("/interview")
    assert workspace.status_code == 200
    assert 'id="videoPanel"' in workspace.text
    assert 'id="avatarEmbedFrame"' in workspace.text
    assert 'id="logoutBtn"' in workspace.text
    assert 'id="userPill"' in workspace.text
    assert 'id="confirmModal"' in workspace.text
    assert "/static/css/theme.css?v=37" in workspace.text
    assert "/static/js/app.js?v=37" in workspace.text


def test_voice_transcription_endpoint(client):
    res = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "Python Developer"},
    )
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    with patch("app.services.groq_service.GroqService.transcribe_audio", return_value="Hello world"):
        tr = client.post(
            f"/api/v1/sessions/{sid}/interview/transcribe",
            headers=headers,
            files={"file": ("answer.webm", b"webm-audio-bytes", "audio/webm")},
        )
    assert tr.status_code == 200
    assert tr.json()["text"] == "Hello world"


def test_video_session_with_mocked_beyond_presence_and_livekit(client, monkeypatch):
    from unittest.mock import MagicMock
    from app.core.config import get_settings

    monkeypatch.setenv("BEYOND_PRESENCE_API_KEY", "test-bey-key")
    monkeypatch.setenv("BEYOND_PRESENCE_AVATAR_ID", "")
    monkeypatch.setenv("LIVEKIT_URL", "wss://test.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "lk_key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "lk_secret_1234567890")
    get_settings.cache_clear()

    res = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "Python Developer"},
    )
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    mock_get_resp = MagicMock(status_code=200)
    mock_get_resp.json.return_value = {"data": [{"id": "avatar-123", "name": "Demo Avatar"}]}

    mock_post_resp = MagicMock(status_code=201)
    mock_post_resp.json.return_value = {"id": "bey-sess-999"}

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = mock_get_resp
    mock_client.post.return_value = mock_post_resp

    with patch("app.services.avatar_service.httpx.Client", return_value=mock_client):
        vid = client.post(
            f"/api/v1/sessions/{sid}/video/session",
            headers=headers,
            json={"consent_given": True},
        )

    get_settings.cache_clear()
    assert vid.status_code == 200
    body = vid.json()
    assert body["available"] is True
    assert body["avatar_id"] == "avatar-123"
    assert body["beyond_presence_session_id"] == "bey-sess-999"
    assert body["livekit_url"] == "wss://test.livekit.cloud"
    assert body["livekit_token"]


def test_video_session_quota_exhausted_fallback(client, monkeypatch):
    from unittest.mock import MagicMock
    from app.core.config import get_settings

    monkeypatch.setenv("BEYOND_PRESENCE_API_KEY", "test-bey-key")
    monkeypatch.setenv("BEYOND_PRESENCE_AVATAR_ID", "avatar-123")
    monkeypatch.setenv("LIVEKIT_URL", "wss://test.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "lk_key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "lk_secret_1234567890")
    get_settings.cache_clear()

    res = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "Python Developer"},
    )
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    mock_post_resp = MagicMock(status_code=429)
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.return_value = mock_post_resp

    with patch("app.services.avatar_service.httpx.Client", return_value=mock_client):
        vid = client.post(
            f"/api/v1/sessions/{sid}/video/session",
            headers=headers,
            json={"consent_given": True},
        )

    get_settings.cache_clear()
    assert vid.status_code == 200
    assert vid.json()["available"] is False
    assert vid.json()["fallback_mode"] == "text"


def test_auth_signup_login_and_demo_flow(client):
    assert client.get("/login").status_code == 200
    assert client.get("/signup").status_code == 200

    # Sign up
    su = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Alex Sharma",
            "email": "alex@example.com",
            "password": "securePassword123",
        },
    )
    assert su.status_code == 201
    assert su.json()["user"]["email"] == "alex@example.com"

    # Duplicate email rejected
    dup = client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Alex Sharma",
            "email": "alex@example.com",
            "password": "anotherPassword",
        },
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alex@example.com", "password": "wrongPassword"},
    )
    assert bad_login.status_code == 401

    # Correct email + password succeeds
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alex@example.com", "password": "securePassword123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["full_name"] == "Alex Sharma"

    # One-click Try Demo
    demo = client.post("/api/v1/auth/demo")
    assert demo.status_code == 200
    assert demo.json()["user"]["is_demo"] is True

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["is_demo"] is True

    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200


def test_beyond_presence_verify_and_managed_livekit_rooms(client, monkeypatch):
    from unittest.mock import MagicMock
    from app.core.config import get_settings

    monkeypatch.setenv("BEYOND_PRESENCE_API_KEY", "test-bey-key")
    monkeypatch.setenv("LIVEKIT_URL", "")
    get_settings.cache_clear()

    verify_resp = MagicMock(status_code=200)
    av_resp = MagicMock(status_code=200)
    av_resp.json.return_value = {"data": [{"id": "av-1", "name": "Studio Avatar"}]}
    ag_resp = MagicMock(status_code=200)
    ag_resp.json.return_value = {"data": [{"id": "ag-1"}]}
    room_resp = MagicMock(status_code=201)
    room_resp.json.return_value = {
        "id": "room-1",
        "room_name": "bey-room-1",
        "livekit_url": "wss://bey.livekit.cloud",
        "livekit_token": "tok-abc",
    }

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.side_effect = [verify_resp, av_resp, av_resp, ag_resp]
    mock_client.post.return_value = room_resp

    with patch("app.services.avatar_service.httpx.Client", return_value=mock_client):
        ver = client.get("/api/v1/video/verify")
        assert ver.status_code == 200
        assert ver.json()["valid"] is True
        assert ver.json()["avatars"][0]["id"] == "av-1"

        res = client.post(
            "/api/v1/sessions",
            json={"candidate_name": "Alex", "target_role": "Python Developer"},
        )
        sid = res.json()["session_id"]
        headers = {"X-Session-Token": res.json()["session_token"]}

        vid = client.post(
            f"/api/v1/sessions/{sid}/video/session",
            headers=headers,
            json={"consent_given": True},
        )
        assert vid.status_code == 200
        assert vid.json()["available"] is True
        assert vid.json()["livekit_url"] == "wss://bey.livekit.cloud"
        assert vid.json()["livekit_token"] == "tok-abc"

    get_settings.cache_clear()


def test_security_headers_patch_end_early_and_retention(client, db_session):
    from datetime import datetime, timedelta, timezone
    from app.models.session import InterviewSession
    from app.services.interview_service import cleanup_expired_sessions

    resp = client.get("/health")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"

    # Create session, update role via PATCH, upload & end early
    created = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Sam", "target_role": "Backend Dev"},
    )
    sid = created.json()["session_id"]
    headers = {"X-Session-Token": created.json()["session_token"]}

    patched = client.patch(
        f"/api/v1/sessions/{sid}",
        headers=headers,
        json={"target_role": "FastAPI Engineer"},
    )
    assert patched.status_code == 200
    assert patched.json()["target_role"] == "FastAPI Engineer"

    pdf_bytes = make_pdf_bytes("Sam - FastAPI Engineer. Built Python APIs and SQLite schemas.")
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/resume",
            headers=headers,
            files={"file": ("sam.pdf", pdf_bytes, "application/pdf")},
        ).status_code
        == 200
    )

    with patch("app.services.groq_service.GroqService.chat_json", side_effect=_mock_groq_router):
        assert client.post(f"/api/v1/sessions/{sid}/resume/analyse", headers=headers).status_code == 200
        assert (
            client.post(
                f"/api/v1/sessions/{sid}/interview/start",
                headers=headers,
                json={"mode": "text", "consent_given": True},
            ).status_code
            == 200
        )
        ended = client.post(f"/api/v1/sessions/{sid}/interview/end", headers=headers)
        assert ended.status_code == 200
        assert ended.json()["status"] == "completed"

        evaluated = client.post(f"/api/v1/sessions/{sid}/evaluate", headers=headers)
        assert evaluated.status_code == 200
        # All questions unanswered -> overall score 0.0 and Not enough evidence
        assert evaluated.json()["overall_score"] == 0.0
        assert evaluated.json()["dimensions"][0]["not_enough_evidence"] is True

    # Retention cleanup removes expired sessions
    sess_obj = db_session.query(InterviewSession).filter(InterviewSession.id == sid).first()
    sess_obj.created_at = datetime.now(timezone.utc) - timedelta(hours=48)
    db_session.commit()
    assert cleanup_expired_sessions(db_session, retention_hours=24) == 1
    assert db_session.query(InterviewSession).filter(InterviewSession.id == sid).first() is None


def test_video_scorecard_uses_beyond_presence_transcript(client):
    res = client.post(
        "/api/v1/sessions",
        json={"candidate_name": "Alex", "target_role": "React Developer"},
    )
    sid = res.json()["session_id"]
    headers = {"X-Session-Token": res.json()["session_token"]}

    pdf_bytes = make_pdf_bytes("Alex - React Developer. Built SPA apps with React Hooks and Context.")
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/resume",
            headers=headers,
            files={"file": ("alex.pdf", pdf_bytes, "application/pdf")},
        ).status_code
        == 200
    )

    bey_qa = [
        (
            "Tell me about a challenging React bug you fixed.",
            "I debugged a stale closure in useEffect by adding the missing dependency and cleanup function.",
        )
    ]

    with (
        patch("app.services.groq_service.GroqService.chat_json", side_effect=_mock_groq_router),
        patch("app.services.scoring_service.fetch_latest_beyond_presence_qa", return_value=bey_qa),
    ):
        assert client.post(f"/api/v1/sessions/{sid}/resume/analyse", headers=headers).status_code == 200
        assert (
            client.post(
                f"/api/v1/sessions/{sid}/interview/start",
                headers=headers,
                json={"mode": "video", "consent_given": True},
            ).status_code
            == 200
        )
        assert client.post(f"/api/v1/sessions/{sid}/interview/end", headers=headers).status_code == 200
        evaluated = client.post(f"/api/v1/sessions/{sid}/evaluate", headers=headers)
        assert evaluated.status_code == 200
        sc = evaluated.json()
        assert sc["overall_score"] > 0
        assert sc["question_feedback"][0]["question"] == "Tell me about a challenging React bug you fixed."
        assert sc["question_feedback"][0]["skipped"] is False
