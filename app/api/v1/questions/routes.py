# Dev B 담당: 질문 (FEAT-014, 017, 019)
import logging
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from typing import Optional

from app.core.deps import get_student, get_professor, get_any_user
from app.core.firebase import get_db
from app.core.responses import ok, created, err
from app.core.openapi_docs import success, errors, QUESTION_EXAMPLE, responses as R
from app.models.question import QuestionCreate, QuestionStatus, AiStatus
from app.ws.event_bus import publish
from app.workers.ai_batch import enqueue_question
from app.services.profanity_filter import is_blocked

logger = logging.getLogger("app.questions")

router = APIRouter()

# 레이트 리밋: {anon_id: [timestamps]}
_rate_cache: dict = {}

QUESTION_MAX_LENGTH = 500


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


async def _recalculate_cluster(session_id: str, cluster_id: str | None, db) -> None:
    """질문 변화(공감·답변·상태 변경)를 클러스터 점수에 반영. 실패해도 요청 자체는 성공 처리."""
    if not cluster_id:
        return
    from app.services.confusion_score import recalculate
    try:
        await recalculate(session_id, cluster_id, db)
    except Exception:
        logger.exception("클러스터 점수 재계산 실패 cluster=%s", cluster_id)


def _to_response(q: dict) -> dict:
    """Firestore snake_case 문서 → API 명세 camelCase 응답 (anon_id, session_id 제외)"""
    return {
        "id": q["id"],
        "content": q["content"],
        "clusterId": q.get("cluster_id"),
        "aiStatus": q.get("ai_status"),
        "status": q.get("status"),
        "upvoteCount": q.get("upvote_count", 0),
        "answerContent": q.get("answer_content"),
        "createdAt": q.get("created_at"),
    }


# ── #5 담당: 질문 작성 / 목록 조회 ───────────────────────────────────────────

@router.post(
    "/sessions/{session_id}/questions",
    status_code=201,
    summary="[학생] 질문 작성",
    description="ACTIVE 회차에서만 가능, 학생당 1분 5개 제한. 작성 후 `question.created` 이벤트가 발행되고 AI 분류가 비동기로 진행됩니다 (`aiStatus`: PENDING → DONE/FAILED).",
    responses=R(success(QUESTION_EXAMPLE, 201, "생성됨"), errors(403, 404, 409, 429, s409=("SESSION_NOT_ACTIVE", "진행 중인 수업이 아닙니다."))),
)
async def create_question(
    session_id: str,
    body: QuestionCreate,
    student: dict = Depends(get_student),
):
    # 학생 JWT의 session_id와 경로 session_id 일치 검증
    if student.get("session_id") != session_id:
        return err("FORBIDDEN", "해당 회차에 참여하지 않은 학생입니다.", 403)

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
    # Firestore 저장은 snake_case 유지
    question = {
        "id": q_id,
        "session_id": session_id,
        "anon_id": anon_id,
        "content": body.content,
        "cluster_id": None,
        "status": QuestionStatus.OPEN,
        "ai_status": AiStatus.PENDING,
        "upvote_count": 0,
        "answer_content": None,
        "created_at": now.isoformat(),
    }
    # 키워드 사전 필터: 명확한 욕설은 AI 없이 즉시 차단 (배치 대기·AI 호출 생략)
    if is_blocked(body.content):
        question["status"] = QuestionStatus.HIDDEN
        question["ai_status"] = AiStatus.DONE
        await db.collection("questions").document(q_id).set(question)
        await publish(session_id, {
            "event": "question.blocked",
            "data": {"questionId": q_id, "reason": "부적절한 내용"},
            "ts": now.isoformat(),
        }, only_to=anon_id)
        return created(_to_response(question))

    await db.collection("questions").document(q_id).set(question)

    # WS 이벤트: API 명세 camelCase (anonId, sessionId 미포함)
    ws_data = {
        "questionId": q_id,
        "content": body.content,
        "aiStatus": AiStatus.PENDING,
        "upvoteCount": 0,
        "createdAt": now.isoformat(),
    }
    await publish(session_id, {"event": "question.created", "data": ws_data, "ts": now.isoformat()})

    # AI 배치 큐에 추가 (Dev C 인터페이스 유지)
    await enqueue_question(session_id, q_id)

    return created(_to_response(question))


