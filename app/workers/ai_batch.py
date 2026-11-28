# Dev C 담당: AI 배치 처리 (FEAT-023)
# 질문 3개 쌓이거나 3초 경과 시 AI 호출
import asyncio
from collections import defaultdict
from datetime import datetime, timezone

from app.core.config import settings
from app.core.firebase import get_db

# session_id -> list of question_ids
_queue: dict[str, list[str]] = defaultdict(list)
_timers: dict[str, asyncio.Task] = {}


async def enqueue_question(session_id: str, question_id: str):
    _queue[session_id].append(question_id)

    if len(_queue[session_id]) >= settings.AI_BATCH_SIZE:
        await _flush(session_id)
    elif session_id not in _timers or _timers[session_id].done():
        _timers[session_id] = asyncio.create_task(_timeout_flush(session_id))


async def _timeout_flush(session_id: str):
    await asyncio.sleep(settings.AI_BATCH_TIMEOUT_SEC)
    if _queue.get(session_id):
        await _flush(session_id)


async def _flush(session_id: str):
    if session_id in _timers and not _timers[session_id].done():
        _timers[session_id].cancel()

    batch = _queue.pop(session_id, [])
    if not batch:
        return

    asyncio.create_task(_process_batch(session_id, batch))


async def _process_batch(session_id: str, question_ids: list[str]):
    from app.services.ai.filter_service import filter_questions
    from app.services.ai.cluster_service import cluster_questions

    db = get_db()
    questions = []
    for q_id in question_ids:
        doc = await db.collection("questions").document(q_id).get()
        if doc.exists:
            questions.append(doc.to_dict())

    if not questions:
        return

    # 1. 필터 (FEAT-020)
    for attempt in range(settings.AI_MAX_RETRIES):
        try:
            filtered = await filter_questions(questions)
            break
        except Exception:
            if attempt == settings.AI_MAX_RETRIES - 1:
                for q in questions:
                    await db.collection("questions").document(q["id"]).update({"ai_status": "FAILED"})
                return

    # HIDDEN 처리
    from app.ws.event_bus import publish
    for q_id, is_blocked in filtered.items():
        if is_blocked:
            await db.collection("questions").document(q_id).update({"status": "HIDDEN", "ai_status": "DONE"})
            await publish(session_id, {
                "event": "question.blocked",
                "data": {"question_id": q_id, "reason": "부적절한 내용"},
                "ts": datetime.now(timezone.utc).isoformat(),
            })

    # 클러스터링 대상: 필터 통과한 질문만
    visible = [q for q in questions if not filtered.get(q["id"], False)]

    # 2. 복합 질문 세분화 (F-03)
    from app.services.ai.decompose_service import decompose_if_complex
    decomposed: list[dict] = []
    still_visible: list[dict] = []
    for q in visible:
        try:
            subs = await decompose_if_complex(q, db)
            if subs:
                decomposed.extend(subs)
            else:
                still_visible.append(q)
        except Exception:
            still_visible.append(q)

    # 하위 질문도 클러스터링 대상에 포함
    visible = still_visible + decomposed

    # 3. 클러스터 배정 (FEAT-022)
    if visible:
        for attempt in range(settings.AI_MAX_RETRIES):
            try:
                await cluster_questions(session_id, visible, db)
                break
            except Exception:
                if attempt == settings.AI_MAX_RETRIES - 1:
                    for q in visible:
                        await db.collection("questions").document(q["id"]).update({"ai_status": "FAILED"})
