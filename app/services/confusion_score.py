# POL-001: confusionScore = 100 × (0.5·reach + 0.3·volume + 0.2·unresolved)
from datetime import datetime, timezone


async def recalculate(session_id: str, cluster_id: str, db):
    # 세션 참여 인원
    session_doc = await db.collection("sessions").document(session_id).get()
    total_participants = max(1, session_doc.to_dict().get("participant_count", 1))

    # 클러스터 소속 질문
    questions = []
    async for doc in db.collection("questions").where("cluster_id", "==", cluster_id).stream():
        questions.append(doc.to_dict())

    if not questions:
        return

    q_ids = [q["id"] for q in questions]
    visible_q_ids = [q["id"] for q in questions if q.get("status") != "HIDDEN"]

    # 고유 공감자 수 (upvote 컬렉션에서 집계)
    upvoter_set = set()
    questioner_set = set()
    for q in questions:
        questioner_set.add(q.get("anon_id", ""))
        async for doc in db.collection("upvotes").where("question_id", "in", [q["id"]]).stream():
            upvoter_set.add(doc.to_dict().get("anon_id", ""))

    unique_students = len(questioner_set | upvoter_set)
    reach = unique_students / total_participants

    # 세션 내 최대 클러스터 질문 수
    max_q_count = len(questions)
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        c = doc.to_dict()
        if c.get("question_count", 0) > max_q_count:
            max_q_count = c["question_count"]

    volume = len(questions) / max(1, max_q_count)

    # 미답변 비율 (시연에서는 ANSWERED 없으므로 1.0)
    answered = sum(1 for q in questions if q.get("status") == "ANSWERED")
    unresolved = 1.0 - (answered / max(1, len(visible_q_ids)))

    score = round(100 * (0.5 * reach + 0.3 * volume + 0.2 * unresolved), 2)

    await db.collection("clusters").document(cluster_id).update({
        "confusion_score": score,
        "question_count": len(questions),
        "unique_student_count": unique_students,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
