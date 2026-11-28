import json
import uuid
from datetime import datetime, timezone
import anthropic
from app.core.config import settings

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def decompose_if_complex(question: dict, db) -> list[dict]:
    """복합 질문이면 하위 질문 목록 반환 후 Firestore 저장. 단순 질문이면 빈 리스트."""
    prompt = f"""다음 질문이 독립적인 여러 개의 질문을 포함하는 복합 질문인지 판단하세요.

질문: {question['content']}

복합 질문이면 JSON으로 하위 질문 목록을 반환하세요:
{{"is_complex": true, "sub_questions": ["하위 질문1", "하위 질문2"]}}

단순 질문이면:
{{"is_complex": false, "sub_questions": []}}

JSON만 반환하세요."""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=512,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    )

    text = next(b.text for b in response.content if b.type == "text")
    start = text.find("{")
    end = text.rfind("}") + 1
    result = json.loads(text[start:end])

    if not result.get("is_complex"):
        return []

    now = datetime.now(timezone.utc)
    sub_questions = []

    for content in result.get("sub_questions", []):
        sub_id = str(uuid.uuid4())
        sub_q = {
            "id": sub_id,
            "session_id": question["session_id"],
            "anon_id": question["anon_id"],
            "content": content,
            "parent_question_id": question["id"],
            "cluster_id": None,
            "status": "OPEN",
            "ai_status": "PENDING",
            "upvote_count": 0,
            "answer_content": None,
            "created_at": now.isoformat(),
        }
        await db.collection("questions").document(sub_id).set(sub_q)
        sub_questions.append(sub_q)

    # 원 질문 HIDDEN 처리
    await db.collection("questions").document(question["id"]).update({
        "status": "HIDDEN",
        "ai_status": "DONE",
    })

    return sub_questions
