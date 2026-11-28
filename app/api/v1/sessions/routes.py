# Dev A 담당: 수업 세션 (FEAT-009, 011, 012, 013)
import uuid
import string
import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.core.deps import get_professor, get_any_user
from app.core.firebase import get_db
from app.core.security import create_anon_token
from app.core.responses import ok, created, err
from app.models.session import SessionCreate, SessionStatus
from app.services.qr_service import generate_qr
from app.core.config import settings

router = APIRouter()


def _make_join_code(length: int = 6) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def _join_url(join_code: str) -> str:
    base = settings.CORS_ORIGINS[0] if settings.CORS_ORIGINS else "http://localhost:3000"
    return f"{base}/j/{join_code}"


@router.get("")
async def list_sessions(prof: dict = Depends(get_professor)):
    db = get_db()
    docs = db.collection("sessions").where("professor_id", "==", prof["sub"]).order_by("created_at", direction="DESCENDING")
    sessions = [d.to_dict() async for d in docs.stream()]
    return ok(sessions)


@router.get("/{session_id}")
async def get_session(session_id: str, prof: dict = Depends(get_professor)):
    db = get_db()
    doc = await db.collection("sessions").document(session_id).get()
    if not doc.exists:
        return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
    data = doc.to_dict()
    if data["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)
    return ok(data)


@router.post("")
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


@router.patch("/{session_id}/start")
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

    await ref.update({"status": SessionStatus.ACTIVE})
    return ok({"session_id": session_id, "status": SessionStatus.ACTIVE})


@router.patch("/{session_id}/end")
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
    await ref.update({"status": SessionStatus.ENDED})
    from app.ws.event_bus import publish
    await publish(session_id, {"event": "session.ended", "data": {"session_id": session_id}})

    return ok({"session_id": session_id, "status": SessionStatus.ENDED})


@router.get("/{session_id}/qr")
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
    join_code: str


@router.post("/join")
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





def _random_nickname() -> str:
    animals = ["펭귄", "고양이", "강아지", "토끼", "여우", "곰", "호랑이", "사자"]
    return f"익명의 {random.choice(animals)} {random.randint(1, 99)}"


@router.get("/{session_id}/report")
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


@router.get("/{session_id}/stats")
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


@router.get("/{session_id}/timeline")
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


@router.get("/{session_id}/prior-concepts")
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
