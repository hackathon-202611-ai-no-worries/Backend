# Dev C 담당: AI 배치 처리 (FEAT-023)
# 질문 3개 쌓이거나 3초 경과 시 AI 호출
import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timezone

from app.core.config import settings
from app.core.firebase import get_db

logger = logging.getLogger("app.ai")

# session_id -> list of question_ids
_queue: dict[str, list[str]] = defaultdict(list)
_timers: dict[str, asyncio.Task] = {}
# 같은 세션의 배치는 한 번에 하나만 처리 → 동시 배치가 같은 주제 클러스터를 중복 생성하지 않게 함
_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
# create_task 결과를 보관하지 않으면 실행 도중 GC될 수 있음 (asyncio 문서 경고)
_background: set[asyncio.Task] = set()


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


async def enqueue_question(session_id: str, question_id: str):
    _queue[session_id].append(question_id)

    if len(_queue[session_id]) >= settings.AI_BATCH_SIZE:
        await _flush(session_id)
    elif session_id not in _timers or _timers[session_id].done():
        _timers[session_id] = _spawn(_timeout_flush(session_id))


async def _timeout_flush(session_id: str):
    await asyncio.sleep(settings.AI_BATCH_TIMEOUT_SEC)
    if _queue.get(session_id):
        await _flush(session_id)


async def _flush(session_id: str):
    timer = _timers.get(session_id)
    if timer and not timer.done() and timer is not asyncio.current_task():
        timer.cancel()

    batch = _queue.pop(session_id, [])
    if not batch:
        return

    _spawn(_run_locked(session_id, batch))


async def _run_locked(session_id: str, question_ids: list[str]):
    async with _locks[session_id]:
        try:
            await _process_batch(session_id, question_ids)
        except Exception:
            # 여기까지 올라온 예외는 버그이므로 스택까지 남긴다 (질문 본문은 로그에 없음)
            logger.exception("AI 배치 처리 중 예기치 못한 오류 session=%s", session_id)


async def _mark_failed(db, question_ids):
    for q_id in question_ids:
        try:
            await db.collection("questions").document(q_id).update({"ai_status": "FAILED"})
        except Exception:
            logger.exception("FAILED 표시 실패 question=%s", q_id)


def _question_event(q: dict) -> dict:
    """WS 이벤트용 질문 표현 (anon_id·session_id 제외, question.created와 같은 형식)."""
    return {
        "questionId": q["id"],
        "content": q["content"],
        "aiStatus": q.get("ai_status"),
        "upvoteCount": q.get("upvote_count", 0),
        "createdAt": q.get("created_at"),
    }


async def _process_batch(session_id: str, question_ids: list[str]):
    from app.services.ai import cluster_service, decompose_service, filter_service
    from app.services.ai._common import describe, with_retry
    from app.ws import event_bus

    db = get_db()
    questions = []
    for q_id in question_ids:
        doc = await db.collection("questions").document(q_id).get()
        if doc.exists:
            questions.append(doc.to_dict())

    if not questions:
        return

    # 1. 필터 (FEAT-020) — 실패해도 배치를 버리지 않고 "차단 없음"으로 진행
    try:
        filtered = await with_retry(
            lambda: filter_service.filter_questions(questions),
            label=f"filter session={session_id}",
            attempts=settings.AI_MAX_RETRIES,
        )
    except Exception as e:
        logger.error("필터 실패 → 차단 없이 진행 session=%s: %s", session_id, describe(e))
        filtered = {}

    # HIDDEN 처리 — 차단 알림은 작성자에게만
    for q in questions:
        if not filtered.get(q["id"], False):
            continue
        await db.collection("questions").document(q["id"]).update({"status": "HIDDEN", "ai_status": "DONE"})
        await event_bus.publish(session_id, {
            "event": "question.blocked",
            "data": {"questionId": q["id"], "reason": "부적절한 내용"},
            "ts": datetime.now(timezone.utc).isoformat(),
        }, only_to=q.get("anon_id"))

    visible = [q for q in questions if not filtered.get(q["id"], False)]

    # 2. 복합 질문 세분화 (F-03) — 질문별 호출을 병렬로. 실패한 질문은 원본 그대로 사용
    results = await asyncio.gather(
        *(decompose_service.decompose_if_complex(q, db) for q in visible),
        return_exceptions=True,
    )
    decomposed: list[dict] = []
    still_visible: list[dict] = []
    for q, subs in zip(visible, results):
        if isinstance(subs, BaseException):
            logger.warning("복합 질문 판단 실패(원 질문 유지) question=%s: %s", q["id"], describe(subs))
            still_visible.append(q)
        elif subs:
            decomposed.extend(subs)
            await event_bus.publish(session_id, {
                "event": "question.decomposed",
                "data": {
                    "parentQuestionId": q["id"],
                    "questions": [_question_event(s) for s in subs],
                },
                "ts": datetime.now(timezone.utc).isoformat(),
            })
        else:
            still_visible.append(q)

    # 하위 질문도 클러스터링 대상에 포함
    visible = still_visible + decomposed

    # 3. 클러스터 배정 (FEAT-022) — AI 재시도는 cluster_questions 내부에서만 (DB 반영은 1회)
    if visible:
        try:
            await cluster_service.cluster_questions(session_id, visible, db)
        except Exception as e:
            logger.error("클러스터 배정 실패 session=%s: %s", session_id, describe(e))
            await _mark_failed(db, [q["id"] for q in visible])
