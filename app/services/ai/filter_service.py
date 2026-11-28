# Dev C 담당: 부적절 질문 AI 필터 (FEAT-020)
import json
import anthropic
from app.core.config import settings

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def filter_questions(questions: list[dict]) -> dict[str, bool]:
    """반환: {question_id: is_blocked}"""
    items = [{"id": q["id"], "content": q["content"]} for q in questions]
    prompt = f"""다음 질문 목록에서 부적절한 질문(욕설, 스팸, 성적 내용, 혐오 표현)을 판정하세요.
JSON으로 응답하세요: {{"results": [{{"id": "...", "blocked": true}}, ...]}}

질문 목록:
{json.dumps(items, ensure_ascii=False)}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )

    text = next(b.text for b in response.content if b.type == "text")
    # JSON 블록만 추출
    start = text.find("{")
    end = text.rfind("}") + 1
    raw = json.loads(text[start:end])
    results = raw.get("results", [])
    return {item["id"]: item.get("blocked", False) for item in results}
