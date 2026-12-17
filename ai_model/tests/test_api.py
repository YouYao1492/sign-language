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
            "grammar": {
                "type": "STATEMENT",
                "emotion": None,
                "label": None,
                "start_ms": 0,
                "end_ms": 0,
            },
            "total_frames": 4,
            "hand_frames": 2,
            "landmarks_count": 8,
        },
        "error": None,
    }


def test_recognize_prefers_current_session_emotion():
    recognition = {
        "total_frames": 4,
        "hand_frames": 2,
        "landmarks_count": 8,
    }
    session_emotion = {
        "emotion1": "HAPPY",
        "score1": 82,
        "emotion2": "CALM",
        "score2": 12,
    }
    with (
        patch.object(main, "extract_hand_info", return_value=recognition),
        patch.object(main, "predict", return_value="我要辦信用卡"),
        patch.object(
            main.emotion_frame_analyzer,
            "latest_emotion",
            return_value=session_emotion,
        ),
        patch.object(
            main,
            "detect_video_emotion",
            return_value={
                "emotion1": "CALM",
                "score1": 94,
                "emotion2": "HAPPY",
                "score2": 24,
            },
        ) as detect_video_emotion,
    ):
        response = client.post(
            "/api/recognize",
            data=FORM,
            files={"video": ("sign.webm", b"video-data", "video/webm")},
        )

    assert response.status_code == 200
    assert response.json()["data"]["emotion"] == session_emotion
    detect_video_emotion.assert_not_called()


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


def test_analyze_grammar_marks_question_as_confused():
    assert main.analyze_grammar("你吃飽了嗎？") == {
        "type": "QUESTION",
        "emotion": "CONFUSED",
        "label": "疑惑",
        "start_ms": 800,
        "end_ms": 2600,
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


def test_get_emotion_returns_latest_session_result():
    emotion = {
        "emotion1": "TENSE",
        "score1": 86,
        "emotion2": "CALM",
        "score2": 14,
    }
    with patch.object(
        main.emotion_frame_analyzer,
        "latest_emotion",
        return_value=emotion,
    ):
        response = client.get(
            "/api/emotion",
            params={"session_id": "session-001"},
        )

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": emotion,
        "error": None,
    }


def test_get_emotion_requires_session_and_recent_result():
    missing_session = client.get("/api/emotion")
    assert missing_session.status_code == 400
    assert missing_session.json()["error"]["code"] == "INVALID_REQUEST"

    with patch.object(
        main.emotion_frame_analyzer,
        "latest_emotion",
        return_value=None,
    ):
        no_result = client.get(
            "/api/emotion",
            params={"session_id": "session-001"},
        )

    assert no_result.status_code == 409
    assert no_result.json()["error"]["code"] == "EMOTION_NOT_READY"
