from datetime import datetime, timezone


async def create_session_report(session_id: str, session_data: dict, ended_at: datetime, db):
    questions = [q.to_dict() async for q in
                 db.collection("questions").where("session_id", "==", session_id).stream()]

    clusters = []
    async for doc in db.collection("clusters").where("session_id", "==", session_id).stream():
        clusters.append(doc.to_dict())

    clusters.sort(key=lambda c: c.get("confusion_score", 0), reverse=True)
    top_clusters = [
        {
            "cluster_id": c["id"],
            "title": c["title"],
            "confusion_score": c.get("confusion_score", 0),
            "question_count": c.get("question_count", 0),
        }
        for c in clusters[:3]
    ]

    ai_failed = sum(1 for q in questions if q.get("ai_status") == "FAILED")

    report = {
        "session_id": session_id,
        "title": session_data.get("title", ""),
        "ended_at": ended_at.isoformat(),
        "participant_count": session_data.get("participant_count", 0),
        "question_count": len(questions),
        "ai_failed_count": ai_failed,
        "top_clusters": top_clusters,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    await db.collection("reports").document(session_id).set(report)
    return report
