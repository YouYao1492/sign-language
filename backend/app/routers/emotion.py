"""後端情緒影格與校正 API，代理至 AI Model。"""

from fastapi import APIRouter, File, Form, Query, UploadFile

from app.core.responses import AppError
from app.services import ai_client

router = APIRouter(prefix="/api/emotion", tags=["emotion"])


@router.get("")
async def get_emotion_status(session_id: str | None = Query(default=None)):
    if not session_id:
        raise AppError(400, "INVALID_REQUEST", "session_id is required")

    data = await ai_client.get_emotion_status(session_id=session_id)
    return {"success": True, "data": data, "error": None}


@router.post("/frame")
async def analyze_emotion_frame(
    frame: UploadFile | None = File(default=None),
    session_id: str | None = Form(default=None),
):
    if frame is None or not session_id:
        raise AppError(400, "INVALID_REQUEST", "frame and session_id are required")

    frame_bytes = await frame.read()
    if not frame_bytes:
        raise AppError(400, "FRAME_INVALID", "Frame is empty")

    data = await ai_client.analyze_emotion_frame(
        frame_bytes=frame_bytes,
        filename=frame.filename,
        content_type=frame.content_type,
        session_id=session_id,
    )
    return {"success": True, "data": data, "error": None}


@router.post("/calibration/start")
async def start_emotion_calibration(
    session_id: str | None = Form(default=None),
):
    if not session_id:
        raise AppError(400, "INVALID_REQUEST", "session_id is required")

    data = await ai_client.start_emotion_calibration(session_id=session_id)
    return {"success": True, "data": data, "error": None}
