"""AI 호출 공통 유틸: 응답 JSON 추출, 재시도, 로깅.

- 재시도해도 소용없는 에러(인증·권한·잘못된 요청·모델 없음)는 즉시 중단한다.
- SDK가 429/5xx/연결 오류를 이미 자체 재시도하므로 여기서는 그 외 일시 오류와
  응답 파싱 실패(JSON 깨짐, 텍스트 블록 없음)를 재시도한다.
- 로그에는 질문 본문을 남기지 않는다 (label·에러 종류·request_id만).
"""
import asyncio
import json
import logging
from typing import Awaitable, Callable, TypeVar

import anthropic

from app.core.config import settings

logger = logging.getLogger("app.ai")

T = TypeVar("T")

# 테스트에서 0으로 패치해 대기 없이 돌린다
RETRY_BASE_DELAY_SEC = 1.0

_NON_RETRYABLE = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.BadRequestError,
    anthropic.NotFoundError,
)


def make_client() -> anthropic.AsyncAnthropic:
    """모든 AI 서비스가 같은 설정(키·프록시 주소)으로 클라이언트를 만들도록 한 곳에서 생성."""
    return anthropic.AsyncAnthropic(
        api_key=settings.ANTHROPIC_API_KEY,
        base_url=settings.ANTHROPIC_BASE_URL or None,
    )


class AIResponseError(Exception):
    """모델 응답에서 기대한 JSON을 얻지 못함."""


def extract_json(response) -> dict:
    """응답의 첫 text 블록에서 JSON 객체를 꺼낸다 (```json 펜스·앞뒤 설명 허용)."""
    text = next((b.text for b in response.content if getattr(b, "type", None) == "text"), None)
    if text is None:
        raise AIResponseError(
            f"text 블록 없음 (stop_reason={getattr(response, 'stop_reason', None)})"
        )
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end <= start:
        raise AIResponseError("응답에 JSON 객체 없음")
    try:
        return json.loads(text[start:end])
    except json.JSONDecodeError as e:
        raise AIResponseError(f"JSON 파싱 실패: {e}") from e


def is_retryable(exc: BaseException) -> bool:
    return not isinstance(exc, _NON_RETRYABLE)


def describe(exc: BaseException) -> str:
    """로그용 에러 요약 (본문 없이 종류·상태코드·request_id)."""
    parts = [type(exc).__name__]
    status = getattr(exc, "status_code", None)
    if status:
        parts.append(f"status={status}")
    req_id = getattr(exc, "request_id", None)
    if req_id:
        parts.append(f"request_id={req_id}")
    msg = getattr(exc, "message", None) or str(exc)
    if msg:
        parts.append(msg[:200])
    return " ".join(parts)


async def with_retry(fn: Callable[[], Awaitable[T]], *, label: str, attempts: int) -> T:
    """fn을 최대 attempts회 실행. 재시도 불가 에러는 즉시 다시 던진다. 지수 백오프(1s, 2s, 4s…)."""
    last: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return await fn()
        except Exception as e:  # noqa: BLE001 — 아래에서 분류 후 재전파
            last = e
            if not is_retryable(e):
                logger.error("AI %s 실패 (재시도 불가): %s", label, describe(e))
                raise
            logger.warning("AI %s 실패 %d/%d: %s", label, attempt, attempts, describe(e))
            if attempt < attempts:
                await asyncio.sleep(RETRY_BASE_DELAY_SEC * (2 ** (attempt - 1)))
    assert last is not None
    raise last
