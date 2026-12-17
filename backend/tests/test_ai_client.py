import asyncio
import logging

from app.services import ai_client


def test_recognize_logs_text_returned_by_ai(monkeypatch, caplog):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "success": True,
                "data": {"text": "辨識結果"},
                "error": None,
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(ai_client.settings, "ai_api_url", "http://ai.example")
    monkeypatch.setattr(
        ai_client.httpx,
        "AsyncClient",
        lambda **kwargs: FakeClient(),
    )

    with caplog.at_level(logging.INFO, logger="app.services.ai_client"):
        recognition = asyncio.run(
            ai_client.recognize(
                video_bytes=b"video",
                filename="sign.webm",
                content_type="video/webm",
                session_id="session-001",
                scenario_id="bank",
                language="zh-TW",
            )
        )

    assert recognition["text"] == "辨識結果"
    assert "AI recognition text: 辨識結果" in caplog.text


def test_get_emotion_status_forwards_session_id(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "success": True,
                "data": {
                    "emotion1": "TENSE",
                    "score1": 86,
                    "emotion2": "CALM",
                    "score2": 14,
                },
                "error": None,
            }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, *, params):
            assert url == "http://ai.example/api/emotion"
            assert params == {"session_id": "session-001"}
            return FakeResponse()

    monkeypatch.setattr(ai_client.settings, "ai_api_url", "http://ai.example")
    monkeypatch.setattr(
        ai_client.httpx,
        "AsyncClient",
        lambda **kwargs: FakeClient(),
    )

    result = asyncio.run(
        ai_client.get_emotion_status(session_id="session-001")
    )

    assert result["emotion1"] == "TENSE"
