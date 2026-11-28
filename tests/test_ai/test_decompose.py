import pytest
from unittest.mock import AsyncMock, MagicMock, patch

QUESTION = {
    "id": "q-001",
    "session_id": "sess-001",
    "anon_id": "anon-001",
    "content": "파이썬 리스트와 딕셔너리의 차이는? 그리고 시간복잡도는?",
    "parent_question_id": None,
    "cluster_id": None,
    "status": "OPEN",
    "ai_status": "PENDING",
    "upvote_count": 0,
    "answer_content": None,
    "created_at": "2026-11-29T10:00:00+00:00",
}


def _mock_response(is_complex: bool, sub_questions: list = None):
    content_block = MagicMock()
    content_block.type = "text"
    import json
    content_block.text = json.dumps({
        "is_complex": is_complex,
        "sub_questions": sub_questions or [],
    })
    response = MagicMock()
    response.content = [content_block]
    return response


@pytest.mark.asyncio
async def test_decompose_complex_question():
    db = MagicMock()
    db.collection.return_value.document.return_value.set = AsyncMock()
    db.collection.return_value.document.return_value.update = AsyncMock()

    mock_resp = _mock_response(True, ["리스트와 딕셔너리의 차이는?", "리스트와 딕셔너리의 시간복잡도는?"])

    with patch("app.services.ai.decompose_service._client") as mock_client:
        mock_client.messages.create = AsyncMock(return_value=mock_resp)
        from app.services.ai.decompose_service import decompose_if_complex
        result = await decompose_if_complex(QUESTION, db)

    assert len(result) == 2
    assert result[0]["parent_question_id"] == "q-001"
    assert result[1]["parent_question_id"] == "q-001"
    assert result[0]["status"] == "OPEN"
    assert result[0]["ai_status"] == "PENDING"
    # 원 질문 HIDDEN 처리 확인
    db.collection.return_value.document.return_value.update.assert_called()


@pytest.mark.asyncio
async def test_decompose_simple_question():
    db = MagicMock()
    mock_resp = _mock_response(False)

    with patch("app.services.ai.decompose_service._client") as mock_client:
        mock_client.messages.create = AsyncMock(return_value=mock_resp)
        from app.services.ai.decompose_service import decompose_if_complex
        result = await decompose_if_complex(QUESTION, db)

    assert result == []
    db.collection.assert_not_called()


@pytest.mark.asyncio
async def test_decompose_sub_question_has_session_id():
    db = MagicMock()
    db.collection.return_value.document.return_value.set = AsyncMock()
    db.collection.return_value.document.return_value.update = AsyncMock()

    mock_resp = _mock_response(True, ["하위 질문 1", "하위 질문 2"])

    with patch("app.services.ai.decompose_service._client") as mock_client:
        mock_client.messages.create = AsyncMock(return_value=mock_resp)
        from app.services.ai.decompose_service import decompose_if_complex
        result = await decompose_if_complex(QUESTION, db)

    for sub in result:
        assert sub["session_id"] == "sess-001"
        assert sub["anon_id"] == "anon-001"
        assert sub["cluster_id"] is None
