# Dev C 담당: 질문 분석 — 부적절 필터(FEAT-020) + 복합 질문 분해(F-03) + 클러스터 배정(FEAT-022)
#
# 세 작업을 AI 호출 1번으로 처리한다 (기존: 필터 → 분해(질문별) → 배정 순차 호출로 배치당 10초 이상).
# AI 호출만 재시도하고 DB 반영은 1번만 해서, 재시도 때문에 클러스터가 중복 생성되지 않게 한다.
import json
import logging
import uuid
from datetime import datetime, timezone

from app.core.config import settings
from app.services.ai._common import describe, extract_json, make_client, with_retry
from app.services.confusion_score import recalculate_session
from app.ws.event_bus import publish

_client = make_client()
logger = logging.getLogger("app.ai")

_MAX_TOKENS = 4096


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


async def _request_analysis(existing_summary, questions, units) -> list[dict]:
    prompt = f"""수업 중 학생들이 익명으로 남긴 질문을 분석하세요.

기존 클러스터:
{json.dumps(existing_summary, ensure_ascii=False)}

사용 가능한 단원 목록:
{json.dumps(units, ensure_ascii=False)}

새 질문들:
{json.dumps([{"id": q["id"], "content": q["content"]} for q in questions], ensure_ascii=False)}

각 질문마다:
1. blocked: 욕설·스팸·성적 내용·혐오 표현이면 true. true면 parts는 빈 배열.
2. parts: 질문을 독립된 하위 질문으로 나눈 목록.
   - 하나의 질문이면 원문 그대로 1개.
   - 서로 다른 것을 묻는 복합 질문이면 2개 이상으로 나누고, 각각 자연스러운 질문 문장으로 쓰세요.
3. 각 part의 클러스터:
   - 클러스터는 교수가 "다시 설명해야 할 개념" 하나에 해당합니다. 같은 개념(예: 스택의 LIFO 동작, 재귀의 종료 조건)을
     묻는 질문은 표현이 달라도 하나로 묶으세요. 질문마다 클러스터를 따로 만들지 말고, 질문 1개짜리 클러스터는
     다른 어떤 클러스터와도 개념이 겹치지 않을 때만 만드세요. 단원 전체처럼 너무 넓게 묶지도 마세요.
   - cluster_id: 같은 개념의 기존 클러스터가 있으면 반드시 그 id를 쓰세요. 없을 때만 "NEW".
   - "NEW"이면 new_cluster_title(개념 이름, 15자 이내)과 new_cluster_summary(학생들이 무엇을 헷갈려하는지 한 문장)를
     쓰세요. 같은 개념의 새 질문들은 글자까지 같은 new_cluster_title을 쓰세요.
   - unit_id: 위 단원 목록의 id 중 가장 관련 있는 것, 없으면 null.

규칙: 모든 새 질문을 빠짐없이 한 번씩 포함하세요. id는 위에 주어진 것만 쓰세요.

JSON만 출력하세요(코드블록 금지):
{{"results": [{{"question_id": "...", "blocked": false, "parts": [{{"content": "...", "cluster_id": "기존id 또는 NEW", "new_cluster_title": "...", "new_cluster_summary": "...", "unit_id": "단원id 또는 null"}}]}}]}}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=_MAX_TOKENS,
        messages=[{"role": "user", "content": prompt}],
    )
    results = extract_json(response).get("results", [])
    if not isinstance(results, list):
        raise ValueError("results가 리스트가 아님")
    return [r for r in results if isinstance(r, dict)]


def _question_event(q: dict) -> dict:
    """WS 이벤트용 질문 표현 (anon_id·session_id 제외, question.created와 같은 형식)."""
    return {
        "questionId": q["id"],
        "content": q["content"],
        "aiStatus": q.get("ai_status"),
        "upvoteCount": q.get("upvote_count", 0),
        "createdAt": q.get("created_at"),
    }


class _Applier:
    """AI 결과를 DB에 반영. 새 클러스터는 제목 기준으로 한 번만 만든다."""

    def __init__(self, session_id, db, existing_ids, unit_ids, now):
        self.session_id, self.db, self.now = session_id, db, now
        self.existing_ids, self.unit_ids = existing_ids, unit_ids
        self.new_clusters: dict[str, str] = {}

    async def cluster_for(self, part: dict) -> str | None:
        cluster_id = part.get("cluster_id")
        if cluster_id in self.existing_ids:
            return cluster_id
        # "NEW" 또는 AI가 지어낸 id → 제목이 있으면 새 클러스터, 없으면 배정 실패
        title = (part.get("new_cluster_title") or "").strip()
        if not title:
            return None
        key = title.casefold()
        if key not in self.new_clusters:
            cid = str(uuid.uuid4())
            unit_id = part.get("unit_id") if part.get("unit_id") in self.unit_ids else None
            await self.db.collection("clusters").document(cid).set({
                "id": cid,
                "session_id": self.session_id,
                "title": title,
                "summary": part.get("new_cluster_summary", ""),
                "question_count": 0,
                "unique_student_count": 0,
                "confusion_score": 0.0,
                "rank": 0,
                "unit_id": unit_id,
                "status": "ACTIVE",
                "updated_at": self.now.isoformat(),
            })
            self.new_clusters[key] = cid
        return self.new_clusters[key]


async def analyze_batch(session_id: str, questions: list[dict], db) -> None:
    """질문 배치를 분석해 차단·분해·클러스터 배정을 반영하고 점수·순위를 갱신한다."""
    existing = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        existing.append(doc.to_dict())
    existing_ids = {c["id"] for c in existing if c.get("id")}
    existing_summary = [
        {"id": c["id"], "title": c.get("title", ""), "summary": c.get("summary", "")}
        for c in existing if c.get("id")
    ]
    units = await _load_units(session_id, db)

    results = await with_retry(
        lambda: _request_analysis(existing_summary, questions, units),
        label=f"analyze session={session_id}",
        attempts=settings.AI_MAX_RETRIES,
    )

    # ── 여기부터 DB 반영 (재시도하지 않음) ──
    now = datetime.now(timezone.utc)
    by_id = {q["id"]: q for q in questions}
    pending = set(by_id)
    applier = _Applier(session_id, db, existing_ids, {u["id"] for u in units}, now)

    for r in results:
        qid = r.get("question_id")
        if qid not in pending:
            continue  # 모르는 질문이거나 중복
        q = by_id[qid]
        try:
            if r.get("blocked"):
                await db.collection("questions").document(qid).update({"status": "HIDDEN", "ai_status": "DONE"})
                await publish(session_id, {
                    "event": "question.blocked",
                    "data": {"questionId": qid, "reason": "부적절한 내용"},
                    "ts": now.isoformat(),
                }, only_to=q.get("anon_id"))
                pending.discard(qid)
                continue

            parts = [p for p in r.get("parts", []) if isinstance(p, dict)]
            if len(parts) >= 2 and all((p.get("content") or "").strip() for p in parts):
                await _apply_decomposition(session_id, q, parts, applier, db, now)
                pending.discard(qid)
                continue

            cluster_id = await applier.cluster_for(parts[0]) if parts else None
            if cluster_id is None:
                continue  # 배정 실패 → 아래에서 FAILED
            await db.collection("questions").document(qid).update({"cluster_id": cluster_id, "ai_status": "DONE"})
            pending.discard(qid)
        except Exception as e:
            logger.error("질문 분석 결과 반영 실패 question=%s: %s", qid, describe(e))

    # AI가 빠뜨렸거나 반영에 실패한 질문은 PENDING에 머물지 않게 FAILED 처리
    for qid in pending:
        logger.warning("질문 분석 누락 question=%s session=%s", qid, session_id)
        try:
            await db.collection("questions").document(qid).update({"ai_status": "FAILED"})
        except Exception as e:
            logger.error("FAILED 표시 실패 question=%s: %s", qid, describe(e))

    # 회차의 모든 클러스터를 같은 기준으로 한 번에 재계산한 뒤 순위 갱신
    try:
        await recalculate_session(session_id, db)
    except Exception as e:
        logger.error("점수 재계산 실패 session=%s: %s", session_id, describe(e))
    await _update_ranks(session_id, db, now)


async def _apply_decomposition(session_id, parent: dict, parts: list[dict], applier: _Applier, db, now):
    """복합 질문을 하위 질문으로 저장·배정하고 원 질문은 숨긴다."""
    subs = []
    for p in parts:
        sub_id = str(uuid.uuid4())
        cluster_id = await applier.cluster_for(p)
        sub = {
            "id": sub_id,
            "session_id": session_id,
            "anon_id": parent["anon_id"],
            "content": p["content"].strip(),
            "parent_question_id": parent["id"],
            "cluster_id": cluster_id,
            "status": "OPEN",
            "ai_status": "DONE" if cluster_id else "FAILED",
            "upvote_count": 0,
            "answer_content": None,
            "created_at": now.isoformat(),
        }
        await db.collection("questions").document(sub_id).set(sub)
        subs.append(sub)

    await db.collection("questions").document(parent["id"]).update({"status": "HIDDEN", "ai_status": "DONE"})
    await publish(session_id, {
        "event": "question.decomposed",
        "data": {"parentQuestionId": parent["id"], "questions": [_question_event(s) for s in subs]},
        "ts": now.isoformat(),
    })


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
