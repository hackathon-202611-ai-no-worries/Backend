# Dev C 담당: 클러스터 조회 (FEAT-025, 026)
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query

from app.core.deps import get_any_user, get_professor
from app.core.firebase import get_db
from app.core.responses import ok, err
from app.core.openapi_docs import success, errors, responses as R

router = APIRouter()


@router.get(
    "/sessions/{session_id}/clusters/top",
    summary="[교수/학생] 헷갈림 Top N 클러스터",
    description="`confusionScore` 내림차순. 각 클러스터마다 OPEN 질문 최대 3개를 샘플로 포함합니다.",
    responses=R(success({
        "updated_at": "2026-11-29T10:10:00+00:00",
        "items": [{
            "rank": 1, "cluster_id": "cluster-uuid", "title": "스택 vs 큐", "summary": "두 자료구조의 꺼내는 순서 혼동",
            "question_count": 7, "unique_student_count": 6, "confusion_score": 82.5, "unit_id": "unit-uuid-1",
            "sample_questions": ["스택과 큐 차이가 뭐예요?", "pop은 어느 쪽에서 빠지나요?"],
        }],
    }), errors(403, 404)),
)
async def get_top_clusters(
    session_id: str,
    limit: int = Query(default=3, ge=1, le=10),
    user: dict = Depends(get_any_user),
):
    db = get_db()

    # 교수는 본인 회차, 학생은 입장한 회차만 조회 가능
    if user.get("role") == "PROFESSOR":
        session_doc = await db.collection("sessions").document(session_id).get()
        if not session_doc.exists:
            return err("NOT_FOUND", "세션을 찾을 수 없습니다.", 404)
        if session_doc.to_dict().get("professor_id") != user["sub"]:
            return err("FORBIDDEN", "권한이 없습니다.", 403)
    elif user.get("session_id") != session_id:
        return err("FORBIDDEN", "해당 회차에 참여하지 않은 학생입니다.", 403)

    clusters = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        clusters.append(doc.to_dict())

    clusters.sort(key=lambda c: c.get("confusion_score", 0), reverse=True)
    top = clusters[:limit]

    items = []
    for c in top:
        # 샘플 질문 3개
        sample_qs = []
        q_query = db.collection("questions").where("cluster_id", "==", c["id"]).where("status", "==", "OPEN").limit(3)
        async for q_doc in q_query.stream():
            sample_qs.append(q_doc.to_dict()["content"])

        items.append({
            "rank": c.get("rank", 0),
            "cluster_id": c["id"],
            "title": c["title"],
            "summary": c["summary"],
            "question_count": c.get("question_count", 0),
            "unique_student_count": c.get("unique_student_count", 0),
            "confusion_score": c.get("confusion_score", 0),
            "unit_id": c.get("unit_id"),
            "sample_questions": sample_qs,
        })

    return ok({
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "items": items,
    })


@router.get(
    "/sessions/{session_id}/clusters/{cluster_id}",
    summary="[교수] 클러스터 상세",
    description="클러스터 문서 필드 + 소속 질문 목록(`questions`)을 반환합니다. 질문의 `anonId`는 포함되지 않습니다.",
    responses=R(success({
        "id": "cluster-uuid", "session_id": "session-uuid", "title": "스택 vs 큐", "summary": "...",
        "confusion_score": 82.5, "question_count": 7,
        "questions": [{"id": "q-uuid", "content": "스택과 큐 차이가 뭐예요?", "status": "OPEN", "upvote_count": 2, "cluster_id": "cluster-uuid"}],
    }), errors(403, 404)),
)
async def get_cluster_detail(
    session_id: str,
    cluster_id: str,
    prof: dict = Depends(get_professor),
):
    db = get_db()

    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists or session_doc.to_dict()["professor_id"] != prof["sub"]:
        return err("FORBIDDEN", "권한이 없습니다.", 403)

    cluster_doc = await db.collection("clusters").document(cluster_id).get()
    if not cluster_doc.exists:
        return err("NOT_FOUND", "클러스터를 찾을 수 없습니다.", 404)

    cluster = cluster_doc.to_dict()
    questions = []
    async for q_doc in db.collection("questions").where("cluster_id", "==", cluster_id).stream():
        d = q_doc.to_dict()
        d.pop("anon_id", None)
        questions.append(d)

    return ok({**cluster, "questions": questions})
