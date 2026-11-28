# API 명세서 — 헷갈림 지도

> Base URL: `/api/v1`  
> 공통 응답: `{"success": true, "data": {...}}` / `{"success": false, "error": {"code": "...", "message": "..."}}`  
> 시간: ISO 8601 UTC | ID: UUID v4 | 필드명: camelCase (예외: 로그인 응답 `access_token`·`token_type`, 입장 요청 `join_code`)  
> 요청 필드는 하위 호환을 위해 snake_case도 허용 (`unit_ids`, `scheduled_at`, `target_level`, `max_length`, `joinCode`)  
> 인증 실패·권한·검증 오류를 포함한 **모든 에러**는 위 `error` 형식으로 응답

---

## 인증 (Dev A)

### POST `/auth/login`
교수 로그인 (FEAT-002)

**Request**
```json
{ "email": "prof@example.com", "password": "secret" }
```

**Response 200**
```json
{ "access_token": "eyJ...", "token_type": "bearer" }
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 401 | UNAUTHORIZED | 이메일/비밀번호 불일치 |

---

## 세션 (Dev A)

### POST `/sessions`
회차 생성 (FEAT-009)  
헤더: `Authorization: Bearer <accessToken>`

**Request**
```json
{
  "title": "2강 미분 기초",
  "unitIds": ["unit-001"],
  "scheduledAt": "2026-11-29T09:00:00Z"
}
```

**Response 201**
```json
{
  "id": "uuid", "title": "...", "unitIds": [],
  "scheduledAt": "...", "status": "READY",
  "joinCode": "K7Q2MX", "joinUrl": "https://example.com/j/K7Q2MX",
  "createdAt": "..."
}
```

---

### PATCH `/sessions/{sessionId}/start`
질문 받기 시작 — READY → ACTIVE (FEAT-011)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{ "sessionId": "uuid", "status": "ACTIVE" }
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 409 | CONFLICT | READY 상태 아님 |

---

### PATCH `/sessions/{sessionId}/end`
수업 종료 — ACTIVE → ENDED (FEAT-011)  
헤더: `Authorization: Bearer <accessToken>`

WS 이벤트 `session.ended` 발행됨.

**Response 200**
```json
{ "sessionId": "uuid", "status": "ENDED" }
```

---

### GET `/sessions/{sessionId}/qr`
QR 이미지 반환 (FEAT-012)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `Content-Type: image/png`

---

### POST `/sessions/join`
학생 익명 입장 (FEAT-013)  
인증 불필요

**Request**
```json
{ "join_code": "K7Q2MX" }
```

**Response 200**
```json
{
  "anonToken": "eyJ...",
  "sessionId": "uuid",
  "sessionTitle": "2강 미분 기초",
  "nickname": "익명의 펭귄 23"
}
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 404 | NOT_FOUND | 존재하지 않는 입장 코드 |

---

## 질문 (Dev B)

### POST `/sessions/{sessionId}/questions`
익명 질문 작성 (FEAT-014)  
헤더: `Authorization: Bearer <anonToken>`

**Request**
```json
{ "content": "미분과 적분의 관계가 뭔가요?" }
```

**Response 201**
```json
{
  "id": "uuid", "content": "...",
  "clusterId": null, "aiStatus": "PENDING",
  "status": "OPEN", "upvoteCount": 0,
  "createdAt": "..."
}
```

WS 이벤트 `question.created` 발행됨 (anonId 미포함).

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 409 | SESSION_NOT_ACTIVE | 세션이 ACTIVE 아님 |
| 429 | RATE_LIMITED | 1분 5개 초과 |

---

### GET `/sessions/{sessionId}/questions`
질문 목록 조회  
헤더: `Authorization: Bearer <accessToken 또는 anonToken>`

> 학생: OPEN/ANSWERED만 조회. 교수: 전체 조회.

**Response 200**
```json
[{
  "id": "...", "content": "...", "status": "OPEN",
  "upvoteCount": 3, "answerContent": null,
  "clusterId": null, "aiStatus": "PENDING", "createdAt": "..."
}]
```

---

### POST `/sessions/{sessionId}/questions/{questionId}/upvote`
나도 궁금해요 (FEAT-017)  
헤더: `Authorization: Bearer <anonToken>`

**Response 200**
```json
{ "questionId": "uuid", "upvoteCount": 5 }
```

WS 이벤트 `question.upvoted` 발행됨.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 409 | CONFLICT | 이미 공감함 |

---

### DELETE `/sessions/{sessionId}/questions/{questionId}/upvote`
공감 취소 (FEAT-017)  
헤더: `Authorization: Bearer <anonToken>`

**Response 200**
```json
{ "questionId": "uuid", "upvoteCount": 4 }
```

---

### PATCH `/sessions/{sessionId}/questions/{questionId}/answer`
교수 답변 작성  
헤더: `Authorization: Bearer <accessToken>`

