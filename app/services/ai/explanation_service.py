# Dev C 담당: 재설명 초안 생성 AI 호출 (FEAT-031)
import json
import anthropic
from app.core.config import settings

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def generate_explanation(
    cluster: dict,
    style: str,
    target_level: str,
    max_length: int,
) -> dict:
    prompt = f"""수업에서 학생들이 혼란을 겪은 주제에 대한 재설명 초안을 작성하세요.

주제: {cluster['title']}
요약: {cluster['summary']}
설명 스타일: {style}
대상 수준: {target_level}
최대 길이: {max_length}자

JSON으로 응답:
{{
  "headline": "한 줄 핵심 요약",
  "explanation": "재설명 본문",
  "example": "구체적 예시",
  "check_question": "이해 확인 질문"
}}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=2048,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    )

    text = next(b.text for b in response.content if b.type == "text")
    start = text.find("{")
    end = text.rfind("}") + 1
    return json.loads(text[start:end])
