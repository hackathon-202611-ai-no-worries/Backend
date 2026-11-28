# Dev C 담당: 재설명 초안 생성 AI 호출 (FEAT-031)
from app.core.config import settings
from app.services.ai._common import make_client, extract_json

_client = make_client()


async def generate_explanation(
    cluster: dict,
    style: str,
    target_level: str,
    max_length: int,
    questions: list[str] | None = None,
) -> dict:
    q_section = ""
    if questions:
        q_list = "\n".join(f"- {q}" for q in questions[:20])
        q_section = f"\n\n학생들이 실제로 한 질문들:\n{q_list}"

    prompt = f"""수업에서 학생들이 혼란을 겪은 개념에 대한 재설명 초안을 작성하세요.

주제: {cluster['title']}
요약: {cluster.get('summary', '')}
설명 스타일: {style}
대상 수준: {target_level}
최대 길이: {max_length}자{q_section}

학생들이 실제로 헷갈려한 부분을 중심으로 설명하세요.

JSON만 출력하세요 (코드블록 금지):
{{"headline": "핵심을 한 줄로 요약", "explanation": "재설명 본문 (학생 질문 반영)", "example": "구체적인 예시 코드나 비유", "checkQuestion": "이해 확인을 위한 질문"}}"""

    response = await _client.messages.create(
        model=settings.ANTHROPIC_MODEL,
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )

    return extract_json(response)
