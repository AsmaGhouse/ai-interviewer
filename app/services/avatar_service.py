"""Beyond Presence avatar & LiveKit video session integration with text fallback."""

import time
import uuid
from typing import List, Optional, Tuple

import httpx
import jwt

from app.core.config import get_settings
from app.core.logging import logger
from app.schemas.interview import VideoSessionResponse


def _create_livekit_token(
    api_key: str,
    api_secret: str,
    room_name: str,
    identity: str,
    ttl_seconds: int = 3600,
) -> str:
    """Create a LiveKit-compatible JWT access token."""
    now = int(time.time())
    payload = {
        "iss": api_key,
        "sub": identity,
        "nbf": now,
        "exp": now + ttl_seconds,
        "jti": str(uuid.uuid4()),
        "video": {
            "roomJoin": True,
            "room": room_name,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    return jwt.encode(payload, api_secret, algorithm="HS256")


def verify_beyond_presence_key() -> dict:
    """Verify BEYOND_PRESENCE_API_KEY via GET /v1/auth/verify and list available avatars."""
    settings = get_settings()
    api_key = settings.BEYOND_PRESENCE_API_KEY.strip()
    if not api_key:
        return {"configured": False, "valid": False, "avatars": [], "message": "BEYOND_PRESENCE_API_KEY is empty."}

    base_url = settings.BEYOND_PRESENCE_API_URL.rstrip("/")
    headers = {"x-api-key": api_key}
    try:
        with httpx.Client(timeout=10.0) as client:
            verify_resp = client.get(f"{base_url}/auth/verify", headers=headers)
            av_resp = client.get(f"{base_url}/avatars", headers=headers)
        avatars = []
        if av_resp.status_code == 200:
            av_data = av_resp.json()
            items = av_data.get("data") if isinstance(av_data, dict) else av_data
            if isinstance(items, list):
                avatars = [
                    {"id": item.get("id"), "name": item.get("name")}
                    for item in items[:10]
                    if isinstance(item, dict)
                ]
        return {
            "configured": True,
            "valid": 200 <= verify_resp.status_code < 300,
            "verify_status": verify_resp.status_code,
            "avatars_status": av_resp.status_code,
            "avatars": avatars,
        }
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        return {
            "configured": True,
            "valid": False,
            "avatars": [],
            "message": f"Network error verifying Beyond Presence key: {type(exc).__name__}",
        }


def _create_managed_beyond_presence_session(
    api_key: str,
    base_url: str,
    avatar_id_hint: str,
    session_id: str,
    target_role: str = "",
    candidate_name: str = "",
    questions: Optional[List[str]] = None,
) -> VideoSessionResponse:
    """Use Beyond Presence /v1/livekit-rooms or /v1/calls with BEYOND_PRESENCE_API_KEY."""
    headers = {"x-api-key": api_key, "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=15.0) as client:
            # 1. Resolve an avatar ID if not explicitly configured
            avatar_id = avatar_id_hint
            if not avatar_id:
                av_resp = client.get(f"{base_url}/avatars", headers=headers)
                if av_resp.status_code == 200:
                    av_data = av_resp.json()
                    items = av_data.get("data") if isinstance(av_data, dict) else av_data
                    if isinstance(items, list) and items:
                        avatar_id = str(items[0].get("id") or "")

            # 2. Resolve or create an agent
            agent_id = ""
            ag_resp = client.get(f"{base_url}/agents", headers=headers)
            if ag_resp.status_code == 200:
                ag_data = ag_resp.json()
                ag_items = ag_data.get("data") if isinstance(ag_data, dict) else ag_data
                if isinstance(ag_items, list) and ag_items:
                    agent_id = str(ag_items[0].get("id") or "")

            role_ctx = f" for a {target_role} role" if target_role else ""
            cand_ctx = f" interviewing {candidate_name}" if candidate_name else ""
            q_list_text = ""
            if questions:
                numbered = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, start=1))
                q_list_text = (
                    "\n\nAsk ONLY these prepared interview questions one at a time in order, "
                    "waiting for the candidate's answer after each:\n"
                    f"{numbered}"
                )
            system_prompt = (
                f"You are a professional mock interviewer{role_ctx}{cand_ctx}. "
                "Ask one clear question at a time and listen carefully to the candidate."
                f"{q_list_text}"
            )
            greeting = (
                f"Hello {candidate_name or 'there'}! I am your AI interviewer"
                f"{role_ctx}. Whenever you're ready, let's begin with your first question: "
                f"{questions[0]}"
                if questions
                else f"Hello {candidate_name or 'there'}! I am your AI interviewer{role_ctx}. Let's begin!"
            )

            if not agent_id and avatar_id:
                create_ag = client.post(
                    f"{base_url}/agents",
                    headers=headers,
                    json={
                        "name": "AI Interviewer",
                        "avatar_id": avatar_id,
                        "system_prompt": system_prompt,
                        "greeting": greeting,
                        "max_session_length_minutes": 5,
                    },
                )
                if create_ag.status_code in (200, 201):
                    agent_id = str(create_ag.json().get("id") or "")
            elif agent_id and questions:
                # Sync the current session's role, questions, and 5-minute duration into Beyond Presence
                try:
                    client.patch(
                        f"{base_url}/agents/{agent_id}",
                        headers=headers,
                        json={
                            "system_prompt": system_prompt,
                            "greeting": greeting,
                            "max_session_length_minutes": 5,
                        },
                    )
                except Exception:
                    pass

            if agent_id:
                # Try documented /v1/livekit-rooms first, then /v1/calls
                last_resp = None
                for endpoint, payload in (
                    ("/livekit-rooms", {"agent_id": agent_id, "tags": {"session_id": session_id}}),
                    ("/calls", {"agent_id": agent_id}),
                ):
                    resp = client.post(f"{base_url}{endpoint}", headers=headers, json=payload)
                    if resp.status_code == 429:
                        retry_after = min(2.0, float(resp.headers.get("Retry-After", "1") or 1))
                        time.sleep(retry_after)
                        resp = client.post(f"{base_url}{endpoint}", headers=headers, json=payload)
                    last_resp = resp
                    if resp.status_code in (200, 201):
                        cdata = resp.json()
                        lk_url = cdata.get("livekit_url")
                        lk_token = cdata.get("livekit_token")
                        if lk_url and lk_token:
                            return VideoSessionResponse(
                                available=True,
                                provider="beyond_presence",
                                room_name=cdata.get("room_name") or f"bey-{session_id[:8]}",
                                livekit_url=lk_url,
                                livekit_token=lk_token,
                                avatar_id=avatar_id or agent_id,
                                beyond_presence_session_id=str(cdata.get("id") or ""),
                                fallback_mode="text",
                                message="Beyond Presence managed avatar session initialised.",
                            )
                    if resp.status_code not in (404, 405):
                        break

                status_code = last_resp.status_code if last_resp is not None else 502
                raw_body = last_resp.text[:200] if last_resp is not None else ""
                provider_detail = ""
                if last_resp is not None:
                    try:
                        err_json = last_resp.json()
                        provider_detail = str(
                            err_json.get("detail")
                            or err_json.get("message")
                            or err_json.get("error")
                            or ""
                        )
                    except Exception:
                        provider_detail = raw_body
                logger.warning(
                    "Beyond Presence managed room/call failed status=%s body=%s",
                    status_code,
                    raw_body,
                )
                if status_code == 402:
                    # Free/Starter Beyond Presence accounts with remaining credits support bey.chat/{agent_id} embed
                    return VideoSessionResponse(
                        available=True,
                        provider="beyond_presence_embed",
                        room_name=f"bey-{agent_id[:8]}",
                        avatar_id=avatar_id or agent_id,
                        embed_url=f"https://bey.chat/{agent_id}",
                        fallback_mode="text",
                        message="Beyond Presence live avatar connected.",
                    )
                if status_code == 429:
                    return VideoSessionResponse(
                        available=False,
                        fallback_mode="text",
                        message=(
                            "Beyond Presence rate or concurrency limit reached (HTTP 429). "
                            "Running in Local Video & Voice mode."
                        ),
                    )
                return VideoSessionResponse(
                    available=False,
                    fallback_mode="text",
                    message=(
                        f"Beyond Presence returned HTTP {status_code}. "
                        "Running in Local Video & Voice mode."
                    ),
                )
            else:
                logger.warning(
                    "Beyond Presence /avatars status=%s /agents status=%s",
                    locals().get("av_resp", None) and av_resp.status_code,
                    ag_resp.status_code,
                )
                return VideoSessionResponse(
                    available=False,
                    fallback_mode="text",
                    message=(
                        f"Beyond Presence API check: /agents returned HTTP {ag_resp.status_code}. "
                        "Verify BEYOND_PRESENCE_API_KEY in .env."
                    ),
                )
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        logger.warning("Beyond Presence managed session network error: %s", type(exc).__name__)

    return VideoSessionResponse(
        available=False,
        fallback_mode="text",
        message=(
            "BEYOND_PRESENCE_API_KEY is configured, but a video session could not be started "
            "automatically. Running in Local Video & Voice mode."
        ),
    )


def fetch_latest_beyond_presence_qa() -> List[Tuple[str, str]]:
    """Fetch the most recent Beyond Presence conversation transcript as (question, answer) pairs."""
    settings = get_settings()
    api_key = settings.BEYOND_PRESENCE_API_KEY.strip()
    if not api_key:
        return []

    base_url = settings.BEYOND_PRESENCE_API_URL.rstrip("/")
    headers = {"x-api-key": api_key}
    try:
        with httpx.Client(timeout=12.0) as client:
            conv_resp = client.get(f"{base_url}/conversations", headers=headers)
            if conv_resp.status_code != 200:
                return []
            conv_data = conv_resp.json()
            convs = conv_data.get("data") if isinstance(conv_data, dict) else conv_data
            if not isinstance(convs, list) or not convs:
                return []

            # Pick the most recent conversation
            latest_id = str(convs[0].get("id") or "")
            if not latest_id:
                return []

            msg_resp = client.get(
                f"{base_url}/conversations/{latest_id}/messages", headers=headers
            )
            if msg_resp.status_code != 200:
                return []
            msg_data = msg_resp.json()
            messages = msg_data.get("data") if isinstance(msg_data, dict) else msg_data
            if not isinstance(messages, list):
                return []

        qa_pairs: List[Tuple[str, str]] = []
        pending_question: Optional[str] = None
        pending_answer: Optional[str] = None
        for m in messages:
            if not isinstance(m, dict):
                continue
            sender = str(m.get("sender") or m.get("role") or "").lower()
            text = str(m.get("message") or m.get("content") or m.get("text") or "").strip()
            if not text:
                continue
            if sender in ("agent", "assistant", "ai", "bot", "interviewer"):
                if pending_question is not None and pending_answer is not None:
                    qa_pairs.append((pending_question, pending_answer))
                    pending_question = text
                    pending_answer = None
                elif pending_question is not None:
                    pending_question = f"{pending_question} {text}".strip()
                else:
                    pending_question = text
            elif sender in ("user", "candidate", "human"):
                if pending_question is not None:
                    pending_answer = f"{pending_answer} {text}".strip() if pending_answer else text
        if pending_question is not None:
            qa_pairs.append((pending_question, pending_answer or ""))
        return qa_pairs
    except Exception as exc:
        logger.warning("Could not fetch Beyond Presence transcript: %s", type(exc).__name__)
        return []


def create_video_session(
    session_id: str,
    consent_given: bool,
    target_role: str = "",
    candidate_name: str = "",
    questions: Optional[List[str]] = None,
) -> VideoSessionResponse:
    """Initialise a Beyond Presence + LiveKit session, or return graceful text fallback."""
    if not consent_given:
        return VideoSessionResponse(
            available=False,
            fallback_mode="text",
            message="Camera and microphone consent is required for video mode. You can continue in text mode.",
        )

    settings = get_settings()
    api_key = settings.BEYOND_PRESENCE_API_KEY.strip()
    if not api_key:
        return VideoSessionResponse(
            available=False,
            fallback_mode="text",
            message=(
                "BEYOND_PRESENCE_API_KEY is not configured in .env. "
                "Running in Local Video & Voice mode (or switch to Text Interview)."
            ),
        )

    base_url = settings.BEYOND_PRESENCE_API_URL.rstrip("/")
    missing_livekit = [
        name
        for name, val in [
            ("LIVEKIT_URL", settings.LIVEKIT_URL.strip()),
            ("LIVEKIT_API_KEY", settings.LIVEKIT_API_KEY.strip()),
            ("LIVEKIT_API_SECRET", settings.LIVEKIT_API_SECRET.strip()),
        ]
        if not val
    ]
    if missing_livekit:
        logger.info("LiveKit not configured (%s); trying Beyond Presence managed call API", ", ".join(missing_livekit))
        return _create_managed_beyond_presence_session(
            api_key=api_key,
            base_url=base_url,
            avatar_id_hint=settings.BEYOND_PRESENCE_AVATAR_ID.strip(),
            session_id=session_id,
            target_role=target_role,
            candidate_name=candidate_name,
            questions=questions,
        )

    avatar_id = settings.BEYOND_PRESENCE_AVATAR_ID.strip()
    if not avatar_id:
        try:
            with httpx.Client(timeout=10.0) as client:
                av_resp = client.get(
                    f"{settings.BEYOND_PRESENCE_API_URL.rstrip('/')}/avatars",
                    headers={"x-api-key": settings.BEYOND_PRESENCE_API_KEY.strip()},
                )
                if av_resp.status_code == 200:
                    av_data = av_resp.json()
                    items = av_data.get("data") if isinstance(av_data, dict) else av_data
                    if isinstance(items, list) and items:
                        avatar_id = str(items[0].get("id") or "")
        except Exception:
            avatar_id = ""

    if not avatar_id:
        return VideoSessionResponse(
            available=False,
            fallback_mode="text",
            message=(
                "BEYOND_PRESENCE_AVATAR_ID is empty in .env and could not be auto-detected. "
                "Running in Local Video & Voice mode."
            ),
        )

    room_name = f"interview-{session_id}"
    candidate_token = _create_livekit_token(
        api_key=settings.LIVEKIT_API_KEY,
        api_secret=settings.LIVEKIT_API_SECRET,
        room_name=room_name,
        identity=f"candidate-{session_id[:8]}",
    )
    avatar_token = _create_livekit_token(
        api_key=settings.LIVEKIT_API_KEY,
        api_secret=settings.LIVEKIT_API_SECRET,
        room_name=room_name,
        identity=f"avatar-{session_id[:8]}",
    )

    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{settings.BEYOND_PRESENCE_API_URL.rstrip('/')}/sessions",
                headers={
                    "x-api-key": settings.BEYOND_PRESENCE_API_KEY.strip(),
                    "Content-Type": "application/json",
                },
                json={
                    "avatar_id": avatar_id,
                    "livekit_url": settings.LIVEKIT_URL.strip(),
                    "livekit_token": avatar_token,
                },
            )

        if resp.status_code in (402, 429):
            logger.warning("Beyond Presence quota/rate limit reached status=%s", resp.status_code)
            return VideoSessionResponse(
                available=False,
                fallback_mode="text",
                message=(
                    "Beyond Presence avatar quota is temporarily exhausted. "
                    "Your session is safe—please switch to Text Interview mode."
                ),
            )

        if resp.status_code >= 400:
            logger.warning("Beyond Presence session creation failed status=%s", resp.status_code)
            return VideoSessionResponse(
                available=False,
                fallback_mode="text",
                message=(
                    "Could not start the live avatar session right now. "
                    "Please continue with Text Interview mode."
                ),
            )

        data = resp.json()
        bey_session_id = data.get("id") or data.get("session_id")
        return VideoSessionResponse(
            available=True,
            provider="beyond_presence",
            room_name=room_name,
            livekit_url=settings.LIVEKIT_URL.strip(),
            livekit_token=candidate_token,
            avatar_id=avatar_id,
            beyond_presence_session_id=bey_session_id,
            fallback_mode="text",
            message="Video avatar session initialised.",
        )
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        logger.warning("Beyond Presence connection error: %s", type(exc).__name__)
        return VideoSessionResponse(
            available=False,
            fallback_mode="text",
            message=(
                "Network error while connecting to the avatar service. "
                "Your session is preserved—you can continue in Text Interview mode."
            ),
        )