@router.get(
    "/sessions/{session_id}/questions",
    summary="[교수/학생] 질문 목록",
    description="교수는 본인 회차의 전체 질문, 학생은 OPEN/ANSWERED 질문만 조회됩니다.",
    responses=R(success([QUESTION_EXAMPLE]), errors(403)),
)
async def list_questions(
    session_id: str,
    user: dict = Depends(get_any_user),
):
    is_prof = user.get("role") == "PROFESSOR"

    # 학생은 입장한 회차의 질문만 조회 가능
    if not is_prof and user.get("session_id") != session_id:
        return err("FORBIDDEN", "해당 회차에 참여하지 않은 학생입니다.", 403)

    db = get_db()

    # 교수는 자신이 소유한 회차만 조회 가능
    if is_prof:
        session_doc = await db.collection("sessions").document(session_id).get()
        if not session_doc.exists or session_doc.to_dict().get("professor_id") != user["sub"]:
            return err("FORBIDDEN", "권한이 없습니다.", 403)

    query = db.collection("questions").where("session_id", "==", session_id)
    if not is_prof:
        # 학생은 OPEN/ANSWERED만 조회
        query = query.where("status", "in", [QuestionStatus.OPEN, QuestionStatus.ANSWERED])

    questions = []
    async for doc in query.stream():
        d = doc.to_dict()
        questions.append(_to_response(d))

    return ok(questions)


# ── #6 담당: 공감 / 질문 상태 변경 ───────────────────────────────────────────

@router.post(
    "/sessions/{session_id}/questions/{question_id}/upvote",
    summary="[학생] 공감",
    description="질문당 1회. `question.upvoted` 이벤트가 발행됩니다.",
    responses=R(success({"questionId": "q-uuid", "upvoteCount": 3}), errors(403, 404, 409, s409=("CONFLICT", "이미 공감한 질문입니다."))),
)
async def upvote_question(
    session_id: str,
    question_id: str,
    student: dict = Depends(get_student),
):
    # 학생 JWT session_id 검증 (FEAT-017)
    if student.get("session_id") != session_id:
        return err("FORBIDDEN", "해당 회차에 참여하지 않은 학생입니다.", 403)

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

    # 질문이 해당 회차 소속인지 검증
    q_data = q_doc.to_dict()
    if q_data["session_id"] != session_id:
        return err("FORBIDDEN", "해당 회차의 질문이 아닙니다.", 403)

    # 공감 등록 + 원자적 카운터 증가 (Increment transform)
    from firebase_admin import firestore as _fs
    await upvote_ref.set({"question_id": question_id, "anon_id": anon_id})
    await q_ref.update({"upvote_count": _fs.Increment(1)})
    new_count = q_data["upvote_count"] + 1

    now = datetime.now(timezone.utc)
    # WS 이벤트: API 명세 camelCase
    await publish(session_id, {
        "event": "question.upvoted",
        "data": {"questionId": question_id, "upvoteCount": new_count},
        "ts": now.isoformat(),
    })

    # 클러스터 점수 재계산 트리거 (Dev C 연동)
    await _recalculate_cluster(session_id, q_data.get("cluster_id"), db)

    return ok({"questionId": question_id, "upvoteCount": new_count})


