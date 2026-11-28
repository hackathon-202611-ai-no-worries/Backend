import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

UNIT_DATA = {
    "id": "unit-001",
    "professor_id": "prof-001",
    "title": "자료구조",
    "description": "배열, 연결리스트",
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


@pytest.mark.asyncio
async def test_create_supplement(client):
    unit_doc = _make_doc(True, UNIT_DATA)
    job_ref = AsyncMock()
    job_ref.set = AsyncMock()

    with patch("app.api.v1.units.routes.get_db") as mock_get_db, \
         patch("app.api.v1.units.routes.asyncio.create_task", side_effect=lambda coro: coro.close()):
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=unit_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()
        resp = await client.post("/api/v1/units/unit-001/supplement", headers=HEADERS)

    assert resp.status_code == 202
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["type"] == "SUPPLEMENT"
    assert "job_id" in body["data"]


@pytest.mark.asyncio
async def test_create_supplement_not_found(client):
    unit_doc = _make_doc(False)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=unit_doc)
        resp = await client.post("/api/v1/units/no-such/supplement", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_supplement_forbidden(client):
    unit_doc = _make_doc(True, {**UNIT_DATA, "professor_id": "other-prof"})

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=unit_doc)
        resp = await client.post("/api/v1/units/unit-001/supplement", headers=HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_supplement_service():
    import json
    from unittest.mock import MagicMock, AsyncMock, patch

    content_block = MagicMock()
    content_block.type = "text"
    content_block.text = json.dumps({
        "explanation": "보충 설명 텍스트",
        "examples": ["예시 1", "예시 2"],
        "check_question": "확인 문제",
    })
    mock_resp = MagicMock()
    mock_resp.content = [content_block]

    with patch("app.services.ai.supplement_service._client") as mock_client:
        mock_client.messages.create = AsyncMock(return_value=mock_resp)
        from app.services.ai.supplement_service import generate_supplement
        result = await generate_supplement("자료구조", "배열, 연결리스트")

    assert result["explanation"] == "보충 설명 텍스트"
    assert len(result["examples"]) == 2
    assert result["check_question"] == "확인 문제"
