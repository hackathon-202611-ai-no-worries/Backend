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
    "status": "ACTIVE",
    "join_code": "ABC123",
    "join_url": "http://localhost:3000/j/ABC123",
    "created_at": "2026-11-29T09:00:00+00:00",
    "participant_count": 10,
}

QUESTIONS = [
    {"status": "ANSWERED", "ai_status": "DONE", "upvote_count": 3},
    {"status": "ANSWERED", "ai_status": "DONE", "upvote_count": 1},
    {"status": "OPEN", "ai_status": "PENDING", "upvote_count": 0},
    {"status": "OPEN", "ai_status": "FAILED", "upvote_count": 2},
]

CLUSTERS = [
    {"id": "c-1"},
    {"id": "c-2"},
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


def _make_query(items: list):
    mock_q = MagicMock()
    mock_q.stream = MagicMock(return_value=aiter([_make_doc(True, d) for d in items]))
    return mock_q


@pytest.mark.asyncio
async def test_get_session_stats(client):
    session_doc = _make_doc(True, SESSION_DATA)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.where.return_value.stream = MagicMock(
            side_effect=[aiter(QUESTIONS), aiter(CLUSTERS)]
        )
        # questions.where().stream, clusters.where().stream 순서대로
        q_query = MagicMock()
        q_query.stream = MagicMock(return_value=aiter([_make_doc(True, d) for d in QUESTIONS]))
        c_query = MagicMock()
        c_query.stream = MagicMock(return_value=aiter([_make_doc(True, d) for d in CLUSTERS]))
        db.collection.return_value.where.side_effect = [q_query, c_query]

        resp = await client.get("/api/v1/sessions/sess-001/stats", headers=HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    d = body["data"]
    assert d["participant_count"] == 10
    assert d["question_count"] == 4
    assert d["answered_count"] == 2
    assert d["answer_rate"] == 0.5
    assert d["upvote_count"] == 6
    assert d["cluster_count"] == 2
    assert d["ai_status"]["done"] == 2
    assert d["ai_status"]["pending"] == 1
    assert d["ai_status"]["failed"] == 1


@pytest.mark.asyncio
async def test_get_session_stats_not_found(client):
    doc = _make_doc(False)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value.get = AsyncMock(return_value=doc)
        resp = await client.get("/api/v1/sessions/no-such/stats", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_session_stats_forbidden(client):
    doc = _make_doc(True, {**SESSION_DATA, "professor_id": "other-prof"})

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        mock_get_db.return_value.collection.return_value.document.return_value.get = AsyncMock(return_value=doc)
        resp = await client.get("/api/v1/sessions/sess-001/stats", headers=HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_get_session_stats_empty(client):
    session_doc = _make_doc(True, SESSION_DATA)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        q_query = MagicMock()
        q_query.stream = MagicMock(return_value=aiter([]))
        c_query = MagicMock()
        c_query.stream = MagicMock(return_value=aiter([]))
        db.collection.return_value.where.side_effect = [q_query, c_query]

        resp = await client.get("/api/v1/sessions/sess-001/stats", headers=HEADERS)

    assert resp.status_code == 200
    d = resp.json()["data"]
    assert d["question_count"] == 0
    assert d["answer_rate"] == 0.0
    assert d["cluster_count"] == 0
