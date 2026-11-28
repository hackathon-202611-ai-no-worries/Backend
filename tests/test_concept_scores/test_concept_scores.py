import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

SCORE_DATA = {
    "professor_id": "prof-001",
    "unit_id": "unit-001",
    "question_count": 10,
    "unique_student_count": 5,
    "unresolved_ratio": 0.3,
    "score": 70.0,
    "updated_at": "2026-11-29T10:00:00+00:00",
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
async def test_get_concept_scores(client):
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([_make_doc(True, SCORE_DATA)]))

    with patch("app.api.v1.professors.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value = mock_query
        resp = await client.get("/api/v1/professors/me/concept-scores", headers=HEADERS)

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert len(data) == 1
    assert data[0]["unit_id"] == "unit-001"
    assert data[0]["score"] == 70.0


@pytest.mark.asyncio
async def test_get_concept_scores_empty(client):
    mock_query = MagicMock()
    mock_query.stream = MagicMock(return_value=aiter([]))

    with patch("app.api.v1.professors.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value = mock_query
        resp = await client.get("/api/v1/professors/me/concept-scores", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == []


@pytest.mark.asyncio
async def test_get_concept_scores_unauthorized(client):
    resp = await client.get("/api/v1/professors/me/concept-scores")
    assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_accumulate_concept_scores():
    db = MagicMock()

    clusters = [{"id": "c-001", "unit_id": "unit-001"}]
    questions = [
        {"anon_id": "a-1", "status": "ANSWERED", "upvote_count": 2},
        {"anon_id": "a-2", "status": "OPEN", "upvote_count": 1},
    ]

    def aiter_items(items):
        async def _gen():
            for item in items:
                doc = MagicMock()
                doc.to_dict.return_value = item
                yield doc
        return _gen()

    def where_side(*args, **kwargs):
        mock_q = MagicMock()
        if args and args[0] == "session_id":
            mock_q.stream = MagicMock(return_value=aiter_items(clusters))
        else:
            mock_q.stream = MagicMock(return_value=aiter_items(questions))
        return mock_q

    db.collection.return_value.where.side_effect = where_side

    existing_doc = _make_doc(False)
    ref_mock = AsyncMock()
    ref_mock.get = AsyncMock(return_value=existing_doc)
    ref_mock.set = AsyncMock()
    db.collection.return_value.document.return_value = ref_mock

    from app.services.concept_score_service import accumulate_concept_scores
    await accumulate_concept_scores("sess-001", "prof-001", db)

    ref_mock.set.assert_called_once()
    saved = ref_mock.set.call_args[0][0]
    assert saved["unit_id"] == "unit-001"
    assert saved["question_count"] == 2
    assert saved["unresolved_ratio"] == 0.5
    assert saved["score"] == 50.0
