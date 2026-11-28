import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

CURRENT_SESSION = {
    "id": "sess-002",
    "professor_id": "prof-001",
    "title": "현재 수업",
    "status": "READY",
    "created_at": "2026-11-29T12:00:00+00:00",
}

PREV_SESSION = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "이전 수업",
    "status": "ENDED",
    "created_at": "2026-11-28T10:00:00+00:00",
}

SCORES = [
    {"professor_id": "prof-001", "unit_id": "unit-001", "score": 40.0},
    {"professor_id": "prof-001", "unit_id": "unit-002", "score": 60.0},
    {"professor_id": "prof-001", "unit_id": "unit-003", "score": 30.0},
    {"professor_id": "prof-001", "unit_id": "unit-004", "score": 80.0},
]

UNIT_TITLES = {
    "unit-001": "자료구조",
    "unit-002": "알고리즘",
    "unit-003": "운영체제",
    "unit-004": "네트워크",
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
async def test_get_prior_concepts(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, CURRENT_SESSION)
        )

        call_count = [0]

        def where_side(*args, **kwargs):
            mock_q = MagicMock()
            if call_count[0] == 0:
                # sessions where professor_id + status=ENDED
                mock_q.where.return_value.stream = MagicMock(return_value=aiter([_make_doc(True, PREV_SESSION)]))
                mock_q.stream = MagicMock(return_value=aiter([_make_doc(True, PREV_SESSION)]))
            elif call_count[0] == 1:
                # concept_scores
                mock_q.stream = MagicMock(return_value=aiter([_make_doc(True, s) for s in SCORES]))
            call_count[0] += 1
            return mock_q

        # sessions.where().where() chain
        sessions_col = MagicMock()
        sessions_col.document.return_value.get = AsyncMock(return_value=_make_doc(True, CURRENT_SESSION))
        sessions_col.where.return_value.where.return_value.stream = MagicMock(
            return_value=aiter([_make_doc(True, PREV_SESSION)])
        )

        scores_col = MagicMock()
        scores_col.where.return_value.stream = MagicMock(
            return_value=aiter([_make_doc(True, s) for s in SCORES])
        )

        def unit_doc_side(unit_id):
            doc_mock = MagicMock()
            doc_mock.get = AsyncMock(return_value=_make_doc(True, {"title": UNIT_TITLES.get(unit_id, "")}))
            return doc_mock

        units_col = MagicMock()
        units_col.document.side_effect = unit_doc_side

        def collection_side(col_name):
            if col_name == "sessions":
                return sessions_col
            elif col_name == "concept_scores":
                return scores_col
            elif col_name == "units":
                return units_col
            return MagicMock()

        db.collection.side_effect = collection_side

        resp = await client.get("/api/v1/sessions/sess-002/prior-concepts", headers=HEADERS)

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert len(data) == 3
    # 낮은 score 순 (30, 40, 60)
    assert data[0]["score"] == 30.0
    assert data[0]["unit_id"] == "unit-003"


@pytest.mark.asyncio
async def test_get_prior_concepts_no_prev_session(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        sessions_col = MagicMock()
        sessions_col.document.return_value.get = AsyncMock(return_value=_make_doc(True, CURRENT_SESSION))
        sessions_col.where.return_value.where.return_value.stream = MagicMock(return_value=aiter([]))

        db.collection.side_effect = lambda col: sessions_col if col == "sessions" else MagicMock()

        resp = await client.get("/api/v1/sessions/sess-002/prior-concepts", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == []


@pytest.mark.asyncio
async def test_get_prior_concepts_forbidden(client):
    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, {**CURRENT_SESSION, "professor_id": "other"})
        )
        resp = await client.get("/api/v1/sessions/sess-002/prior-concepts", headers=HEADERS)

    assert resp.status_code == 403
