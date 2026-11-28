import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "테스트 수업",
    "unit_ids": [],
    "scheduled_at": "2026-11-29T10:00:00+00:00",
    "status": "READY",
    "join_code": "ABC123",
    "join_url": "http://localhost:3000/j/ABC123",
    "created_at": "2026-11-29T09:00:00+00:00",
    "participant_count": 0,
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


@pytest.mark.asyncio
async def test_create_session(client):
    mock_ref = AsyncMock()
    mock_ref.set = AsyncMock()

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.post("/api/v1/sessions", json={
            "title": "테스트 수업",
            "unit_ids": [],
            "scheduled_at": "2026-11-29T10:00:00Z",
        }, headers=HEADERS)

    assert resp.status_code == 201
    body = resp.json()
    assert body["success"] is True
    assert "join_code" in body["data"]


@pytest.mark.asyncio
async def test_start_session(client):
    doc = _make_doc(True, SESSION_DATA)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)
    mock_ref.update = AsyncMock()

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.patch("/api/v1/sessions/sess-001/start", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_start_session_not_ready(client):
    data = {**SESSION_DATA, "status": "ACTIVE"}
    doc = _make_doc(True, data)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.patch("/api/v1/sessions/sess-001/start", headers=HEADERS)

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_end_session(client):
    data = {**SESSION_DATA, "status": "ACTIVE"}
    doc = _make_doc(True, data)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)
    mock_ref.update = AsyncMock()

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock):
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.patch("/api/v1/sessions/sess-001/end", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "ENDED"


@pytest.mark.asyncio
async def test_start_session_forbidden(client):
    data = {**SESSION_DATA, "professor_id": "other-prof"}
    doc = _make_doc(True, data)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.patch("/api/v1/sessions/sess-001/start", headers=HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_join_session_success(client):
    doc = MagicMock()
    doc.to_dict.return_value = SESSION_DATA

    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([doc]))

    part_ref = MagicMock()
    part_ref.set = AsyncMock()
    sess_ref = MagicMock()
    sess_ref.update = AsyncMock()
    sess_ref.collection.return_value.document.return_value = part_ref

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.limit.return_value = mock_query
        db.collection.return_value.document.return_value = sess_ref
        resp = await client.post("/api/v1/sessions/join", json={"join_code": "ABC123"})

    assert resp.status_code == 200
    body = resp.json()
    assert "anon_token" in body["data"]
    assert "nickname" in body["data"]


@pytest.mark.asyncio
async def test_join_session_invalid_code(client):
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([]))

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.limit.return_value = mock_query
        resp = await client.post("/api/v1/sessions/join", json={"join_code": "WRONG1"})

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_sessions(client):
    doc1 = _make_doc(True, SESSION_DATA)
    doc2 = _make_doc(True, {**SESSION_DATA, "id": "sess-002", "title": "두번째 수업"})

    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([doc1, doc2]))

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.order_by.return_value = mock_query
        resp = await client.get("/api/v1/sessions", headers=HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert len(body["data"]) == 2


@pytest.mark.asyncio
async def test_list_sessions_empty(client):
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([]))

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.order_by.return_value = mock_query
        resp = await client.get("/api/v1/sessions", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == []


@pytest.mark.asyncio
async def test_get_session(client):
    doc = _make_doc(True, SESSION_DATA)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/sessions/sess-001", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["id"] == "sess-001"


@pytest.mark.asyncio
async def test_get_session_not_found(client):
    doc = _make_doc(False)
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/sessions/no-such", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_session_forbidden(client):
    doc = _make_doc(True, {**SESSION_DATA, "professor_id": "other-prof"})
    mock_ref = AsyncMock()
    mock_ref.get = AsyncMock(return_value=doc)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value = mock_ref
        resp = await client.get("/api/v1/sessions/sess-001", headers=HEADERS)

    assert resp.status_code == 403


def aiter(iterable):
    async def _gen():
        for item in iterable:
            yield item
    return _gen()
