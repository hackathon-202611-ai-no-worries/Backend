import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "테스트 수업",
    "status": "ENDED",
    "participant_count": 10,
}

REPORT_DATA = {
    "session_id": "sess-001",
    "title": "테스트 수업",
    "ended_at": "2026-11-29T11:00:00+00:00",
    "participant_count": 10,
    "question_count": 5,
    "ai_failed_count": 1,
    "top_clusters": [],
    "created_at": "2026-11-29T11:00:00+00:00",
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
async def test_get_report(client):
    session_doc = _make_doc(True, SESSION_DATA)
    report_doc = _make_doc(True, REPORT_DATA)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        def collection_side(col_name):
            col_mock = MagicMock()
            if col_name == "sessions":
                col_mock.document.return_value.get = AsyncMock(return_value=session_doc)
            else:
                col_mock.document.return_value.get = AsyncMock(return_value=report_doc)
            return col_mock

        db.collection.side_effect = collection_side
        resp = await client.get("/api/v1/sessions/sess-001/report", headers=HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"]["session_id"] == "sess-001"
    assert resp.json()["data"]["question_count"] == 5


@pytest.mark.asyncio
async def test_get_report_not_found(client):
    session_doc = _make_doc(True, SESSION_DATA)
    report_doc = _make_doc(False)

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value

        def collection_side(col_name):
            col_mock = MagicMock()
            if col_name == "sessions":
                col_mock.document.return_value.get = AsyncMock(return_value=session_doc)
            else:
                col_mock.document.return_value.get = AsyncMock(return_value=report_doc)
            return col_mock

        db.collection.side_effect = collection_side
        resp = await client.get("/api/v1/sessions/sess-001/report", headers=HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_report_forbidden(client):
    session_doc = _make_doc(True, {**SESSION_DATA, "professor_id": "other-prof"})

    with patch("app.api.v1.sessions.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        resp = await client.get("/api/v1/sessions/sess-001/report", headers=HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_report_service():
    from datetime import timezone
    from app.services.report_service import create_session_report

    db = MagicMock()

    questions = [
        {"ai_status": "DONE"},
        {"ai_status": "FAILED"},
        {"ai_status": "DONE"},
    ]
    clusters = [
        {"id": "c-1", "title": "클러스터1", "confusion_score": 80, "question_count": 2},
        {"id": "c-2", "title": "클러스터2", "confusion_score": 50, "question_count": 1},
    ]

    def aiter_items(items):
        async def _gen():
            for item in items:
                doc = MagicMock()
                doc.to_dict.return_value = item
                yield doc
        return _gen()

    call_count = [0]

    def where_side(*args, **kwargs):
        mock_q = MagicMock()
        if call_count[0] == 0:
            mock_q.stream = MagicMock(return_value=aiter_items(questions))
        else:
            mock_q.stream = MagicMock(return_value=aiter_items(clusters))
        call_count[0] += 1
        return mock_q

    db.collection.return_value.where.side_effect = where_side
    ref_mock = AsyncMock()
    ref_mock.set = AsyncMock()
    db.collection.return_value.document.return_value = ref_mock

    from datetime import datetime
    ended_at = datetime(2026, 11, 29, 11, 0, 0, tzinfo=timezone.utc)
    report = await create_session_report("sess-001", SESSION_DATA, ended_at, db)

    assert report["question_count"] == 3
    assert report["ai_failed_count"] == 1
    assert report["top_clusters"][0]["cluster_id"] == "c-1"
    ref_mock.set.assert_called_once()
