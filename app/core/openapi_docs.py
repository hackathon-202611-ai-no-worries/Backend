"""Swagger(OpenAPI) 문서용 공통 설명·응답 예시 헬퍼.

라우트가 JSONResponse를 직접 반환하므로 FastAPI가 응답 스키마를 추론하지 못한다.
여기서 정의한 예시를 각 라우트 데코레이터의 `responses=`에 넣어 프론트가 Swagger에서
실제 응답 형태를 확인할 수 있게 한다. (응답 본문 자체는 바꾸지 않는다)
"""
from typing import Any

from app.core.casing import camelize

API_DESCRIPTION = """
헷갈림 지도 백엔드 API 문서입니다.

## 인증
우측 상단 **Authorize** 버튼에 토큰만 입력하세요 (`Bearer ` 접두어 불필요).

| 역할 | 토큰 발급 | 사용처 |
|---|---|---|
| 교수 (`PROFESSOR`) | `POST /api/v1/auth/login` → `access_token` | 세션·단원·리포트 등 교수 API |
| 학생 (`ANON`) | `POST /api/v1/sessions/join` → `anon_token` (24시간 유효) | 질문 작성·공감, 질문 목록 |

## 응답 형식
성공:
```json
{"success": true, "data": { ... }}
```
실패 (라우트에서 처리하는 에러):
```json
{"success": false, "error": {"code": "NOT_FOUND", "message": "세션을 찾을 수 없습니다."}}
```
모든 에러가 이 형식입니다:
- 토큰 없음·만료·위조 → `401 UNAUTHORIZED`
- 역할 불일치(학생 토큰으로 교수 API 등)·소유자 아님 → `403 FORBIDDEN`
- 요청 값 검증 실패 → `422 VALIDATION_ERROR` (`message`에 문제 필드 포함)

## 필드 표기
- 응답·요청 필드는 **camelCase** 입니다 (예외: 로그인 응답 `access_token`, 입장 요청 `join_code`).
- 요청은 기존 snake_case도 당분간 받습니다.
- 질문 API 경로는 `/api/v1/sessions/{id}/questions...` 입니다. 구 경로 `/api/v1/questions/sessions/...`도 당분간 동작합니다.

## WebSocket
`ws(s)://{host}/ws/sessions/{session_id}?token={JWT}` — 교수/학생 토큰 모두 가능.

- 연결 거부 코드: `4001` 토큰 오류, `4003` 해당 세션 권한 없음
- 클라이언트 → 서버: `{"event": "ping"}` → 서버 응답 `{"event": "pong"}` (35초 무응답 시 서버가 pong 발송)
- 서버 → 클라이언트 이벤트 (`{"event", "data", "ts"}`):

| event | data |
|---|---|
| `question.created` | `questionId, content, aiStatus, upvoteCount, createdAt` |
| `question.upvoted` | `questionId, upvoteCount` |
| `question.answered` | `questionId, answerContent` |
| `question.blocked` (작성자만) | `questionId, reason` |
| `question.decomposed` | `parentQuestionId, questions[]` (원 질문 숨기고 하위 질문 추가) |
| `cluster.updated` | `clusterId, rank` |
| `cluster.top_changed` | `sessionId` → `GET .../clusters/top` 재조회 |
| `session.ended` | `sessionId` |
| `job.completed` (교수만) | `jobId, type, result` — 재설명 초안 완료. 보충자료 생성 완료는 `GET /jobs/{jobId}` 폴링 |
| `supplement.distributed` | `supplementId, unitId, explanation, examples, checkQuestion` |
"""

TAGS_METADATA = [
    {"name": "auth", "description": "교수 로그인"},
    {"name": "sessions", "description": "수업 회차 생성·시작·종료, QR, 학생 입장, 통계/리포트"},
    {"name": "questions", "description": "익명 질문 작성·조회·공감·답변"},
    {"name": "clusters", "description": "AI가 묶은 헷갈림 클러스터 (Top N, 상세)"},
    {"name": "jobs", "description": "비동기 AI 작업 (재설명 초안) 생성 및 상태 폴링"},
    {"name": "units", "description": "단원 관리 및 보충자료 생성"},
    {"name": "supplements", "description": "보충자료 조회·학생 배포"},
    {"name": "professors", "description": "교수 본인 데이터 (개념 이해도)"},
]

_ERROR_MESSAGES = {
    401: ("UNAUTHORIZED", "인증에 실패했습니다."),
    403: ("FORBIDDEN", "권한이 없습니다."),
    404: ("NOT_FOUND", "리소스를 찾을 수 없습니다."),
    409: ("CONFLICT", "현재 상태에서 처리할 수 없는 요청입니다."),
    429: ("RATE_LIMITED", "1분에 5개까지만 질문할 수 있습니다."),
    500: ("INTERNAL_ERROR", "처리에 실패했습니다."),
}


def _envelope(data: Any) -> dict:
    return {"success": True, "data": data}


def success(data: Any, status: int = 200, description: str = "성공", raw: bool = False) -> dict:
    """실제 응답과 같은 변환(camelCase, 내부 필드 제거)을 거친 예시를 만든다."""
    return {
        status: {
            "description": description,
            "content": {"application/json": {"example": _envelope(data if raw else camelize(data))}},
        }
    }


def errors(*statuses: int, **overrides: tuple[str, str]) -> dict:
    """errors(404, 409, s409=("SESSION_NOT_ACTIVE", "진행 중인 수업이 아닙니다."))"""
    result: dict = {}
    for status in statuses:
        code, message = overrides.get(f"s{status}", _ERROR_MESSAGES[status])
        result[status] = {
            "description": code,
            "content": {
                "application/json": {
                    "example": {"success": False, "error": {"code": code, "message": message}}
                }
            },
        }
    return result


def responses(*parts: dict) -> dict:
    merged: dict = {}
    for p in parts:
        merged.update(p)
    return merged


# ── 공통 예시 데이터 ──────────────────────────────────────────────────────────

SESSION_EXAMPLE = {
    "id": "3f2b1c9e-0000-4000-8000-000000000001",
    "professor_id": "prof-uuid",
    "title": "자료구조 5주차",
    "unit_ids": ["unit-uuid-1"],
    "scheduled_at": "2026-12-01T09:00:00+00:00",
    "status": "READY",
    "join_code": "AB12CD",
    "join_url": "http://localhost:3000/j/AB12CD",
    "created_at": "2026-11-29T10:00:00+00:00",
    "participant_count": 0,
}

QUESTION_EXAMPLE = {
    "id": "q-uuid",
    "content": "스택과 큐의 차이가 헷갈려요",
    "clusterId": None,
    "aiStatus": "PENDING",
    "status": "OPEN",
    "upvoteCount": 0,
    "answerContent": None,
    "createdAt": "2026-11-29T10:05:00+00:00",
}

UNIT_EXAMPLE = {
    "id": "unit-uuid-1",
    "professor_id": "prof-uuid",
    "title": "스택과 큐",
    "description": "LIFO/FIFO 구조",
    "created_at": "2026-11-29T10:00:00+00:00",
}

SUPPLEMENT_EXAMPLE = {
    "id": "supp-uuid",
    "unitId": "unit-uuid-1",
    "explanation": "스택은 마지막에 넣은 것을 먼저 꺼냅니다...",
    "examples": ["접시 쌓기", "브라우저 뒤로가기"],
    "checkQuestion": "push(1), push(2), pop()의 결과는?",
    "distributed": False,
    "distributedAt": None,
    "createdAt": "2026-11-29T10:30:00+00:00",
}
