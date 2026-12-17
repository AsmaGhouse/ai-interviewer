"""Beyond Presence avatar & LiveKit video session integration with text fallback."""

import time
import uuid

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


def _create_managed_beyond_presence_session(
    api_key: str,
    base_url: str,
    avatar_id_hint: str,
    session_id: str,
) -> VideoSessionResponse:
    """Try Beyond Presence hosted call/room API when only BEYOND_PRESENCE_API_KEY is set."""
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

            # 2. Try /v1/agents -> /v1/calls (Beyond Presence managed LiveKit room)
            agent_id = ""
            ag_resp = client.get(f"{base_url}/agents", headers=headers)
            if ag_resp.status_code == 200:
                ag_data = ag_resp.json()
                ag_items = ag_data.get("data") if isinstance(ag_data, dict) else ag_data
                if isinstance(ag_items, list) and ag_items:
                    agent_id = str(ag_items[0].get("id") or "")

            if not agent_id and avatar_id:
                create_ag = client.post(
                    f"{base_url}/agents",
                    headers=headers,
                    json={
                        "name": "AI Interviewer",
                        "avatar_id": avatar_id,
                        "system_prompt": "You are a helpful mock interviewer.",
                    },
                )
                if create_ag.status_code in (200, 201):
                    agent_id = str(create_ag.json().get("id") or "")

            if agent_id:
                call_resp = client.post(
                    f"{base_url}/calls",
                    headers=headers,
                    json={"agent_id": agent_id},
                )
                if call_resp.status_code in (200, 201):
                    cdata = call_resp.json()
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
                logger.warning(
                    "Beyond Presence /calls status=%s body=%s",
                    call_resp.status_code,
                    call_resp.text[:200],
                )
                if call_resp.status_code in (402, 429):
                    return VideoSessionResponse(
                        available=False,
                        fallback_mode="text",
                        message=(
                            f"Beyond Presence returned HTTP {call_resp.status_code} "
                            "(account credits or free-tier minutes exhausted). "
                            "Running in Local Video & Voice mode."
                        ),
                    )
                return VideoSessionResponse(
                    available=False,
                    fallback_mode="text",
                    message=(
                        f"Beyond Presence /calls returned HTTP {call_resp.status_code}. "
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


def create_video_session(session_id: str, consent_given: bool) -> VideoSessionResponse:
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
