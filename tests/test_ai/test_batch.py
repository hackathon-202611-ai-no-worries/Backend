"""
#8: AI 배치 처리 및 필터 테스트 (FEAT-023, FEAT-020)
- 질문 3개 도달 시 배치 처리 트리거
- 3초 타임아웃 배치 처리 트리거
- 분석(필터+분해+배정) 최종 실패 시 ai_status: FAILED
- 이미 처리된 질문은 다시 분석하지 않음
- 재시도 불가 에러는 1회만 호출, 같은 세션 배치는 동시에 돌지 않음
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
async def test_non_retryable_error_not_retried():
    """인증 오류(401)처럼 재시도해도 소용없는 에러는 1번만 호출"""
    import anthropic
    import httpx
    from app.services.ai._common import with_retry

    resp = httpx.Response(401, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    err = anthropic.AuthenticationError("invalid x-api-key", response=resp, body=None)
    fn = AsyncMock(side_effect=err)

    with pytest.raises(anthropic.AuthenticationError):
        await with_retry(fn, label="test", attempts=3)
    assert fn.await_count == 1


@pytest.mark.asyncio
async def test_same_session_batches_run_one_at_a_time():
    """같은 세션의 배치는 동시에 돌지 않는다 (클러스터 중복 생성 방지)"""
    from app.workers import ai_batch

    running = 0
    max_running = 0

    async def slow_process(session_id, ids):
        nonlocal running, max_running
        running += 1
        max_running = max(max_running, running)
        await asyncio.sleep(0.05)
        running -= 1

    with patch("app.workers.ai_batch._process_batch", side_effect=slow_process):
        ai_batch._queue.clear()
        ai_batch._timers.clear()
        for i in range(6):  # 배치 2개가 거의 동시에 생성됨
            await ai_batch.enqueue_question("sess-lock", f"q-{i}")
        await asyncio.sleep(0.2)

    assert max_running == 1



def _db_with(questions):
    refs = {}

    def document(qid):
        if qid not in refs:
            ref = AsyncMock()
            q = next((x for x in questions if x["id"] == qid), None)
            ref.get = AsyncMock(return_value=_make_q_doc(q) if q else MagicMock(exists=False))
            ref.update = AsyncMock()
            refs[qid] = ref
        return refs[qid]

    db = MagicMock()
    db.collection.return_value.document.side_effect = document
    return db, refs


@pytest.mark.asyncio
async def test_pending_questions_go_to_single_analysis():
    """PENDING 질문만 analyze_batch 한 번으로 전달 (이미 처리된 질문은 제외)"""
    questions = [QUESTIONS[0], {**QUESTIONS[1], "ai_status": "DONE"}, QUESTIONS[2]]
    db, _ = _db_with(questions)

    with patch("app.workers.ai_batch.get_db", return_value=db),          patch("app.services.ai.cluster_service.analyze_batch", new_callable=AsyncMock) as analyze:
        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001", "q-002", "q-003", "q-missing"])

    analyze.assert_awaited_once()
    assert [q["id"] for q in analyze.call_args[0][1]] == ["q-001", "q-003"]


@pytest.mark.asyncio
async def test_analysis_failure_sets_failed():
    """분석이 최종 실패하면 ai_status: FAILED"""
    db, refs = _db_with([QUESTIONS[0]])

    with patch("app.workers.ai_batch.get_db", return_value=db),          patch("app.services.ai.cluster_service.analyze_batch", new_callable=AsyncMock, side_effect=Exception("AI error")):
        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

    refs["q-001"].update.assert_called_with({"ai_status": "FAILED"})
