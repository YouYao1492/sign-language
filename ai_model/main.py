"""Mock AI recognition API. Replace the mock recognizer with a trained model when available."""
import cv2
import mediapipe as mp
import os
import tempfile
from pathlib import Path

from hand_capture.hand_detector import extract_hand_info
from recognition.predictor import predict
from emotion.emotion_detector import EmotionDetector
from emotion.emotion_service import (
    detect_video_emotion
)
from emotion.emotion_service import emotion_frame_analyzer
import logging

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse

logger = logging.getLogger(__name__)

MOCK_TEXT = os.getenv("MOCK_RECOGNITION_TEXT", "我要辦信用卡")


def analyze_grammar(text: str) -> dict:
    """Analyze the sign-language result into a lightweight grammar annotation."""
    normalized = (text or "").strip()
    if not normalized:
        return {
            "type": "STATEMENT",
            "emotion": None,
            "label": None,
            "start_ms": 0,
            "end_ms": 0,
        }

    if normalized.endswith(("?", "？")) or normalized.endswith(("嗎", "呢", "吧", "呀")):
        return {
            "type": "QUESTION",
            "emotion": "CONFUSED",
            "label": "疑惑",
            "start_ms": 800,
            "end_ms": 2600,
        }

    if "沒有" in normalized or "不是" in normalized or "別" in normalized:
        return {
            "type": "NEGATION",
            "emotion": "CONFUSED",
            "label": "否定",
            "start_ms": 500,
            "end_ms": 2200,
        }

    if normalized.startswith(("如果", "若是", "假如")) or "如果" in normalized:
        return {
            "type": "CONDITION",
            "emotion": None,
            "label": "條件",
            "start_ms": 500,
            "end_ms": 2200,
        }

    if normalized.endswith("!") or normalized.endswith("！"):
        return {
            "type": "EMPHASIS",
            "emotion": None,
            "label": "強調",
            "start_ms": 500,
            "end_ms": 2200,
        }

    return {
        "type": "STATEMENT",
        "emotion": None,
        "label": None,
        "start_ms": 0,
        "end_ms": 0,
    }

app = FastAPI(title="Sign Language AI", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


def _response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "data": None,
            "error": {"code": code, "message": message},
        },
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _response(400, "INVALID_REQUEST", "Invalid request")


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("AI recognition failed")
    return _response(500, "AI_SERVER_ERROR", "AI server error")


@app.get("/api/health")
async def health_check() -> dict:
    return {"success": True, "data": {"status": "ok"}, "error": None}


@app.get("/api/emotion")
async def get_emotion(session_id: str | None = None):
    if not session_id:
        return _response(400, "INVALID_REQUEST", "session_id is required")

    data = emotion_frame_analyzer.latest_emotion(session_id)
    if data is None:
        return _response(
            409,
            "EMOTION_NOT_READY",
            "No recent emotion result is available for this session",
        )

    return {
        "success": True,
        "data": data,
        "error": None,
    }


@app.post("/api/emotion/frame")
def analyze_emotion_frame_route(
    frame: UploadFile | None = File(default=None),
    session_id: str | None = Form(default=None),
):
    if frame is None or not session_id:
        return _response(
            400,
            "INVALID_REQUEST",
            "frame and session_id are required",
        )

    content = frame.file.read()
    if not content:
        return _response(400, "FRAME_INVALID", "Frame is empty")

    try:
        result = emotion_frame_analyzer.analyze(content, session_id)
    except ValueError as error:
        return _response(400, "FRAME_INVALID", str(error))

    return {
        "success": True,
        "data": result,
        "error": None,
    }


@app.post("/api/emotion/calibration/start")
def start_personal_emotion_calibration_route(
    session_id: str | None = Form(default=None),
):
    if not session_id:
        return _response(
            400,
            "INVALID_REQUEST",
            "session_id is required",
        )

    try:
        result = emotion_frame_analyzer.start_personal_calibration(session_id)
    except ValueError as error:
        return _response(409, "BASELINE_NOT_READY", str(error))

    return {
        "success": True,
        "data": result,
        "error": None,
    }


@app.on_event("shutdown")
def close_emotion_frame_analyzer():
    emotion_frame_analyzer.close()


@app.post("/api/recognize")
async def recognize_sign_video(
    video: UploadFile | None = File(default=None),
    session_id: str | None = Form(default=None),
    scenario_id: str | None = Form(default=None),
    language: str | None = Form(default=None),
):
    if video is None or not session_id or not scenario_id or not language:
        return _response(
            400,
            "INVALID_REQUEST",
            "video, session_id, scenario_id, language are required",
        )

    content = await video.read()

    if not content:
        return _response(
            400,
            "VIDEO_INVALID",
            "Invalid video",
        )

    suffix = Path(video.filename or "").suffix or ".mp4"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_file.write(content)
        video_path = temp_file.name

    try:
        result = extract_hand_info(video_path)
        text = predict(result)
        emotion = emotion_frame_analyzer.latest_emotion(session_id)
        if emotion is None:
            emotion = detect_video_emotion(video_path)
    finally:
        try:
            os.remove(video_path)
        except FileNotFoundError:
            pass

    return {
        "success": True,
        "data": {
            "text": text,
            "emotion": emotion,
            "grammar": analyze_grammar(text),
            "total_frames": result["total_frames"],
            "hand_frames": result["hand_frames"],
            "landmarks_count": result["landmarks_count"]
        },
        "error": None,
    }
    
