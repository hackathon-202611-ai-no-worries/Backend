# Dev C 담당: 유사 질문 클러스터링 (FEAT-022)
import json
import uuid
from datetime import datetime, timezone
import anthropic
from app.core.config import settings
from app.services.confusion_score import recalculate
from app.ws.event_bus import publish

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def _load_units(session_id: str, db) -> list[dict]:
    session_doc = await db.collection("sessions").document(session_id).get()
    if not session_doc.exists:
        return []
    unit_ids = session_doc.to_dict().get("unit_ids", [])
    units = []
    for uid in unit_ids:
        doc = await db.collection("units").document(uid).get()
        if doc.exists:
            units.append({"id": uid, "title": doc.to_dict().get("title", "")})
    return units


async def cluster_questions(session_id: str, questions: list[dict], db):
    # 기존 클러스터 목록 로드
    existing = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        existing.append(doc.to_dict())

    existing_summary = [{"id": c["id"], "title": c["title"], "summary": c["summary"]} for c in existing]

    units = await _load_units(session_id, db)
    units_text = json.dumps(units, ensure_ascii=False) if units else "[]"

    prompt = f"""다음 새 질문들을 기존 클러스터에 배정하거나 새 클러스터를 만드세요.
기존 클러스터:
{json.dumps(existing_summary, ensure_ascii=False)}

새 질문들:
{json.dumps([{"id": q["id"], "content": q["content"]} for q in questions], ensure_ascii=False)}

사용 가능한 단원 목록 (unit_id 배정용):
{units_text}

JSON으로 응답: {{"assignments": [{{"question_id": "...", "cluster_id": "기존id 또는 NEW", "new_cluster_title": "새 클러스터 제목(NEW인 경우)", "new_cluster_summary": "요약(NEW인 경우)", "unit_id": "단원id 또는 null"}}]}}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )

    text = next(b.text for b in response.content if b.type == "text")
    start = text.find("{")
    end = text.rfind("}") + 1
    result = json.loads(text[start:end])
    assignments = result.get("assignments", [])

    now = datetime.now(timezone.utc)
    new_clusters: dict[str, dict] = {}

    for a in assignments:
        q_id = a["question_id"]
        cluster_id = a["cluster_id"]

        if cluster_id == "NEW":
            # 같은 배치에서 같은 NEW 클러스터 재사용
            key = a.get("new_cluster_title", "")
            if key not in new_clusters:
                cluster_id = str(uuid.uuid4())
                new_cluster = {
                    "id": cluster_id,
                    "session_id": session_id,
                    "title": a.get("new_cluster_title", ""),
                    "summary": a.get("new_cluster_summary", ""),
                    "question_count": 0,
                    "unique_student_count": 0,
                    "confusion_score": 0.0,
                    "rank": 0,
                    "unit_id": a.get("unit_id"),
                    "status": "ACTIVE",
                    "updated_at": now.isoformat(),
                }
                await db.collection("clusters").document(cluster_id).set(new_cluster)
                new_clusters[key] = new_cluster
            else:
                cluster_id = new_clusters[key]["id"]

        await db.collection("questions").document(q_id).update({
            "cluster_id": cluster_id,
            "ai_status": "DONE",
        })

        # 클러스터 점수 재계산
        await recalculate(session_id, cluster_id, db)

    # 전체 순위 업데이트 후 이벤트 발행
    await _update_ranks(session_id, db, now)


async def _update_ranks(session_id: str, db, now):
    clusters = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        clusters.append((doc.id, doc.to_dict()))

    clusters.sort(key=lambda x: x[1].get("confusion_score", 0), reverse=True)

    old_top3 = []
    new_top3 = []

    for rank, (c_id, c_data) in enumerate(clusters, start=1):
        if rank <= 3:
            old_top3.append(c_data.get("rank", 0))
            new_top3.append(rank)
        await db.collection("clusters").document(c_id).update({
            "rank": rank,
            "updated_at": now.isoformat(),
        })
        await publish(session_id, {
            "event": "cluster.updated",
            "data": {"cluster_id": c_id, "rank": rank},
            "ts": now.isoformat(),
        })

    if old_top3 != new_top3:
        await publish(session_id, {
            "event": "cluster.top_changed",
            "data": {"session_id": session_id},
            "ts": now.isoformat(),
        })
