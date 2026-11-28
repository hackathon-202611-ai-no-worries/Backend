import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import hash_password


PROFESSOR_DATA = {
    "id": "prof-001",
    "email": "prof@test.com",
    "password_hash": hash_password("correct_pw"),
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


@pytest.mark.asyncio
async def test_login_success(client):
    doc = _make_doc(True, PROFESSOR_DATA)
    mock_col = AsyncMock()
    mock_col.document.return_value.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.auth.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value = mock_col
        resp = await client.post("/api/v1/auth/login", json={
            "email": "prof@test.com",
            "password": "correct_pw",
        })

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "access_token" in body["data"]


@pytest.mark.asyncio
async def test_login_wrong_password(client):
    doc = _make_doc(True, PROFESSOR_DATA)
    mock_col = AsyncMock()
    mock_col.document.return_value.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.auth.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value = mock_col
        resp = await client.post("/api/v1/auth/login", json={
            "email": "prof@test.com",
            "password": "wrong_pw",
        })

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_email(client):
    doc = _make_doc(False)
    mock_col = AsyncMock()
    mock_col.document.return_value.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.auth.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value = mock_col
        resp = await client.post("/api/v1/auth/login", json={
            "email": "none@test.com",
            "password": "any_pw",
        })

    assert resp.status_code == 401
