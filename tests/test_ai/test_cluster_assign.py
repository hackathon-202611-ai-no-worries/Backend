"""클러스터 배정 견고성 테스트
- AI 응답 파싱 실패 후 재시도해도 클러스터는 한 번만 생성
- AI가 지어낸 cluster_id / 모르는 question_id / 빠뜨린 질문 처리
- 목록에 없는 unit_id는 버림
- 텍스트 블록 없는 응답(사고 토큰으로 max_tokens 소진)은 파싱 에러
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.ai._common import AIResponseError, extract_json

QUESTIONS = [
    {"id": "q-1", "content": "스택 pop 순서"},
    {"id": "q-2", "content": "스택이 LIFO인 이유"},
    {"id": "q-3", "content": "재귀 기저 조건"},
]


def _resp(payload) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    r = MagicMock()
    r.content = [block]
    return r


def _aiter(items):
    async def gen():
        for i in items:
            yield i
    return gen()


class FakeDB:
    """collection/document 호출을 기록하는 최소 Firestore 대역."""

    def __init__(self, existing_clusters=(), unit_ids=()):
        self.sets: list[tuple[str, str, dict]] = []
        self.updates: list[tuple[str, str, dict]] = []
        self._existing = list(existing_clusters)
        self._unit_ids = list(unit_ids)

    def collection(self, col):
        db = self
        c = MagicMock()

        def document(doc_id):
            d = MagicMock()

            async def get():
                doc = MagicMock()
                if col == "sessions":
                    doc.exists = True
                    doc.to_dict.return_value = {"id": doc_id, "unit_ids": db._unit_ids}
                elif col == "units" and doc_id in db._unit_ids:
                    doc.exists = True
                    doc.to_dict.return_value = {"id": doc_id, "title": doc_id}
                else:
                    doc.exists = False
                return doc

            async def set_(data):
                db.sets.append((col, doc_id, data))

            async def update(data):
                db.updates.append((col, doc_id, data))

            d.get = get
            d.set = set_
            d.update = update
            return d

        c.document.side_effect = document

        def where(*_a, **_k):
            w = MagicMock()
            docs = []
            if col == "clusters":
                for cl in db._existing:
                    m = MagicMock()
                    m.id = cl["id"]
                    m.to_dict.return_value = cl
                    docs.append(m)
            w.stream = lambda: _aiter(docs)
            return w

        c.where.side_effect = where
        return c

    def question_updates(self):
        return {doc_id: data for col, doc_id, data in self.updates if col == "questions"}

    def created_clusters(self):
        return [data for col, _, data in self.sets if col == "clusters"]


async def _run(db, responses):
    with patch("app.services.ai.cluster_service._client") as client, \
         patch("app.services.ai.cluster_service.recalculate", new=AsyncMock()) as recalc, \
         patch("app.services.ai.cluster_service.publish", new=AsyncMock()):
        client.messages.create = AsyncMock(side_effect=responses)
        from app.services.ai.cluster_service import cluster_questions
        await cluster_questions("sess-1", QUESTIONS, db)
        return client.messages.create.await_count, recalc


@pytest.mark.asyncio
async def test_retry_after_bad_json_creates_cluster_once():
    db = FakeDB()
    good = {"assignments": [
        {"question_id": "q-1", "cluster_id": "NEW", "new_cluster_title": "스택 순서", "new_cluster_summary": "s"},
        {"question_id": "q-2", "cluster_id": "NEW", "new_cluster_title": "스택 순서", "new_cluster_summary": "s"},
        {"question_id": "q-3", "cluster_id": "NEW", "new_cluster_title": "기저 조건", "new_cluster_summary": "s"},
    ]}
    calls, recalc = await _run(db, [_resp("죄송합니다 {깨진 json"), _resp(good)])

    assert calls == 2
    titles = sorted(c["title"] for c in db.created_clusters())
    assert titles == ["기저 조건", "스택 순서"]  # 재시도했지만 중복 생성 없음
    qu = db.question_updates()
    assert qu["q-1"]["cluster_id"] == qu["q-2"]["cluster_id"] != qu["q-3"]["cluster_id"]
    assert recalc.await_count == 2  # 클러스터당 1회


@pytest.mark.asyncio
async def test_hallucinated_ids_and_missing_questions():
    db = FakeDB(existing_clusters=[{"id": "cl-real", "session_id": "sess-1", "title": "스택", "summary": ""}])
    payload = {"assignments": [
        {"question_id": "q-1", "cluster_id": "cl-real"},
        {"question_id": "q-ghost", "cluster_id": "cl-real"},          # 모르는 질문 → 무시
        {"question_id": "q-2", "cluster_id": "cl-made-up"},           # 지어낸 id, 제목 없음 → 배정 실패
        # q-3 누락
    ]}
    await _run(db, [_resp(payload)])

    qu = db.question_updates()
    assert qu["q-1"] == {"cluster_id": "cl-real", "ai_status": "DONE"}
    assert qu["q-2"] == {"ai_status": "FAILED"}
    assert qu["q-3"] == {"ai_status": "FAILED"}
    assert "q-ghost" not in qu
    assert db.created_clusters() == []


@pytest.mark.asyncio
async def test_made_up_id_with_title_becomes_new_cluster():
    db = FakeDB()
    payload = {"assignments": [
        {"question_id": q["id"], "cluster_id": "cluster-999", "new_cluster_title": "스택", "new_cluster_summary": ""}
        for q in QUESTIONS
    ]}
    await _run(db, [_resp(payload)])

    assert len(db.created_clusters()) == 1
    assert all(u["ai_status"] == "DONE" for u in db.question_updates().values())


@pytest.mark.asyncio
async def test_unknown_unit_id_dropped():
    db = FakeDB(unit_ids=["unit-ok"])
    payload = {"assignments": [
        {"question_id": "q-1", "cluster_id": "NEW", "new_cluster_title": "A", "unit_id": "unit-ok"},
        {"question_id": "q-2", "cluster_id": "NEW", "new_cluster_title": "B", "unit_id": "unit-fake"},
        {"question_id": "q-3", "cluster_id": "NEW", "new_cluster_title": "C", "unit_id": None},
    ]}
    await _run(db, [_resp(payload)])

    units = {c["title"]: c["unit_id"] for c in db.created_clusters()}
    assert units == {"A": "unit-ok", "B": None, "C": None}


def test_extract_json_without_text_block():
    r = MagicMock()
    thinking = MagicMock()
    thinking.type = "thinking"
    r.content = [thinking]
    r.stop_reason = "max_tokens"
    with pytest.raises(AIResponseError, match="max_tokens"):
        extract_json(r)


def test_extract_json_strips_fence():
    assert extract_json(_resp('```json\n{"a": 1}\n```')) == {"a": 1}
