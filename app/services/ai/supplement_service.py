import anthropic
from app.core.config import settings
from app.services.ai._common import extract_json

_client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


async def generate_supplement(unit_title: str, unit_description: str | None) -> dict:
    prompt = f"""다음 단원에 대한 보충 학습 자료를 생성하세요.

단원: {unit_title}
{f'설명: {unit_description}' if unit_description else ''}

JSON으로 응답:
{{
  "explanation": "보충 설명 (3~5문장)",
  "examples": ["구체적 예시 1", "구체적 예시 2"],
  "check_question": "이해 확인 질문 1개"
}}

JSON만 반환하세요."""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=4096,  # adaptive thinking 토큰 포함
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    )

    return extract_json(response)
