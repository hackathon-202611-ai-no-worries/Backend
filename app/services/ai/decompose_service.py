import json
import uuid
from datetime import datetime, timezone
import anthropic
from app.core.config import settings
from app.services.ai._common import extract_json

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

# adaptive thinking의 사고 토큰도 max_tokens에 포함되므로 여유를 둔다
# (작으면 텍스트 블록 없이 끝나 파싱이 실패한다)
_MAX_TOKENS = 4096


async def decompose_if_complex(question: dict, db) -> list[dict]:
    """복합 질문이면 하위 질문 목록 반환 후 Firestore 저장. 단순 질문이면 빈 리스트."""
    prompt = f"""다음 질문이 독립적인 여러 개의 질문을 포함하는 복합 질문인지 판단하세요.

질문: {json.dumps(question['content'], ensure_ascii=False)}

복합 질문이면 JSON으로 하위 질문 목록을 반환하세요:
{{"is_complex": true, "sub_questions": ["하위 질문1", "하위 질문2"]}}

단순 질문이면:
{{"is_complex": false, "sub_questions": []}}

JSON만 출력하세요(코드블록 금지)."""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=_MAX_TOKENS,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    )

    result = extract_json(response)
    subs_text = [
        s.strip() for s in result.get("sub_questions", [])
        if isinstance(s, str) and s.strip()
    ]

    # 하위 질문이 2개 미만이면 쪼갤 의미가 없으므로 원 질문 유지
    if not result.get("is_complex") or len(subs_text) < 2:
        return []

    now = datetime.now(timezone.utc)
    sub_questions = []

    for content in subs_text:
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
