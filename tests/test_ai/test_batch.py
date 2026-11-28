"""
#8: AI 배치 처리 및 필터 테스트 (FEAT-023, FEAT-020)
- 질문 3개 도달 시 배치 처리 트리거
- 3초 타임아웃 배치 처리 트리거
- 필터 차단 시 question.blocked WS 발행, 상태 HIDDEN
- AI 3회 실패 시 ai_status: FAILED
- 필터 통과한 질문만 클러스터링으로 전달
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_q_doc(q: dict):
    doc = MagicMock()
    doc.exists = True
    doc.to_dict.return_value = q
    return doc


QUESTIONS = [
    {
        "id": f"q-00{i}",
        "session_id": "sess-001",
        "anon_id": f"anon-00{i}",
        "content": f"질문{i}",
        "status": "OPEN",
        "ai_status": "PENDING",
    }
    for i in range(1, 4)
]


@pytest.mark.asyncio
async def test_batch_trigger_on_size():
    """질문 3개 도달 시 _process_batch 호출"""
    with patch("app.workers.ai_batch._process_batch", new_callable=AsyncMock) as mock_process:
        from app.workers import ai_batch
        ai_batch._queue.clear()
        ai_batch._timers.clear()

        for q in QUESTIONS:
            await ai_batch.enqueue_question("sess-001", q["id"])

        await asyncio.sleep(0.05)
        mock_process.assert_called_once()
        args = mock_process.call_args[0]
        assert args[0] == "sess-001"
        assert len(args[1]) == 3


@pytest.mark.asyncio
async def test_batch_trigger_on_timeout():
    """타임아웃 경과 시 배치 처리 트리거"""
    with patch("app.workers.ai_batch._process_batch", new_callable=AsyncMock) as mock_process, \
         patch("app.workers.ai_batch.settings") as mock_settings:
        mock_settings.AI_BATCH_SIZE = 10
        mock_settings.AI_BATCH_TIMEOUT_SEC = 0.1

        from app.workers import ai_batch
        ai_batch._queue.clear()
        ai_batch._timers.clear()

        await ai_batch.enqueue_question("sess-002", "q-timeout-1")
        await asyncio.sleep(0.3)

        mock_process.assert_called_once()
        args = mock_process.call_args[0]
        assert args[0] == "sess-002"
        assert "q-timeout-1" in args[1]


@pytest.mark.asyncio
async def test_filter_blocks_question():
    """필터 차단 시 status=HIDDEN, ai_status=DONE, question.blocked WS 발행"""
    q = QUESTIONS[0]
    q_doc = _make_q_doc(q)
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=q_doc)
    q_ref.update = AsyncMock()

    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, return_value={"q-001": True}), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock), \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock) as mock_publish:

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        q_ref.update.assert_called_once_with({"status": "HIDDEN", "ai_status": "DONE"})
        mock_publish.assert_called_once()
        event = mock_publish.call_args[0][1]
        assert event["event"] == "question.blocked"
        assert event["data"]["question_id"] == "q-001"


@pytest.mark.asyncio
async def test_filter_ai_failure_sets_failed():
    """필터 AI 3회 실패 시 ai_status: FAILED"""
    q = QUESTIONS[0]
    q_doc = _make_q_doc(q)
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=q_doc)
    q_ref.update = AsyncMock()

    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, side_effect=Exception("AI error")):

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        q_ref.update.assert_called_with({"ai_status": "FAILED"})


@pytest.mark.asyncio
async def test_visible_questions_go_to_clustering():
    """필터 통과한 질문만 cluster_questions에 전달"""
    questions = [
        {"id": "q-001", "session_id": "sess-001", "anon_id": "anon-1", "content": "질문1", "status": "OPEN", "ai_status": "PENDING"},
        {"id": "q-002", "session_id": "sess-001", "anon_id": "anon-2", "content": "질문2", "status": "OPEN", "ai_status": "PENDING"},
    ]

    def _make_ref(qid):
        ref = AsyncMock()
        ref.get = AsyncMock(return_value=_make_q_doc(next(q for q in questions if q["id"] == qid)))
        ref.update = AsyncMock()
        return ref

    mock_db = MagicMock()
    mock_db.collection.return_value.document.side_effect = _make_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, return_value={"q-001": True, "q-002": False}), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock) as mock_cluster, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock):

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001", "q-002"])

        mock_cluster.assert_called_once()
        _, visible, _ = mock_cluster.call_args[0]
        assert len(visible) == 1
        assert visible[0]["id"] == "q-002"
