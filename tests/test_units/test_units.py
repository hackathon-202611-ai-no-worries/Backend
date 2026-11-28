import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

UNIT_DATA = {
    "id": "unit-001",
    "professor_id": "prof-001",
    "title": "1장 자료구조",
    "description": "배열, 연결리스트",
    "created_at": "2026-11-29T10:00:00+00:00",
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


def aiter(iterable):
    async def _gen():
        for item in iterable:
            yield item
    return _gen()


@pytest.mark.asyncio
async def test_create_unit(client):
    mock_ref = AsyncMock()
    mock_ref.set = AsyncMock()

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.post("/api/v1/units", json={
            "title": "1장 자료구조",
            "description": "배열, 연결리스트",
        }, headers=HEADERS)

    assert resp.status_code == 201
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["title"] == "1장 자료구조"
    assert "id" in body["data"]


@pytest.mark.asyncio
async def test_create_unit_no_description(client):
    mock_ref = AsyncMock()
    mock_ref.set = AsyncMock()

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.post("/api/v1/units", json={"title": "2장"}, headers=HEADERS)

    assert resp.status_code == 201


@pytest.mark.asyncio
async def test_create_unit_empty_title(client):
    resp = await client.post("/api/v1/units", json={"title": ""}, headers=HEADERS)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_list_units(client):
    doc = _make_doc(True, UNIT_DATA)
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([doc]))

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.order_by.return_value = mock_query
        resp = await client.get("/api/v1/units", headers=HEADERS)

    assert resp.status_code == 200
    assert len(resp.json()["data"]) == 1


@pytest.mark.asyncio
async def test_list_units_empty(client):
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([]))

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.order_by.return_value = mock_query
        resp = await client.get("/api/v1/units", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == []


@pytest.mark.asyncio
async def test_get_unit(client):
    doc = _make_doc(True, UNIT_DATA)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/units/unit-001", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["id"] == "unit-001"


@pytest.mark.asyncio
async def test_get_unit_not_found(client):
    doc = _make_doc(False)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/units/no-such", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_unit_forbidden(client):
    doc = _make_doc(True, {**UNIT_DATA, "professor_id": "other-prof"})
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/units/unit-001", headers=HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_delete_unit(client):
    doc = _make_doc(True, UNIT_DATA)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)
    mock_ref.delete = AsyncMock()

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.delete("/api/v1/units/unit-001", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["deleted"] == "unit-001"


@pytest.mark.asyncio
async def test_delete_unit_not_found(client):
    doc = _make_doc(False)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.delete("/api/v1/units/no-such", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_unit_forbidden(client):
    doc = _make_doc(True, {**UNIT_DATA, "professor_id": "other-prof"})
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.units.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.delete("/api/v1/units/unit-001", headers=HEADERS)

    assert resp.status_code == 403
