# Dev C 담당: 부적절 질문 AI 필터 (FEAT-020)
import json
import anthropic
from app.core.config import settings
from app.services.ai._common import extract_json

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def filter_questions(questions: list[dict]) -> dict[str, bool]:
    """반환: {question_id: is_blocked}. 응답에 없는 질문은 차단하지 않은 것으로 본다."""
    items = [{"id": q["id"], "content": q["content"]} for q in questions]
    prompt = f"""다음 질문 목록에서 부적절한 질문(욕설, 스팸, 성적 내용, 혐오 표현)을 판정하세요.
JSON만 출력하세요(코드블록 금지): {{"results": [{{"id": "...", "blocked": true}}, ...]}}

질문 목록:
{json.dumps(items, ensure_ascii=False)}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = extract_json(response)
    known = {q["id"] for q in questions}
    return {
        item["id"]: bool(item.get("blocked", False))
        for item in raw.get("results", [])
        if isinstance(item, dict) and item.get("id") in known
    }