> **답변 수정 정책**: 이미 답변된 질문(`status: ANSWERED`)에 재호출 시 덮어쓰기 허용 (기존 `PATCH /status`와 동일한 관대한 정책). 수정 금지가 필요한 경우 별도 팀 협의 후 반영.

**Request**
```json
{ "answerContent": "미분은 순간 변화율입니다." }
```

**Response 200**
```json
{ "questionId": "uuid", "answerContent": "미분은 순간 변화율입니다.", "status": "ANSWERED" }
```

WS 이벤트 `question.answered` 발행됨.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 또는 학생 토큰 |
| 404 | NOT_FOUND | 질문 없음 |
| 422 | VALIDATION_ERROR | 빈 답변 / 공백만 |

---

### PATCH `/sessions/{sessionId}/questions/{questionId}/status`
질문 상태 변경 (FEAT-019)  
헤더: `Authorization: Bearer <accessToken>`

**Request**
```json
{ "status": "HIDDEN" }
```

**Response 200**
```json
{ "questionId": "uuid", "status": "HIDDEN" }
```

---

## 보충자료 (Dev B — F-10)

> Dev C(F-09)가 `supplements/{supplementId}` 문서를 생성한 후 교수가 배포를 호출한다.

### POST `/sessions/{sessionId}/supplements/{supplementId}/distribute`
보충자료 배포  
헤더: `Authorization: Bearer <accessToken>`

> 중복 배포 불가. DB 저장 성공 후에만 WS 이벤트 발행.

**Response 200**
```json
{ "supplementId": "uuid", "distributed": true, "distributedAt": "..." }
```

WS 이벤트 `supplement.distributed` 발행됨 (해당 회차 전체).

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 세션 소유자 아님, 보충자료 생성 교수 아님, 학생 토큰 |
| 404 | NOT_FOUND | 보충자료 없음 |
| 409 | CONFLICT | 이미 배포됨 |

---

### GET `/sessions/{sessionId}/supplements/{supplementId}`
보충자료 단건 조회  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{
  "id": "uuid", "unitId": "uuid",
  "explanation": "...", "examples": ["예시1", "예시2"],
  "checkQuestion": "...", "distributed": false,
  "distributedAt": null, "createdAt": "..."
}
```

---

## 클러스터 (Dev C)

### GET `/sessions/{sessionId}/clusters/top`
헷갈리는 주제 Top N (FEAT-025)  
헤더: `Authorization: Bearer <accessToken 또는 anonToken>`  
Query: `limit` (기본 3, 최대 10)

**Response 200**
```json
{
  "updatedAt": "...",
  "items": [
    {
      "rank": 1,
      "clusterId": "uuid",
      "title": "미분의 개념",
      "summary": "...",
      "questionCount": 8,
      "uniqueStudentCount": 12,
      "confusionScore": 72.5,
      "sampleQuestions": ["질문1", "질문2"]
    }
  ]
}
```

---

### GET `/sessions/{sessionId}/clusters/{clusterId}`
클러스터 상세 + 소속 질문 목록 (FEAT-026)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{
  "id": "uuid", "title": "...", "summary": "...",
  "questionCount": 8, "confusionScore": 72.5,
  "questions": [{ "id": "...", "content": "...", "status": "OPEN", ... }]
}
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 클러스터 없음 |

---

## 재설명 초안 / 작업 (Dev C)

### POST `/clusters/{clusterId}/explanation`
재설명 초안 생성 요청 (FEAT-031)  
헤더: `Authorization: Bearer <accessToken>`

**Request**
```json
{
  "style": "비유형",
  "targetLevel": "학부 2학년",
  "maxLength": 600
}
```

**Response 202**
```json
{ "jobId": "uuid", "type": "EXPLANATION_DRAFT" }
```

WS 이벤트 `job.completed` 발행됨 (완료 시, 교수에게만).

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 클러스터 없음 |
| 502 | AI_UPSTREAM_ERROR | AI 호출 3회 실패 |

---

### GET `/jobs/{jobId}`
작업 상태 조회  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{
  "id": "uuid", "type": "EXPLANATION_DRAFT",
  "status": "COMPLETED",
  "result": {
    "headline": "미분은 순간 변화율",
    "explanation": "...",
    "example": "...",
    "checkQuestion": "..."
  },
  "createdAt": "..."
}
```

---

## WebSocket (Dev B)

### `wss://{host}/ws/sessions/{sessionId}?token={token}`
연결 (FEAT-049)  
`token`: accessToken(교수) 또는 anonToken(학생)

**클라이언트 → 서버** (ping만 허용)
```json
{ "event": "ping" }
```

**서버 → 클라이언트** 이벤트 목록

