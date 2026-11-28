# Dev C 담당: 클러스터 조회 (FEAT-025, 026)
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query

from app.core.deps import get_any_user, get_professor
from app.core.firebase import get_db
from app.core.responses import ok, err

router = APIRouter()


@router.get("/sessions/{session_id}/clusters/top")
async def get_top_clusters(
    session_id: str,
    limit: int = Query(default=3, ge=1, le=10),
    user: dict = Depends(get_any_user),
):
    db = get_db()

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


@router.get("/sessions/{session_id}/clusters/{cluster_id}")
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
