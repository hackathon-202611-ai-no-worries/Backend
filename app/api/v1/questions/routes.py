# Dev B 담당: 질문 (FEAT-014, 017, 019)
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional

from app.core.deps import get_student, get_professor, get_any_user
from app.core.firebase import get_db
from app.core.responses import ok, created, err
from app.models.question import QuestionCreate, QuestionStatus, AiStatus
from app.ws.event_bus import publish
from app.workers.ai_batch import enqueue_question

router = APIRouter()

# 레이트 리밋: {anon_id: [timestamps]}
_rate_cache: dict = {}


def _check_rate(anon_id: str) -> bool:
    import time
    now = time.time()
    times = _rate_cache.get(anon_id, [])
    times = [t for t in times if now - t < 60]
    if len(times) >= 5:
        return False
    times.append(now)
    _rate_cache[anon_id] = times
    return True


@router.post("/sessions/{session_id}/questions")
async def create_question(
    session_id: str,
    body: QuestionCreate,
    student: dict = Depends(get_student),
):
    db = get_db()
    session_ref = db.collection("sessions").document(session_id)
    session_doc = await session_ref.get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)

    session = session_doc.to_dict()
    if session["status"] != "ACTIVE":
        return err("SESSION_NOT_ACTIVE", "진행 중인 수업이 아닙니다.", 409)

    anon_id = student["sub"]
    if not _check_rate(anon_id):
        return err("RATE_LIMITED", "1분에 5개까지만 질문할 수 있습니다.", 429)

    q_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    question = {
        "id": q_id,
        "session_id": session_id,
        "anon_id": anon_id,  # 내부용, 응답에 포함 안 함
        "content": body.content,
        "cluster_id": None,
        "status": QuestionStatus.OPEN,
        "ai_status": AiStatus.PENDING,
        "upvote_count": 0,
        "created_at": now.isoformat(),
    }
    await db.collection("questions").document(q_id).set(question)

    # anonId 제외 후 이벤트 발행
    event_data = {k: v for k, v in question.items() if k != "anon_id"}
    await publish(session_id, {"event": "question.created", "data": event_data, "ts": now.isoformat()})

    # AI 배치 큐에 추가
    await enqueue_question(session_id, q_id)

    return created({k: v for k, v in question.items() if k != "anon_id"})


@router.post("/sessions/{session_id}/questions/{question_id}/upvote")
async def upvote_question(
    session_id: str,
    question_id: str,
    student: dict = Depends(get_student),
):
    db = get_db()
    anon_id = student["sub"]

    # 중복 공감 체크
    upvote_ref = db.collection("upvotes").document(f"{question_id}_{anon_id}")
    if (await upvote_ref.get()).exists:
        return err("CONFLICT", "이미 공감한 질문입니다.", 409)

    q_ref = db.collection("questions").document(question_id)
    q_doc = await q_ref.get()
    if not q_doc.exists:
        return err("NOT_FOUND", "질문을 찾을 수 없습니다.", 404)

    await upvote_ref.set({"question_id": question_id, "anon_id": anon_id})
    await q_ref.update({"upvote_count": q_doc.to_dict()["upvote_count"] + 1})

    new_count = q_doc.to_dict()["upvote_count"] + 1
    from datetime import timezone
    now = datetime.now(timezone.utc)
    await publish(session_id, {
        "event": "question.upvoted",
        "data": {"question_id": question_id, "upvote_count": new_count},
        "ts": now.isoformat(),
    })

    # 클러스터 점수 재계산 트리거
    cluster_id = q_doc.to_dict().get("cluster_id")
    if cluster_id:
        from app.services.confusion_score import recalculate
        await recalculate(session_id, cluster_id, db)

    return ok({"question_id": question_id, "upvote_count": new_count})


@router.delete("/sessions/{session_id}/questions/{question_id}/upvote")
async def remove_upvote(
    session_id: str,
    question_id: str,
    student: dict = Depends(get_student),
):
    db = get_db()
    anon_id = student["sub"]
    upvote_ref = db.collection("upvotes").document(f"{question_id}_{anon_id}")
    if not (await upvote_ref.get()).exists:
        return err("CONFLICT", "공감한 적이 없습니다.", 409)

    await upvote_ref.delete()
    q_ref = db.collection("questions").document(question_id)
    q_doc = await q_ref.get()
    new_count = max(0, q_doc.to_dict()["upvote_count"] - 1)
    await q_ref.update({"upvote_count": new_count})

    from datetime import timezone
    now = datetime.now(timezone.utc)
    await publish(session_id, {
        "event": "question.upvoted",
        "data": {"question_id": question_id, "upvote_count": new_count},
        "ts": now.isoformat(),
    })
    return ok({"question_id": question_id, "upvote_count": new_count})


class StatusUpdate(BaseModel):
    status: QuestionStatus


@router.patch("/sessions/{session_id}/questions/{question_id}/status")
async def update_question_status(
    session_id: str,
    question_id: str,
    body: StatusUpdate,
    prof: dict = Depends(get_professor),
):
    db = get_db()
    # 교수가 해당 세션 소유자인지 확인
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    q_ref = db.collection("questions").document(question_id)
    if not (await q_ref.get()).exists:
        return err("NOT_FOUND", "질문을 찾을 수 없습니다.", 404)

    await q_ref.update({"status": body.status})
    return ok({"question_id": question_id, "status": body.status})


@router.get("/sessions/{session_id}/questions")
async def list_questions(
    session_id: str,
    user: dict = Depends(get_any_user),
):
    db = get_db()
    is_prof = user.get("role") == "PROFESSOR"

    query = db.collection("questions").where("session_id", "==", session_id)
    if not is_prof:
        # 학생은 OPEN/ANSWERED만 볼 수 있음
        query = query.where("status", "in", [QuestionStatus.OPEN, QuestionStatus.ANSWERED])

    questions = []
    async for doc in query.stream():
        d = doc.to_dict()
        d.pop("anon_id", None)
        questions.append(d)

    return ok(questions)
