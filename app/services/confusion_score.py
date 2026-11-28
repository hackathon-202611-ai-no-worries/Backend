# POL-001: confusionScore = 100 × (0.5·reach + 0.3·volume + 0.2·unresolved)
from datetime import datetime, timezone

W_REACH = 0.5
W_VOLUME = 0.3
W_UNRESOLVED = 0.2

# Firestore "in" 쿼리는 값 30개까지
_IN_LIMIT = 30


def compute_score(unique_students: int, participants: int, question_count: int,
                  max_question_count: int, answered: int, visible_count: int) -> float:
    """순수 함수: 숫자만 받아 점수(0~100)를 돌려준다."""
    reach = min(1.0, unique_students / max(1, participants))
    volume = question_count / max(1, max_question_count)
    unresolved = 1.0 - (answered / max(1, visible_count))
    return round(100 * (W_REACH * reach + W_VOLUME * volume + W_UNRESOLVED * unresolved), 2)


async def _upvoters_by_question(question_ids: list[str], db) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {qid: set() for qid in question_ids}
    for i in range(0, len(question_ids), _IN_LIMIT):
        chunk = question_ids[i:i + _IN_LIMIT]
        async for doc in db.collection("upvotes").where("question_id", "in", chunk).stream():
            d = doc.to_dict()
            result.setdefault(d.get("question_id"), set()).add(d.get("anon_id", ""))
    return result


async def recalculate_session(session_id: str, db) -> None:
    """회차의 모든 클러스터 점수를 같은 기준(최신 질문 수)으로 한 번에 다시 계산한다.

    클러스터마다 따로 계산하면 앞서 계산한 클러스터가 다른 클러스터의 갱신 전 질문 수로
    volume을 구하게 되어 점수가 틀어진다.
    """
    session_doc = await db.collection("sessions").document(session_id).get()
    participants = max(1, (session_doc.to_dict() or {}).get("participant_count", 1)) if session_doc.exists else 1

    cluster_ids = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        cluster_ids.append(doc.id)
    if not cluster_ids:
        return

    by_cluster: dict[str, list[dict]] = {cid: [] for cid in cluster_ids}
    async for doc in db.collection("questions").where("session_id", "==", session_id).stream():
        q = doc.to_dict()
        if q.get("cluster_id") in by_cluster:
            by_cluster[q["cluster_id"]].append(q)

    all_qids = [q["id"] for qs in by_cluster.values() for q in qs]
    upvoters = await _upvoters_by_question(all_qids, db)
    max_count = max((len(qs) for qs in by_cluster.values()), default=1)
    now = datetime.now(timezone.utc).isoformat()

    for cid, qs in by_cluster.items():
        students = {q.get("anon_id", "") for q in qs}
        for q in qs:
            students |= upvoters.get(q["id"], set())
        students.discard("")
        visible = [q for q in qs if q.get("status") != "HIDDEN"]
        answered = sum(1 for q in qs if q.get("status") == "ANSWERED")
        score = compute_score(len(students), participants, len(qs), max_count, answered, len(visible))
        await db.collection("clusters").document(cid).update({
            "confusion_score": score,
            "question_count": len(qs),
            "unique_student_count": len(students),
            "updated_at": now,
        })


async def recalculate(session_id: str, cluster_id: str, db):
    """단일 클러스터 재계산 (공감처럼 질문 수가 변하지 않는 이벤트용)."""
    session_doc = await db.collection("sessions").document(session_id).get()
    total_participants = max(1, session_doc.to_dict().get("participant_count", 1))

    questions = []
    async for doc in db.collection("questions").where("cluster_id", "==", cluster_id).stream():
        questions.append(doc.to_dict())

    if not questions:
        return

    visible_q_ids = [q["id"] for q in questions if q.get("status") != "HIDDEN"]
    upvoters = await _upvoters_by_question([q["id"] for q in questions], db)
    students = {q.get("anon_id", "") for q in questions}
    for s in upvoters.values():
        students |= s
    students.discard("")

    # 세션 내 최대 클러스터 질문 수
    max_q_count = len(questions)
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        c = doc.to_dict()
        if c.get("id") != cluster_id and c.get("question_count", 0) > max_q_count:
            max_q_count = c["question_count"]

    answered = sum(1 for q in questions if q.get("status") == "ANSWERED")
    score = compute_score(len(students), total_participants, len(questions), max_q_count,
                          answered, len(visible_q_ids))

    await db.collection("clusters").document(cluster_id).update({
        "confusion_score": score,
        "question_count": len(questions),
        "unique_student_count": len(students),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
