"""後端 → AI 的呼叫（對應 docs/api-contract/後端-AI.md）。

切換方式：.env 的 AI_API_URL
  - 空字串  → 回傳內建的假資料（AI 還沒好時用）
  - 有填    → 把影片用 multipart/form-data 轉發到  {AI_API_URL}/api/recognize
不需要改程式碼。
"""

import logging

import httpx

from app.core.config import settings
from app.core.responses import AppError

logger = logging.getLogger(__name__)

MOCK_TEXT = "我要辦信用卡"  # 假資料：想換成別的句子改這裡


async def recognize(
    *,
    video_bytes: bytes,
    filename: str | None,
    content_type: str | None,
    session_id: str,
    scenario_id: str,
    language: str,
) -> dict:
    """回傳辨識結果與情緒／文法資料；失敗時 raise AppError。"""

    # ---------- 假的 AI ----------
    if not settings.ai_api_url:
        return {
            "text": MOCK_TEXT,
            "emotion": None,
            "grammar": {
                "type": "STATEMENT",
                "emotion": None,
                "label": None,
                "start_ms": 0,
                "end_ms": 0,
            },
        }

    # ---------- 真的 AI ----------
    url = settings.ai_api_url.rstrip("/") + "/api/recognize"
    files = {
        "video": (
            filename or "video.webm",
            video_bytes,
            content_type or "application/octet-stream",
        )
    }
    data = {"session_id": session_id, "scenario_id": scenario_id, "language": language}

    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            resp = await client.post(url, files=files, data=data)
    except httpx.TimeoutException:
        logger.warning("AI timeout: %s", url)
        raise AppError(500, "SERVER_ERROR", "AI recognition timeout")
    except httpx.RequestError as exc:
        logger.warning("AI unreachable: %s (%s)", url, exc)
        raise AppError(500, "SERVER_ERROR", "AI service unavailable")

    try:
        body = resp.json()
    except ValueError:
        body = None

    if resp.status_code == 200 and isinstance(body, dict) and body.get("success"):
        data = body.get("data") or {}
        text = data.get("text")
        if isinstance(text, str) and text:
            logger.info("AI recognition text: %s", text)
            return {
                "text": text,
                "emotion": data.get("emotion"),
                "grammar": data.get("grammar"),
            }
        raise AppError(500, "SERVER_ERROR", "AI returned empty text")

    # AI 回的錯誤碼（後端-AI.md）轉成前端文件有的錯誤碼
    ai_code = ((body or {}).get("error") or {}).get("code") if isinstance(body, dict) else None
    logger.warning("AI error: status=%s code=%s", resp.status_code, ai_code)

    if ai_code in ("VIDEO_INVALID", "INVALID_REQUEST"):
        raise AppError(400, "INVALID_REQUEST", "Invalid video")
    if ai_code == "AI_TIMEOUT":
        raise AppError(500, "SERVER_ERROR", "AI recognition timeout")
    if ai_code == "AI_RECOGNITION_FAILED":
        raise AppError(500, "SERVER_ERROR", "AI recognition failed")
    raise AppError(500, "SERVER_ERROR", "AI server error")


async def analyze_emotion_frame(
    *,
    frame_bytes: bytes,
    filename: str | None,
    content_type: str | None,
    session_id: str,
) -> dict:
    """透傳影格情緒 API 到 AI 服務。"""
    if not settings.ai_api_url:
        raise AppError(503, "AI_UNAVAILABLE", "AI service is not configured")

    url = settings.ai_api_url.rstrip("/") + "/api/emotion/frame"
    files = {
        "frame": (
            filename or "frame.jpg",
            frame_bytes,
            content_type or "image/jpeg",
        )
    }
    data = {"session_id": session_id}
    return await _post_ai_emotion(url, files=files, data=data)


async def start_emotion_calibration(*, session_id: str) -> dict:
    """透傳個人化情緒校正啟動 API 到 AI 服務。"""
    if not settings.ai_api_url:
        raise AppError(503, "AI_UNAVAILABLE", "AI service is not configured")

    url = settings.ai_api_url.rstrip("/") + "/api/emotion/calibration/start"
    return await _post_ai_emotion(url, files=None, data={"session_id": session_id})


async def get_emotion_status(*, session_id: str) -> dict:
    """取得目前 AI 情緒服務資料。"""
    if not settings.ai_api_url:
        raise AppError(503, "AI_UNAVAILABLE", "AI service is not configured")

    url = settings.ai_api_url.rstrip("/") + "/api/emotion"
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            resp = await client.get(url, params={"session_id": session_id})
        body = resp.json()
    except httpx.TimeoutException:
        raise AppError(500, "SERVER_ERROR", "AI emotion timeout")
    except httpx.RequestError:
        raise AppError(500, "SERVER_ERROR", "AI service unavailable")
    except ValueError:
        raise AppError(500, "SERVER_ERROR", "AI returned invalid response")

    if resp.status_code == 200 and isinstance(body, dict) and body.get("success"):
        data = body.get("data")
        if isinstance(data, dict):
            return data

    error = (body or {}).get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    if code == "EMOTION_NOT_READY":
        raise AppError(409, code, message or "Emotion is not ready")
    if code == "INVALID_REQUEST":
        raise AppError(400, code, message or "Invalid emotion request")
    raise AppError(500, "SERVER_ERROR", "AI emotion server error")


async def _post_ai_emotion(url: str, *, files, data: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            resp = await client.post(url, files=files, data=data)
    except httpx.TimeoutException:
        raise AppError(500, "SERVER_ERROR", "AI emotion timeout")
    except httpx.RequestError:
        raise AppError(500, "SERVER_ERROR", "AI service unavailable")

    try:
        body = resp.json()
    except ValueError:
        body = None

    if resp.status_code == 200 and isinstance(body, dict) and body.get("success"):
        result = body.get("data")
        if isinstance(result, dict):
            return result
        raise AppError(500, "SERVER_ERROR", "AI returned invalid emotion data")

    ai_error = (body or {}).get("error") if isinstance(body, dict) else None
    ai_code = ai_error.get("code") if isinstance(ai_error, dict) else None
    ai_message = ai_error.get("message") if isinstance(ai_error, dict) else None
    if ai_code == "BASELINE_NOT_READY":
        raise AppError(409, "BASELINE_NOT_READY", ai_message or "Baseline not ready")
    if ai_code in ("FRAME_INVALID", "INVALID_REQUEST"):
        raise AppError(400, "INVALID_REQUEST", ai_message or "Invalid emotion frame")
    raise AppError(resp.status_code if resp.status_code in (400, 409, 500, 503) else 500,
                   ai_code or "SERVER_ERROR",
                   ai_message or "AI emotion server error")
