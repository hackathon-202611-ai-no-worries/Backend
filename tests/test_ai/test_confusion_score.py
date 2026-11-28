"""헷갈림 점수(POL-001) 테스트
- compute_score 순수 함수
- recalculate_session: 모든 클러스터를 최신 질문 수 기준으로 함께 계산 (갱신 전 값 사용 버그 회귀 방지)
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.confusion_score import compute_score, recalculate_session


def test_compute_score_formula():
    # reach 0.5, volume 1.0, unresolved 1.0 → 100*(0.25 + 0.3 + 0.2)
    assert compute_score(5, 10, 4, 4, 0, 4) == 75.0
    # 답변 절반 → unresolved 0.5
    assert compute_score(5, 10, 4, 4, 2, 4) == 65.0


def test_compute_score_bounds():
    assert compute_score(30, 10, 4, 4, 0, 4) == 100.0  # reach는 1을 넘지 않음
    assert compute_score(0, 0, 0, 0, 0, 0) == 20.0    # 0 나누기 없이 계산 (reach 0, volume 0, unresolved 1)


def _aiter(items):
    async def gen():
        for i in items:
            yield i
    return gen()


def _doc(id_, data):
    d = MagicMock()
    d.id = id_
    d.exists = True
    d.to_dict.return_value = data
    return d


@pytest.mark.asyncio
async def test_recalculate_session_uses_fresh_counts_for_all_clusters():
    # 저장된 question_count는 둘 다 0(갱신 전)이지만 실제 질문은 A 4개, B 2개
    clusters = [_doc("A", {"id": "A", "question_count": 0}), _doc("B", {"id": "B", "question_count": 0})]
    questions = (
        [{"id": f"a{i}", "cluster_id": "A", "anon_id": f"s{i}", "status": "OPEN"} for i in range(4)]
        + [{"id": f"b{i}", "cluster_id": "B", "anon_id": f"s{i}", "status": "OPEN"} for i in range(2)]
        + [{"id": "x", "cluster_id": None, "anon_id": "s9", "status": "OPEN"}]
    )
    upvotes = [{"question_id": "b0", "anon_id": "s7"}]
    updates = {}

    def collection(name):
        col = MagicMock()

        def where(field, op, value):
            w = MagicMock()
            if name == "clusters":
                w.stream = lambda: _aiter(clusters)
            elif name == "questions":
                w.stream = lambda: _aiter([_doc(q["id"], q) for q in questions])
            else:  # upvotes: question_id in [...]
                w.stream = lambda: _aiter([_doc("u", u) for u in upvotes if u["question_id"] in value])
            return w

        def document(doc_id):
            d = MagicMock()
            d.get = AsyncMock(return_value=_doc(doc_id, {"participant_count": 10}))

            async def update(data):
                updates[doc_id] = data
            d.update = update
            return d

        col.where.side_effect = where
        col.document.side_effect = document
        return col

    db = MagicMock()
    db.collection.side_effect = collection

    await recalculate_session("sess-1", db)

    assert updates["A"]["question_count"] == 4 and updates["B"]["question_count"] == 2
    assert updates["B"]["unique_student_count"] == 3  # 질문자 2 + 공감자 1
    # A: reach .4, volume 1, unresolved 1 → 70 / B: reach .3, volume .5, unresolved 1 → 50
    assert updates["A"]["confusion_score"] == 70.0
    assert updates["B"]["confusion_score"] == 50.0
