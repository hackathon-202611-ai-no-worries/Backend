# Dev C 담당: 부적절 질문 AI 필터 (FEAT-020)
import json
from openai import AsyncOpenAI
from app.core.config import settings

_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)


async def filter_questions(questions: list[dict]) -> dict[str, bool]:
    """반환: {question_id: is_blocked}"""
    items = [{"id": q["id"], "content": q["content"]} for q in questions]
    prompt = f"""다음 질문 목록에서 부적절한 질문(욕설, 스팸, 성적 내용, 혐오 표현)을 판정하세요.
JSON 배열로 응답하세요: [{{"id": "...", "blocked": true/false}}, ...]

질문 목록:
{json.dumps(items, ensure_ascii=False)}"""

    response = await _client.chat.completions.create(
        model=settings.OPENAI_MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0,
    )

    raw = json.loads(response.choices[0].message.content)
    results = raw if isinstance(raw, list) else raw.get("results", [])
    return {item["id"]: item.get("blocked", False) for item in results}
