"""질문 분석(필터+분해+클러스터 배정 단일 호출) 테스트
- AI 응답 파싱 실패 후 재시도해도 클러스터는 한 번만 생성, AI 호출은 배치당 1회
- 차단: HIDDEN + 작성자에게만 question.blocked
- 복합 질문: 하위 질문 생성·배정, 원 질문 숨김, question.decomposed (anon_id 미포함)
- AI가 지어낸 cluster_id / 모르는 question_id / 빠뜨린 질문 처리
- 목록에 없는 unit_id는 버림
- 텍스트 블록 없는 응답은 파싱 에러
"""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.ai._common import AIResponseError, extract_json

QUESTIONS = [
    {"id": "q-1", "content": "스택 pop 순서", "anon_id": "anon-1"},
    {"id": "q-2", "content": "스택이 LIFO인 이유", "anon_id": "anon-2"},
    {"id": "q-3", "content": "재귀 기저 조건", "anon_id": "anon-3"},
]


def _resp(payload) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    r = MagicMock()
    r.content = [block]
    return r


def _part(cluster_id="NEW", title=None, unit_id=None, content="질문"):
    p = {"content": content, "cluster_id": cluster_id, "unit_id": unit_id}
    if title:
        p.update(new_cluster_title=title, new_cluster_summary="요약")
    return p


def _single(qid, **kw):
    return {"question_id": qid, "blocked": False, "parts": [_part(**kw)]}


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

            d.get, d.set, d.update = get, set_, update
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

    def created(self, col):
        return [data for c, _, data in self.sets if c == col]


async def _run(db, responses):
    with patch("app.services.ai.cluster_service._client") as client, \
         patch("app.services.ai.cluster_service.recalculate_session", new=AsyncMock()) as recalc, \
         patch("app.services.ai.cluster_service.publish", new=AsyncMock()) as publish:
        client.messages.create = AsyncMock(side_effect=responses)
        from app.services.ai.cluster_service import analyze_batch
        await analyze_batch("sess-1", QUESTIONS, db)
        return client.messages.create.await_count, recalc, publish


def _events(publish):
    return [(c.args[1], c.kwargs) for c in publish.call_args_list]


@pytest.mark.asyncio
async def test_single_ai_call_and_retry_creates_cluster_once():
    db = FakeDB()
    good = {"results": [
        _single("q-1", title="스택 순서"),
        _single("q-2", title="스택 순서"),
        _single("q-3", title="기저 조건"),
    ]}
    calls, recalc, _ = await _run(db, [_resp("죄송합니다 {깨진 json"), _resp(good)])

    assert calls == 2  # 깨진 응답 1회 + 성공 1회 (필터·분해를 따로 부르지 않음)
    assert sorted(c["title"] for c in db.created("clusters")) == ["기저 조건", "스택 순서"]
    qu = db.question_updates()
    assert qu["q-1"]["cluster_id"] == qu["q-2"]["cluster_id"] != qu["q-3"]["cluster_id"]
    recalc.assert_awaited_once_with("sess-1", db)  # 회차 전체 1회 재계산


@pytest.mark.asyncio
async def test_blocked_question_hidden_and_author_only_event():
    db = FakeDB()
    payload = {"results": [
        {"question_id": "q-1", "blocked": True, "parts": []},
        _single("q-2", title="스택"),
        _single("q-3", title="스택"),
    ]}
    _, _, publish = await _run(db, [_resp(payload)])

    assert db.question_updates()["q-1"] == {"status": "HIDDEN", "ai_status": "DONE"}
    blocked = [(e, kw) for e, kw in _events(publish) if e["event"] == "question.blocked"]
    assert len(blocked) == 1
    assert blocked[0][0]["data"] == {"questionId": "q-1", "reason": "부적절한 내용"}
    assert blocked[0][1]["only_to"] == "anon-1"


@pytest.mark.asyncio
async def test_compound_question_is_decomposed():
    db = FakeDB()
    payload = {"results": [
        {"question_id": "q-1", "blocked": False, "parts": [
            _part(title="스택", content="스택은 언제 쓰나요?"),
            _part(title="재귀", content="재귀는 왜 느린가요?"),
        ]},
        _single("q-2", title="스택"),
        _single("q-3", title="재귀"),
    ]}
    _, _, publish = await _run(db, [_resp(payload)])

    subs = db.created("questions")
    assert [s["content"] for s in subs] == ["스택은 언제 쓰나요?", "재귀는 왜 느린가요?"]
    assert all(s["parent_question_id"] == "q-1" and s["anon_id"] == "anon-1" for s in subs)
    assert all(s["ai_status"] == "DONE" and s["cluster_id"] for s in subs)
    assert db.question_updates()["q-1"] == {"status": "HIDDEN", "ai_status": "DONE"}
    # 하위 질문이 같은 배치의 같은 주제 클러스터에 합류 (클러스터는 2개만)
    assert len(db.created("clusters")) == 2

    decomposed = [e for e, _ in _events(publish) if e["event"] == "question.decomposed"]
    assert len(decomposed) == 1
    data = decomposed[0]["data"]
    assert data["parentQuestionId"] == "q-1" and len(data["questions"]) == 2
    assert "anon" not in json.dumps(data)


@pytest.mark.asyncio
async def test_hallucinated_ids_and_missing_questions():
    db = FakeDB(existing_clusters=[{"id": "cl-real", "session_id": "sess-1", "title": "스택", "summary": ""}])
    payload = {"results": [
        _single("q-1", cluster_id="cl-real"),
        _single("q-ghost", cluster_id="cl-real"),  # 모르는 질문 → 무시
        _single("q-2", cluster_id="cl-made-up"),   # 지어낸 id, 제목 없음 → 배정 실패
        # q-3 누락
    ]}
    await _run(db, [_resp(payload)])

    qu = db.question_updates()
    assert qu["q-1"] == {"cluster_id": "cl-real", "ai_status": "DONE"}
    assert qu["q-2"] == {"ai_status": "FAILED"}
    assert qu["q-3"] == {"ai_status": "FAILED"}
    assert "q-ghost" not in qu
    assert db.created("clusters") == []


@pytest.mark.asyncio
async def test_made_up_id_with_title_becomes_new_cluster():
    db = FakeDB()
    payload = {"results": [_single(q["id"], cluster_id="cluster-999", title="스택") for q in QUESTIONS]}
    await _run(db, [_resp(payload)])

    assert len(db.created("clusters")) == 1
    assert all(u["ai_status"] == "DONE" for u in db.question_updates().values())


@pytest.mark.asyncio
async def test_unknown_unit_id_dropped():
    db = FakeDB(unit_ids=["unit-ok"])
    payload = {"results": [
        _single("q-1", title="A", unit_id="unit-ok"),
        _single("q-2", title="B", unit_id="unit-fake"),
        _single("q-3", title="C"),
    ]}
    await _run(db, [_resp(payload)])

    units = {c["title"]: c["unit_id"] for c in db.created("clusters")}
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
