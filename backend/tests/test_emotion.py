from app.core.responses import AppError
from app.routers import emotion


def test_get_emotion_requires_session_id(client):
    response = client.get("/api/emotion")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_get_emotion_returns_latest_session_result(client, monkeypatch):
    expected = {
        "emotion1": "TENSE",
        "score1": 86,
        "emotion2": "CALM",
        "score2": 14,
    }

    async def fake_get_emotion_status(*, session_id):
        assert session_id == "session-001"
        return expected

    monkeypatch.setattr(
        emotion.ai_client,
        "get_emotion_status",
        fake_get_emotion_status,
    )
    response = client.get(
        "/api/emotion",
        params={"session_id": "session-001"},
    )

    assert response.status_code == 200
    assert response.json()["data"] == expected


def test_get_emotion_forwards_ai_not_ready_error(client, monkeypatch):
    async def fake_get_emotion_status(*, session_id):
        raise AppError(409, "EMOTION_NOT_READY", "No recent result")

    monkeypatch.setattr(
        emotion.ai_client,
        "get_emotion_status",
        fake_get_emotion_status,
    )
    response = client.get(
        "/api/emotion",
        params={"session_id": "session-001"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMOTION_NOT_READY"
