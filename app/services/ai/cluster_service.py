# Dev C 담당: 유사 질문 클러스터링 (FEAT-022)
import json
import logging
import uuid
from datetime import datetime, timezone
import anthropic
from app.core.config import settings
from app.services.ai._common import describe, extract_json, with_retry
from app.services.confusion_score import recalculate
from app.ws.event_bus import publish

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
logger = logging.getLogger("app.ai")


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


async def _request_assignments(existing_summary, questions, units) -> list[dict]:
    prompt = f"""다음 새 질문들을 기존 클러스터에 배정하거나 새 클러스터를 만드세요.
기존 클러스터:
{json.dumps(existing_summary, ensure_ascii=False)}

새 질문들:
{json.dumps([{"id": q["id"], "content": q["content"]} for q in questions], ensure_ascii=False)}

사용 가능한 단원 목록 (unit_id 배정용):
{json.dumps(units, ensure_ascii=False)}

규칙:
- 모든 새 질문을 빠짐없이 한 번씩 배정하세요.
- cluster_id는 위 기존 클러스터의 id 또는 "NEW"만 사용하세요.
- 같은 주제의 새 질문들은 같은 new_cluster_title을 쓰세요.
- unit_id는 위 단원 목록의 id 또는 null만 사용하세요.

JSON만 출력하세요(코드블록 금지): {{"assignments": [{{"question_id": "...", "cluster_id": "기존id 또는 NEW", "new_cluster_title": "새 클러스터 제목(NEW인 경우)", "new_cluster_summary": "요약(NEW인 경우)", "unit_id": "단원id 또는 null"}}]}}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )
    assignments = extract_json(response).get("assignments", [])
    if not isinstance(assignments, list):
        raise ValueError("assignments가 리스트가 아님")
    return [a for a in assignments if isinstance(a, dict)]


async def cluster_questions(session_id: str, questions: list[dict], db):
    """질문들을 클러스터에 배정한다.

    AI 호출(재시도 포함)과 DB 반영을 분리해서, DB 반영은 한 번만 수행한다
    → 재시도 때문에 같은 클러스터가 중복 생성되지 않는다.
    AI가 모르는 id를 돌려주거나 질문을 빠뜨리면 해당 질문만 FAILED 처리한다.
    """
    existing = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        existing.append(doc.to_dict())
    existing_ids = {c["id"] for c in existing if c.get("id")}
    existing_summary = [
        {"id": c["id"], "title": c.get("title", ""), "summary": c.get("summary", "")}
        for c in existing if c.get("id")
    ]

    units = await _load_units(session_id, db)
    unit_ids = {u["id"] for u in units}

    assignments = await with_retry(
        lambda: _request_assignments(existing_summary, questions, units),
        label=f"cluster_assign session={session_id}",
        attempts=settings.AI_MAX_RETRIES,
    )

    # ── 여기부터 DB 반영 (재시도하지 않음) ──
    now = datetime.now(timezone.utc)
    pending = {q["id"] for q in questions}
    new_clusters: dict[str, str] = {}  # 정규화된 제목 → cluster_id
    touched: set[str] = set()

    for a in assignments:
        q_id = a.get("question_id")
        if q_id not in pending:
            continue  # 모르는 질문이거나 중복 배정

        cluster_id = a.get("cluster_id")
        unit_id = a.get("unit_id") if a.get("unit_id") in unit_ids else None

        if cluster_id not in existing_ids:
            # "NEW" 또는 AI가 지어낸 id → 제목이 있으면 새 클러스터로, 없으면 배정 실패
            title = (a.get("new_cluster_title") or "").strip()
            if not title:
                continue
            key = title.casefold()
            if key not in new_clusters:
                cluster_id = str(uuid.uuid4())
                try:
                    await db.collection("clusters").document(cluster_id).set({
                        "id": cluster_id,
                        "session_id": session_id,
                        "title": title,
                        "summary": a.get("new_cluster_summary", ""),
                        "question_count": 0,
                        "unique_student_count": 0,
                        "confusion_score": 0.0,
                        "rank": 0,
                        "unit_id": unit_id,
                        "status": "ACTIVE",
                        "updated_at": now.isoformat(),
                    })
                except Exception as e:
                    logger.error("클러스터 생성 실패 session=%s: %s", session_id, describe(e))
                    continue
                new_clusters[key] = cluster_id
            cluster_id = new_clusters[key]

        try:
            await db.collection("questions").document(q_id).update({
                "cluster_id": cluster_id,
                "ai_status": "DONE",
            })
        except Exception as e:
            logger.error("질문 배정 저장 실패 question=%s: %s", q_id, describe(e))
            continue
        pending.discard(q_id)
        touched.add(cluster_id)

    # AI가 빠뜨렸거나 배정에 실패한 질문은 PENDING에 머물지 않게 FAILED 처리
    for q_id in pending:
        logger.warning("클러스터 배정 누락 question=%s session=%s", q_id, session_id)
        try:
            await db.collection("questions").document(q_id).update({"ai_status": "FAILED"})
        except Exception as e:
            logger.error("FAILED 표시 실패 question=%s: %s", q_id, describe(e))

    # 점수는 바뀐 클러스터마다 한 번씩만 재계산
    for cluster_id in touched:
        try:
            await recalculate(session_id, cluster_id, db)
        except Exception as e:
            logger.error("점수 재계산 실패 cluster=%s: %s", cluster_id, describe(e))

    await _update_ranks(session_id, db, now)


async def _update_ranks(session_id: str, db, now):
    clusters = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        clusters.append((doc.id, doc.to_dict()))

    clusters.sort(key=lambda x: x[1].get("confusion_score", 0), reverse=True)

    old_top3 = [c_id for c_id, c in sorted(clusters, key=lambda x: x[1].get("rank") or 10**9)
                if c.get("rank")][:3]
    new_top3 = [c_id for c_id, _ in clusters[:3]]

    for rank, (c_id, c_data) in enumerate(clusters, start=1):
        if c_data.get("rank") != rank:
            await db.collection("clusters").document(c_id).update({
                "rank": rank,
                "updated_at": now.isoformat(),
            })
        await publish(session_id, {
            "event": "cluster.updated",
            "data": {"clusterId": c_id, "rank": rank},
            "ts": now.isoformat(),
        })

    if old_top3 != new_top3:
        await publish(session_id, {
            "event": "cluster.top_changed",
            "data": {"sessionId": session_id},
            "ts": now.isoformat(),
        })
