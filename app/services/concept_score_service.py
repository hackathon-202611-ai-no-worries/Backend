from datetime import datetime, timezone


async def accumulate_concept_scores(session_id: str, professor_id: str, db):
    """세션 종료 시 unit별 개념 점수 누적 집계."""
    clusters = [d.to_dict() async for d in
                db.collection("clusters").where("session_id", "==", session_id).stream()]

    unit_data: dict[str, dict] = {}

    for cluster in clusters:
        unit_id = cluster.get("unit_id")
        if not unit_id:
            continue

        questions = [q.to_dict() async for q in
                     db.collection("questions").where("cluster_id", "==", cluster["id"]).stream()]

        if not questions:
            continue

        q_count = len(questions)
        unique_students = len({q["anon_id"] for q in questions if q.get("anon_id")})
        unresolved = sum(1 for q in questions if q.get("status") != "ANSWERED")
        upvotes = sum(q.get("upvote_count", 0) for q in questions)

        if unit_id not in unit_data:
            unit_data[unit_id] = {
                "question_count": 0,
                "unique_student_count": 0,
                "unresolved_count": 0,
                "upvote_count": 0,
            }

        unit_data[unit_id]["question_count"] += q_count
        unit_data[unit_id]["unique_student_count"] += unique_students
        unit_data[unit_id]["unresolved_count"] += unresolved
        unit_data[unit_id]["upvote_count"] += upvotes

    now = datetime.now(timezone.utc)

    for unit_id, data in unit_data.items():
        doc_id = f"{professor_id}_{unit_id}"
        ref = db.collection("concept_scores").document(doc_id)
        existing_doc = await ref.get()

        q_count = data["question_count"]
        unresolved_ratio = data["unresolved_count"] / q_count if q_count > 0 else 0.0
        # 점수: 질문 많고 미답변 많을수록 낮음 (0~100, 낮을수록 이해도 낮음)
        score = round(100 * (1 - unresolved_ratio), 1)

        if existing_doc.exists:
            prev = existing_doc.to_dict()
            merged = {
                "professor_id": professor_id,
                "unit_id": unit_id,
                "question_count": prev.get("question_count", 0) + q_count,
                "unique_student_count": prev.get("unique_student_count", 0) + data["unique_student_count"],
                "unresolved_ratio": unresolved_ratio,
                "score": score,
                "updated_at": now.isoformat(),
            }
        else:
            merged = {
                "professor_id": professor_id,
                "unit_id": unit_id,
                "question_count": q_count,
                "unique_student_count": data["unique_student_count"],
                "unresolved_ratio": unresolved_ratio,
                "score": score,
                "updated_at": now.isoformat(),
            }

        await ref.set(merged)
