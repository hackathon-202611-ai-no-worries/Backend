# Dev A 담당: 수업 세션 (FEAT-009, 011, 012, 013)
import uuid
import string
import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import AliasChoices, BaseModel, Field

from app.core.deps import get_professor, get_any_user
from app.core.firebase import get_db
from app.core.security import create_anon_token
from app.core.responses import ok, created, err
from app.core.openapi_docs import success, errors, SESSION_EXAMPLE, responses as R
from app.models.session import SessionCreate, SessionStatus
from app.services.qr_service import generate_qr
from app.services.pdf_service import generate_report_pdf
from app.core.config import settings

router = APIRouter()


def _make_join_code(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def _join_url(join_code: str) -> str:
    return f"{settings.FRONTEND_URL}/j/{join_code}"


@router.get(
    "",
    summary="[교수] 내 회차 목록",
    description="로그인한 교수의 회차를 최신순으로 반환합니다.",
    responses=R(success([SESSION_EXAMPLE])),
)
async def list_sessions(prof: dict = Depends(get_professor)):
    db = get_db()
    # order_by를 쓰면 Firestore 복합 색인이 필요하므로 정렬은 메모리에서 한다
    docs = db.collection("sessions").where("professor_id", "==", prof["sub"])
    sessions = [d.to_dict() async for d in docs.stream()]
    sessions.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    return ok(sessions)


@router.get(
    "/{session_id}",
    summary="[교수] 회차 상세",
    responses=R(success(SESSION_EXAMPLE), errors(403, 404)),
)
async def get_session(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("sessions").document(session_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    return ok(data)


@router.post(
    "",
    status_code=201,
    summary="[교수] 회차 생성",
    description="READY 상태로 생성되며 6자리 `joinCode`와 학생 입장용 `joinUrl`이 발급됩니다.",
    responses=R(success(SESSION_EXAMPLE, 201, "생성됨")),
)
async def create_session(body: SessionCreate, prof: dict = Depends(get_professor)):
    db = get_db()
    session_id = str(uuid.uuid4())
    join_code = _make_join_code()
    now = datetime.now(timezone.utc)

    doc = {
        "id": session_id,
        "professor_id": prof["sub"],
        "title": body.title,
        "unit_ids": body.unit_ids,
        "scheduled_at": body.scheduled_at.isoformat(),
        "status": SessionStatus.READY,
        "join_code": join_code,
        "join_url": _join_url(join_code),
        "created_at": now.isoformat(),
        "participant_count": 0,
    }
    await db.collection("sessions").document(session_id).set(doc)
    return created(doc)


@router.patch(
    "/{session_id}/start",
    summary="[교수] 회차 시작",
    description="READY → ACTIVE. ACTIVE 상태에서만 학생이 질문할 수 있습니다.",
    responses=R(success({"session_id": "session-uuid", "status": "ACTIVE"}), errors(403, 404, 409, s409=("CONFLICT", "READY 상태의 회차만 시작할 수 있습니다."))),
)
async def start_session(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    ref = db.collection("sessions").document(session_id)
    doc = await ref.get()
    if not doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    if data["status"] != SessionStatus.READY:
        return err("CONFLICT", "READY 상태의 회차만 시작할 수 있습니다.", 409)

    await ref.update({"status": SessionStatus.ACTIVE, "started_at": datetime.now(timezone.utc).isoformat()})
    return ok({"session_id": session_id, "status": SessionStatus.ACTIVE})


@router.patch(
    "/{session_id}/end",
    summary="[교수] 회차 종료",
    description="ACTIVE → ENDED. 종료 시 WebSocket으로 `session.ended` 이벤트가 발행됩니다.",
    responses=R(success({"session_id": "session-uuid", "status": "ENDED"}), errors(403, 404, 409, s409=("CONFLICT", "ACTIVE 상태의 회차만 종료할 수 있습니다."))),
)
async def end_session(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    ref = db.collection("sessions").document(session_id)
    doc = await ref.get()
    if not doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    if data["status"] != SessionStatus.ACTIVE:
        return err("CONFLICT", "ACTIVE 상태의 회차만 종료할 수 있습니다.", 409)

    ended_at = datetime.now(timezone.utc)
    await ref.update({"status": SessionStatus.ENDED, "ended_at": ended_at.isoformat()})
    from app.ws.event_bus import publish
    await publish(session_id, {
        "event": "session.ended",
        "data": {"sessionId": session_id},
        "ts": ended_at.isoformat(),
    })

    # 종료 리포트·개념 이해도 집계 (실패해도 종료 자체는 성공으로 처리)
    await _finalize_session(session_id, {**data, "status": SessionStatus.ENDED}, ended_at, prof["sub"], db)

    return ok({"session_id": session_id, "status": SessionStatus.ENDED})


@router.get(
    "/{session_id}/qr",
    summary="[교수] 입장 QR 이미지",
    description="`joinUrl`을 담은 PNG 이미지를 반환합니다. Authorization 헤더가 필요하므로 `<img src>`로 직접 못 쓰고, fetch → blob URL로 표시하세요.",
    responses=R({200: {"description": "PNG 이미지", "content": {"image/png": {}}}}, errors(403, 404)),
)
async def get_qr(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("sessions").document(session_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    img_bytes = generate_qr(data["join_url"])
    return Response(content=img_bytes, media_type="image/png")


class JoinRequest(BaseModel):
    # 명세는 join_code. camelCase(joinCode)도 허용
    join_code: str = Field(validation_alias=AliasChoices("join_code", "joinCode"))


@router.post(
    "/join",
    summary="[학생] 입장 코드로 익명 입장",
    description="토큰 없이 호출합니다. 응답의 `anonToken`을 이후 학생 API의 Bearer 토큰과 WebSocket `token`으로 사용하세요. 코드는 대소문자 무관.",
    responses=R(success({"anon_token": "eyJhbGciOi...", "session_id": "session-uuid", "session_title": "자료구조 5주차", "nickname": "익명의 펭귄 42"}), errors(404, s404=("NOT_FOUND", "유효하지 않은 입장 코드입니다."))),
)
async def join_session(body: JoinRequest):
    """학생 익명 입장 (FEAT-013) — 토큰 불필요"""
    join_code = body.join_code.strip().upper()
    db = get_db()

    query = db.collection("sessions").where("join_code", "==", join_code).limit(1)
    docs = [d async for d in query.stream()]
    if not docs:
        return err("NOT_FOUND", "유효하지 않은 입장 코드입니다.", 404)

    session = docs[0].to_dict()
    anon_id = str(uuid.uuid4())
    nickname = _random_nickname()
    anon_token = create_anon_token(session["id"], anon_id)

    # anonId는 내부 저장용 — 응답에 포함 안 함
    await db.collection("sessions").document(session["id"]).collection("participants").document(anon_id).set({
        "anon_id": anon_id,
        "nickname": nickname,
        "joined_at": datetime.now(timezone.utc).isoformat(),
    })
    await db.collection("sessions").document(session["id"]).update({
        "participant_count": session.get("participant_count", 0) + 1
    })

    return ok({
        "anon_token": anon_token,
        "session_id": session["id"],
        "session_title": session["title"],
        "nickname": nickname,
    })





async def _finalize_session(session_id: str, session_data: dict, ended_at: datetime, professor_id: str, db):
    import logging
    from app.services.report_service import create_session_report
    from app.services.concept_score_service import accumulate_concept_scores

    log = logging.getLogger("app.sessions")
    try:
        await create_session_report(session_id, session_data, ended_at, db)
    except Exception:
        log.exception("회차 리포트 생성 실패 session=%s", session_id)
    try:
        await accumulate_concept_scores(session_id, professor_id, db)
    except Exception:
        log.exception("개념 이해도 집계 실패 session=%s", session_id)


def _random_nickname() -> str:
    animals = ["펭귄", "고양이", "강아지", "토끼", "여우", "곰", "호랑이", "사자"]
    return f"익명의 {random.choice(animals)} {random.randint(1, 99)}"


@router.get(
    "/{session_id}/report",
    summary="[교수] 회차 리포트",
    description="회차 종료 후 생성된 리포트 문서를 그대로 반환합니다. 아직 생성되지 않았으면 404.",
    responses=R(success({"session_id": "session-uuid", "summary": "..."}), errors(403, 404)),
)
async def get_session_report(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    session_data = session_doc.to_dict()
    if session_data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    report_doc = await db.collection("reports").document(session_id).get()
    if not report_doc.exists:
        return err("NOT_FOUND", "리포트를 찾을 수 없습니다.", 404)

    return ok(report_doc.to_dict())


@router.get(
    "/{session_id}/stats",
    summary="[교수] 회차 통계",
    responses=R(success({
        "participant_count": 32, "question_count": 18, "answered_count": 9, "answer_rate": 0.5,
        "upvote_count": 41, "cluster_count": 4, "ai_status": {"done": 15, "pending": 2, "failed": 1},
    }), errors(403, 404)),
)
async def get_session_stats(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    session_data = session_doc.to_dict()
    if session_data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    questions = [
        d.to_dict()
        async for d in db.collection("questions").where("session_id", "==", session_id).stream()
    ]
    clusters = [
        d.to_dict()
        async for d in db.collection("clusters").where("session_id", "==", session_id).stream()
    ]

    question_count = len(questions)
    answered_count = sum(1 for q in questions if q.get("status") == "ANSWERED")
    answer_rate = answered_count / question_count if question_count > 0 else 0.0
    upvote_count = sum(q.get("upvote_count", 0) for q in questions)
    ai_done = sum(1 for q in questions if q.get("ai_status") == "DONE")
    ai_pending = sum(1 for q in questions if q.get("ai_status") == "PENDING")
    ai_failed = sum(1 for q in questions if q.get("ai_status") == "FAILED")

    return ok({
        "participant_count": session_data.get("participant_count", 0),
        "question_count": question_count,
        "answered_count": answered_count,
        "answer_rate": answer_rate,
        "upvote_count": upvote_count,
        "cluster_count": len(clusters),
        "ai_status": {
            "done": ai_done,
            "pending": ai_pending,
            "failed": ai_failed,
        },
    })


@router.get(
    "/{session_id}/timeline",
    summary="[교수] 분 단위 질문 수 타임라인",
    description="첫 질문~마지막 질문 사이를 1분 단위로 채워 반환합니다 (시각은 UTC `HH:MM`). 질문이 없으면 빈 배열.",
    responses=R(success([{"minute": "10:05", "count": 3}, {"minute": "10:06", "count": 0}, {"minute": "10:07", "count": 5}]), errors(403, 404)),
)
async def get_session_timeline(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    session_data = session_doc.to_dict()
    if session_data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    questions = [
        d.to_dict()
        async for d in db.collection("questions").where("session_id", "==", session_id).stream()
    ]

    if not questions:
        return ok([])

    # created_at 문자열을 파싱하여 분 단위로 버킷화
    from datetime import timedelta
    buckets: dict[str, int] = {}
    for q in questions:
        created_at_str = q.get("created_at", "")
        if not created_at_str:
            continue
        dt = datetime.fromisoformat(created_at_str)
        minute_key = dt.strftime("%H:%M")
        buckets[minute_key] = buckets.get(minute_key, 0) + 1

    if not buckets:
        return ok([])

    # 최소~최대 분 사이 빈 구간 채우기
    all_minutes = sorted(buckets.keys())
    first_dt = datetime.strptime(all_minutes[0], "%H:%M")
    last_dt = datetime.strptime(all_minutes[-1], "%H:%M")

    result = []
    current = first_dt
    while current <= last_dt:
        key = current.strftime("%H:%M")
        result.append({"minute": key, "count": buckets.get(key, 0)})
        current += timedelta(minutes=1)

    return ok(result)


@router.get(
    "/{session_id}/report/pdf",
    summary="[교수] 수업 리포트 PDF 다운로드",
    description="AI가 분석한 클러스터 혼란도 순위와 수업 통계를 PDF로 반환합니다.",
    response_class=Response,
)
async def get_report_pdf(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    session_data = session_doc.to_dict()
    if session_data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    report_doc = await db.collection("reports").document(session_id).get()
    report_data = report_doc.to_dict() if report_doc.exists else {}

    clusters = [
        d.to_dict()
        async for d in db.collection("clusters").where("session_id", "==", session_id).stream()
    ]

    pdf_bytes = generate_report_pdf(session_data, report_data, clusters)
    filename = f"report_{session_id[:8]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/{session_id}/prior-concepts",
    summary="[교수] 이전 회차 취약 개념 Top 3",
    description="이해도 점수가 낮은 단원 3개를 반환합니다. 이전에 종료된 회차가 없으면 빈 배열.",
    responses=R(success([{"unit_id": "unit-uuid-1", "title": "스택과 큐", "score": 42}]), errors(403, 404)),
)
async def get_prior_concepts(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    session_data = session_doc.to_dict()
    if session_data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    # 같은 교수의 가장 최근 ENDED 세션 조회
    prev_sessions = [
        d.to_dict()
        async for d in db.collection("sessions")
            .where("professor_id", "==", prof["sub"])
            .where("status", "==", "ENDED")
            .stream()
    ]

    if not prev_sessions:
        return ok([])

    # 가장 최근 ENDED 세션 (현재 세션 제외)
    prev_sessions = [s for s in prev_sessions if s.get("id") != session_id]
    if not prev_sessions:
        return ok([])

    prev_sessions.sort(key=lambda s: s.get("created_at", ""), reverse=True)
    prev_session = prev_sessions[0]
    prev_session_id = prev_session["id"]

    # 해당 세션의 concept_scores 조회
    scores = [
        d.to_dict()
        async for d in db.collection("concept_scores")
            .where("professor_id", "==", prof["sub"])
            .stream()
    ]

    if not scores:
        return ok([])

    # score 낮은 순 정렬, 상위 3개
    scores.sort(key=lambda s: s.get("score", 100))
    top_weak = scores[:3]

    # unit 제목 조회
    result = []
    for s in top_weak:
        unit_id = s.get("unit_id", "")
        unit_doc = await db.collection("units").document(unit_id).get()
        unit_title = unit_doc.to_dict().get("title", "") if unit_doc.exists else ""
        result.append({
            "unit_id": unit_id,
            "title": unit_title,
            "score": s.get("score", 0),
        })

    return ok(result)