| event | 대상 | data |
|-------|------|------|
| `question.created` | 전체 | `{ questionId, content, aiStatus, upvoteCount, createdAt }` |
| `question.upvoted` | 전체 | `{ questionId, upvoteCount }` |
| `question.answered` | 전체 | `{ questionId, answerContent }` |
| `question.blocked` | 작성자만 | `{ questionId, reason }` |
| `question.decomposed` | 전체 | `{ parentQuestionId, questions: [{ questionId, content, aiStatus, upvoteCount, createdAt }] }` — 복합 질문이 하위 질문으로 나뉨. 원 질문은 목록에서 숨기고 하위 질문을 추가 |
| `supplement.distributed` | 전체 | `{ supplementId, unitId, explanation, examples, checkQuestion }` |
| `cluster.updated` | 전체 | `{ clusterId, rank }` |
| `cluster.top_changed` | 전체 | `{ sessionId }` |
| `session.ended` | 전체 | `{ sessionId }` |
| `job.completed` | 교수만 | `{ jobId, type, result }` — 재설명 초안(EXPLANATION_DRAFT) 완료 시. 보충자료(SUPPLEMENT) 생성은 회차와 무관하므로 이벤트 없이 `GET /jobs/{jobId}` 폴링 |
| `pong` | 요청자 | — |

> 모든 이벤트: `{ "event": "...", "data": {...}, "ts": "ISO8601" }`  
> 재연결 시: `GET /sessions/{id}/clusters/top`으로 최신 상태 복구

---

## 추가 엔드포인트 (구현 기준으로 명세화)

### GET `/sessions`
내 회차 목록 (최신 생성순)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** — `POST /sessions` 응답과 같은 객체의 배열. 추가 필드: `professorId`, `participantCount`, `startedAt`, `endedAt`

### GET `/sessions/{sessionId}`
회차 상세  
헤더: `Authorization: Bearer <accessToken>` — 에러: 403, 404

### GET `/sessions/{sessionId}/stats`
회차 통계  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{
  "participantCount": 32, "questionCount": 18, "answeredCount": 9, "answerRate": 0.5,
  "upvoteCount": 41, "clusterCount": 4,
  "aiStatus": { "done": 15, "pending": 2, "failed": 1 }
}
```

### GET `/sessions/{sessionId}/timeline`
분 단위 질문 수 (첫~마지막 질문 사이 빈 분은 0으로 채움, 시각은 UTC `HH:MM`)  
**Response 200** `[{ "minute": "10:05", "count": 3 }]`

### GET `/sessions/{sessionId}/prior-concepts`
이해도 점수가 낮은 단원 Top 3 (종료된 이전 회차가 없으면 `[]`)  
**Response 200** `[{ "unitId": "uuid", "title": "스택과 큐", "score": 42 }]`

### GET `/sessions/{sessionId}/report`
회차 종료 리포트. `PATCH /sessions/{id}/end` 시 생성됨 (생성 전이면 404)

**Response 200**
```json
{
  "sessionId": "uuid", "title": "...", "endedAt": "...",
  "participantCount": 12, "questionCount": 10, "aiFailedCount": 0,
  "topClusters": [{ "clusterId": "uuid", "title": "...", "confusionScore": 72.5, "questionCount": 4 }],
  "createdAt": "..."
}
```

### 단원 `/units`
헤더: `Authorization: Bearer <accessToken>`

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/units` | 생성. Request `{ "title": "스택과 큐", "description": "..." }` → 201 |
| GET | `/units` | 내 단원 목록 (최신 생성순) |
| GET | `/units/{unitId}` | 상세 (403, 404) |
| DELETE | `/units/{unitId}` | 삭제 → `{ "deleted": "unitId" }` |
| POST | `/units/{unitId}/supplement` | 보충자료 AI 생성 → 202 `{ "jobId", "type": "SUPPLEMENT" }`. 완료 시 `jobId`와 같은 id로 보충자료 생성. `GET /jobs/{jobId}` 폴링 |

단원 객체: `{ "id", "professorId", "title", "description", "createdAt" }`

### GET `/professors/me/concept-scores`
단원별 누적 이해도 (점수 오름차순, 회차 종료 시 갱신)  
**Response 200** `[{ "professorId", "unitId", "questionCount", "uniqueStudentCount", "unresolvedRatio", "score", "updatedAt" }]`

---

## 공통 에러 코드

| HTTP | code | 설명 |
|------|------|------|
| 422 | VALIDATION_ERROR | 요청 값 오류 (`message`에 필드명 포함) |
| 401 | UNAUTHORIZED | 토큰 없음 / 만료 / 위조, 로그인 실패 |
| 403 | FORBIDDEN | 권한 없음 (역할 불일치, 소유자 아님) |
| 404 | NOT_FOUND | 리소스 없음 |
| 409 | CONFLICT | 중복 |
| 409 | SESSION_NOT_ACTIVE | 비활성 세션 |
| 422 | CONTENT_BLOCKED | 부적절 질문 |
| 429 | RATE_LIMITED | 1분 5개 초과 |
| 500 | INTERNAL_ERROR | 서버 오류 |
| 502 | AI_UPSTREAM_ERROR | AI 호출 실패 |
