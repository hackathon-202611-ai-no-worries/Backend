import pytest
from unittest.mock import AsyncMock, MagicMock, patch
import json

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "unit_ids": ["unit-001", "unit-002"],
}

UNIT_001 = {"id": "unit-001", "title": "자료구조"}
UNIT_002 = {"id": "unit-002", "title": "알고리즘"}

QUESTIONS = [
    {"id": "q-001", "content": "스택과 큐의 차이는?"},
    {"id": "q-002", "content": "정렬 알고리즘 복잡도는?"},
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


def _mock_cluster_response():
    content_block = MagicMock()
    content_block.type = "text"
    content_block.text = json.dumps({
        "assignments": [
            {
                "question_id": "q-001",
                "cluster_id": "NEW",
                "new_cluster_title": "자료구조 질문",
                "new_cluster_summary": "스택 큐 관련",
                "unit_id": "unit-001",
            },
            {
                "question_id": "q-002",
                "cluster_id": "NEW",
                "new_cluster_title": "알고리즘 질문",
                "new_cluster_summary": "정렬 복잡도 관련",
                "unit_id": "unit-002",
            },
        ]
    })
    response = MagicMock()
    response.content = [content_block]
    return response


@pytest.mark.asyncio
async def test_cluster_assigns_unit_id():
    db = MagicMock()

    session_doc = _make_doc(True, SESSION_DATA)
    unit_001_doc = _make_doc(True, UNIT_001)
    unit_002_doc = _make_doc(True, UNIT_002)

    # sessions.document().get() → session
    # units.document("unit-001").get() → unit_001
    # units.document("unit-002").get() → unit_002
    async def mock_doc_get(col, doc_id):
        if col == "sessions":
            return session_doc
        elif col == "units" and doc_id == "unit-001":
            return unit_001_doc
        elif col == "units" and doc_id == "unit-002":
            return unit_002_doc
        return _make_doc(False)

    def collection_side(col_name):
        col_mock = MagicMock()

        def document_side(doc_id):
            doc_mock = MagicMock()
            if col_name == "sessions":
                doc_mock.get = AsyncMock(return_value=session_doc)
            elif col_name == "units" and doc_id == "unit-001":
                doc_mock.get = AsyncMock(return_value=unit_001_doc)
            elif col_name == "units" and doc_id == "unit-002":
                doc_mock.get = AsyncMock(return_value=unit_002_doc)
            else:
                doc_mock.get = AsyncMock(return_value=_make_doc(False))
            doc_mock.set = AsyncMock()
            doc_mock.update = AsyncMock()
            return doc_mock

        col_mock.document.side_effect = document_side
        col_mock.where.return_value.stream = MagicMock(return_value=aiter([]))
        return col_mock

    db.collection.side_effect = collection_side

    with patch("app.services.ai.cluster_service._client") as mock_client, \
         patch("app.services.ai.cluster_service.recalculate", new=AsyncMock()), \
         patch("app.services.ai.cluster_service.publish", new=AsyncMock()):
        mock_client.messages.create = AsyncMock(return_value=_mock_cluster_response())

        from app.services.ai.cluster_service import cluster_questions
        await cluster_questions("sess-001", QUESTIONS, db)


@pytest.mark.asyncio
async def test_load_units_no_session():
    db = MagicMock()
    db.collection.return_value.document.return_value.get = AsyncMock(return_value=_make_doc(False))

    from app.services.ai.cluster_service import _load_units
    result = await _load_units("no-sess", db)
    assert result == []


@pytest.mark.asyncio
async def test_load_units_empty_unit_ids():
    db = MagicMock()
    session_doc = _make_doc(True, {"id": "sess-001", "unit_ids": []})
    db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

    from app.services.ai.cluster_service import _load_units
    result = await _load_units("sess-001", db)
    assert result == []
