import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

AI_MODEL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI_MODEL_ROOT))

from ai_model import main
from ai_model.main import app

client = TestClient(app)
FORM = {"session_id": "session-001", "scenario_id": "medical", "language": "zh-TW"}


def test_recognize_returns_contract_compatible_chinese_text():
    recognition = {
        "total_frames": 4,
        "hand_frames": 2,
        "landmarks_count": 8,
    }
    with (
        patch.object(main, "extract_hand_info", return_value=recognition),
        patch.object(main, "predict", return_value="我要辦信用卡"),
        patch.object(
            main,
            "detect_video_emotion",
            return_value={
                "emotion1": "HAPPY",
                "score1": 82,
                "emotion2": "CALM",
                "score2": 12,
            },
        ),
    ):
        response = client.post(
            "/api/recognize",
            data=FORM,
            files={"video": ("sign.webm", b"video-data", "video/webm")},
        )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": {
            "text": "我要辦信用卡",
            "emotion": {
                "emotion1": "HAPPY",
                "score1": 82,
                "emotion2": "CALM",
                "score2": 12,
            },
            "total_frames": 4,
            "hand_frames": 2,
            "landmarks_count": 8,
        },
        "error": None,
    }


def test_recognize_rejects_empty_video():
    response = client.post(
        "/api/recognize",
        data=FORM,
        files={"video": ("sign.webm", b"", "video/webm")},
    )

    assert response.status_code == 400
    assert response.json() == {
        "success": False,
        "data": None,
        "error": {"code": "VIDEO_INVALID", "message": "Invalid video"},
    }


def test_recognize_requires_all_form_fields():
    response = client.post(
        "/api/recognize",
        data={**FORM, "language": ""},
        files={"video": ("sign.webm", b"video-data", "video/webm")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_personal_emotion_calibration_requires_ready_baseline():
    with patch.object(
        main.emotion_frame_analyzer,
        "start_personal_calibration",
        side_effect=ValueError("baseline not ready"),
    ):
        response = client.post(
            "/api/emotion/calibration/start",
            data={"session_id": "session-001"},
        )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BASELINE_NOT_READY"


def test_personal_emotion_calibration_starts_for_session():
    progress = {"mode": "PERSONAL_CALIBRATION", "stage": "NEUTRAL"}
    with patch.object(
        main.emotion_frame_analyzer,
        "start_personal_calibration",
        return_value=progress,
    ):
        response = client.post(
            "/api/emotion/calibration/start",
            data={"session_id": "session-001"},
        )

    assert response.status_code == 200
    assert response.json()["data"] == progress