@router.delete(
    "/sessions/{session_id}/questions/{question_id}/upvote",
    summary="[학생] 공감 취소",
    responses=R(success({"questionId": "q-uuid", "upvoteCount": 2}), errors(403, 404, 409, s409=("CONFLICT", "공감한 적이 없습니다."))),
)
async def remove_upvote(
    session_id: str,
    question_id: str,
    student: dict = Depends(get_student),
):
    # 학생 JWT session_id 검증
    if student.get("session_id") != session_id:
        return err("FORBIDDEN", "해당 회차에 참여하지 않은 학생입니다.", 403)

    db = get_db()
    anon_id = student["sub"]
    upvote_ref = db.collection("upvotes").document(f"{question_id}_{anon_id}")
    if not (await upvote_ref.get()).exists:
        return err("CONFLICT", "공감한 적이 없습니다.", 409)

    q_ref = db.collection("questions").document(question_id)
    q_doc = await q_ref.get()
    if not q_doc.exists:
        return err("NOT_FOUND", "질문을 찾을 수 없습니다.", 404)

    q_data = q_doc.to_dict()

    # 공감 취소 + 원자적 카운터 감소 (음수 방지: 현재 값이 0이면 0 유지)
    from firebase_admin import firestore as _fs
    await upvote_ref.delete()
    current_count = q_data["upvote_count"]
    if current_count > 0:
        await q_ref.update({"upvote_count": _fs.Increment(-1)})
        new_count = current_count - 1
    else:
        new_count = 0

    now = datetime.now(timezone.utc)
    # WS 이벤트: API 명세 camelCase
    await publish(session_id, {
        "event": "question.upvoted",
        "data": {"questionId": question_id, "upvoteCount": new_count},
        "ts": now.isoformat(),
    })
    return ok({"questionId": question_id, "upvoteCount": new_count})


class AnswerUpdate(BaseModel):
    answerContent: str = Field(..., min_length=1, max_length=2000)

    @field_validator("answerContent")
    @classmethod
    def answer_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("답변 내용은 공백만으로 이루어질 수 없습니다.")
        return v


@router.patch(
    "/sessions/{session_id}/questions/{question_id}/answer",
    summary="[교수] 질문에 답변",
    description="답변 저장과 함께 status가 ANSWERED로 바뀌고 `question.answered` 이벤트가 발행됩니다.",
    responses=R(success({"questionId": "q-uuid", "answerContent": "스택은 LIFO입니다.", "status": "ANSWERED"}), errors(403, 404, 500)),
)
async def answer_question(
    session_id: str,
    question_id: str,
    body: AnswerUpdate,
    prof: dict = Depends(get_professor),
):
    db = get_db()
    # 교수가 해당 세션 소유자인지 확인
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    q_ref = db.collection("questions").document(question_id)
    q_doc = await q_ref.get()
    if not q_doc.exists:
        return err("NOT_FOUND", "질문을 찾을 수 없습니다.", 404)

    if q_doc.to_dict()["session_id"] != session_id:
        return err("FORBIDDEN", "해당 회차의 질문이 아닙니다.", 403)

    # 답변 저장과 상태 변경을 원자적으로 처리
    try:
        await q_ref.update({"answer_content": body.answerContent, "status": QuestionStatus.ANSWERED})
    except Exception:
        return err("INTERNAL_ERROR", "답변 저장에 실패했습니다.", 500)

    now = datetime.now(timezone.utc)
    # DB 저장 성공 후에만 WS 이벤트 발행
    await publish(session_id, {
        "event": "question.answered",
        "data": {"questionId": question_id, "answerContent": body.answerContent},
        "ts": now.isoformat(),
    })

    # 답변 여부(unresolved)가 바뀌었으므로 해당 클러스터 점수 재계산
    await _recalculate_cluster(session_id, q_doc.to_dict().get("cluster_id"), db)

    return ok({"questionId": question_id, "answerContent": body.answerContent, "status": QuestionStatus.ANSWERED})


class StatusUpdate(BaseModel):
    status: QuestionStatus


@router.patch(
    "/sessions/{session_id}/questions/{question_id}/status",
    summary="[교수] 질문 상태 변경",
    description="가능한 값은 요청 스키마의 enum을 참고하세요.",
    responses=R(success({"questionId": "q-uuid", "status": "ANSWERED"}), errors(403, 404)),
)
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
    q_doc = await q_ref.get()
    if not q_doc.exists:
        return err("NOT_FOUND", "질문을 찾을 수 없습니다.", 404)

    # 질문이 해당 회차 소속인지 검증
    if q_doc.to_dict()["session_id"] != session_id:
        return err("FORBIDDEN", "해당 회차의 질문이 아닙니다.", 403)

    await q_ref.update({"status": body.status})
    # 숨김·답변 처리는 점수(unresolved)에 영향을 주므로 해당 클러스터 점수 재계산
    await _recalculate_cluster(session_id, q_doc.to_dict().get("cluster_id"), db)
    return ok({"questionId": question_id, "status": body.status})
