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
        assert event["data"]["questionId"] == "q-001"


@pytest.mark.asyncio
async def test_filter_ai_failure_still_clusters():
    """필터 AI가 계속 실패해도 배치를 버리지 않고 차단 없이 클러스터링으로 진행"""
    q = QUESTIONS[0]
    q_doc = _make_q_doc(q)
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=q_doc)
    q_ref.update = AsyncMock()

    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, side_effect=Exception("AI error")) as mock_filter, \
         patch("app.services.ai.decompose_service.decompose_if_complex", new_callable=AsyncMock, return_value=[]), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock) as mock_cluster:

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        assert mock_filter.await_count == 3  # 일시 오류는 재시도
        mock_cluster.assert_called_once()
        assert [x["id"] for x in mock_cluster.call_args[0][1]] == ["q-001"]


@pytest.mark.asyncio
async def test_cluster_failure_sets_failed():
    """클러스터 배정이 최종 실패하면 ai_status: FAILED"""
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=_make_q_doc(QUESTIONS[0]))
    q_ref.update = AsyncMock()
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, return_value={}), \
         patch("app.services.ai.decompose_service.decompose_if_complex", new_callable=AsyncMock, return_value=[]), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock, side_effect=Exception("AI error")):

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        q_ref.update.assert_called_with({"ai_status": "FAILED"})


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
async def test_blocked_event_only_to_author():
    """차단 알림은 작성자 연결에만 발송"""
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=_make_q_doc(QUESTIONS[0]))
    q_ref.update = AsyncMock()
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, return_value={"q-001": True}), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock), \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock) as mock_publish:

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        assert mock_publish.call_args.kwargs["only_to"] == "anon-001"


@pytest.mark.asyncio
async def test_decomposed_question_publishes_event():
    """복합 질문이 쪼개지면 question.decomposed 이벤트로 하위 질문을 알림 (anon_id 미포함)"""
    q_ref = AsyncMock()
    q_ref.get = AsyncMock(return_value=_make_q_doc(QUESTIONS[0]))
    mock_db = MagicMock()
    mock_db.collection.return_value.document.return_value = q_ref
    subs = [
        {"id": "sub-1", "content": "하위1", "anon_id": "anon-001", "ai_status": "PENDING", "upvote_count": 0, "created_at": "t"},
        {"id": "sub-2", "content": "하위2", "anon_id": "anon-001", "ai_status": "PENDING", "upvote_count": 0, "created_at": "t"},
    ]

    with patch("app.workers.ai_batch.get_db", return_value=mock_db), \
         patch("app.services.ai.filter_service.filter_questions", new_callable=AsyncMock, return_value={}), \
         patch("app.services.ai.decompose_service.decompose_if_complex", new_callable=AsyncMock, return_value=subs), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock) as mock_cluster, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock) as mock_publish:

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001"])

        event = mock_publish.call_args[0][1]
        assert event["event"] == "question.decomposed"
        assert event["data"]["parentQuestionId"] == "q-001"
        assert [s["questionId"] for s in event["data"]["questions"]] == ["sub-1", "sub-2"]
        assert "anon" not in str(event)
        assert [x["id"] for x in mock_cluster.call_args[0][1]] == ["sub-1", "sub-2"]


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
         patch("app.services.ai.decompose_service.decompose_if_complex", new_callable=AsyncMock, return_value=[]), \
         patch("app.services.ai.cluster_service.cluster_questions", new_callable=AsyncMock) as mock_cluster, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock):

        from app.workers.ai_batch import _process_batch
        await _process_batch("sess-001", ["q-001", "q-002"])

        mock_cluster.assert_called_once()
        _, visible, _ = mock_cluster.call_args[0]
        assert len(visible) == 1
        assert visible[0]["id"] == "q-002"
