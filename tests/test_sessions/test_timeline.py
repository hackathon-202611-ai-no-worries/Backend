import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "수업",
    "status": "ACTIVE",
}

QUESTIONS = [
    {"created_at": "2026-11-29T10:05:00+00:00"},
    {"created_at": "2026-11-29T10:05:30+00:00"},
    {"created_at": "2026-11-29T10:07:00+00:00"},
]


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
async def test_get_timeline(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        sessions_col = MagicMock()
        sessions_col.document.return_value.get = AsyncMock(return_value=_make_doc(True, SESSION_DATA))

        questions_col = MagicMock()
        questions_col.where.return_value.stream = MagicMock(
            return_value=aiter([_make_doc(True, q) for q in QUESTIONS])
        )

        db.collection.side_effect = lambda col: sessions_col if col == "sessions" else questions_col

        resp = await client.get("/api/v1/sessions/sess-001/timeline", headers=HEADERS)

    assert resp.status_code == 200
    data = resp.json()["data"]
    # 10:05 ~ 10:07 → 3개 버킷
    assert len(data) == 3
    minutes = [b["minute"] for b in data]
    assert "10:05" in minutes
    assert "10:06" in minutes  # 빈 구간 포함
    assert "10:07" in minutes
    # count 확인
    assert next(b["count"] for b in data if b["minute"] == "10:05") == 2
    assert next(b["count"] for b in data if b["minute"] == "10:06") == 0
    assert next(b["count"] for b in data if b["minute"] == "10:07") == 1


@pytest.mark.asyncio
async def test_get_timeline_empty(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        sessions_col = MagicMock()
        sessions_col.document.return_value.get = AsyncMock(return_value=_make_doc(True, SESSION_DATA))

        questions_col = MagicMock()
        questions_col.where.return_value.stream = MagicMock(return_value=aiter([]))

        db.collection.side_effect = lambda col: sessions_col if col == "sessions" else questions_col

        resp = await client.get("/api/v1/sessions/sess-001/timeline", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == []


@pytest.mark.asyncio
async def test_get_timeline_not_found(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=_make_doc(False))
        resp = await client.get("/api/v1/sessions/no-such/timeline", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_timeline_forbidden(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, {**SESSION_DATA, "professor_id": "other"})
        )
        resp = await client.get("/api/v1/sessions/sess-001/timeline", headers=HEADERS)

    assert resp.status_code == 403
