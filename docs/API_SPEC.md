# API 명세서 — 무엇이든 물어보시오

> Base URL: `/api/v1` (예외: `GET /health`, WebSocket `/ws/...`)  
> 공통 응답: `{"success": true, "data": {...}}` / `{"success": false, "error": {"code": "...", "message": "..."}}` — 아래 **Response**는 `data` 부분만 표기  
> 시간: ISO 8601 UTC | ID: UUID v4 | 필드명: camelCase (예외: 로그인 응답 `access_token`·`token_type`)  
> 응답 `data`는 서버에서 snake_case → camelCase로 일괄 변환되며, 내부 필드(`anonId`, `passwordHash`, `isMock`)는 항상 제거됨  
> 요청 필드는 camelCase 기준이며 하위 호환을 위해 snake_case도 허용 (`unit_ids`, `scheduled_at`, `target_level`, `max_length`, `join_code`). 예외: 답변 작성의 `answerContent`는 camelCase만 허용  
> 인증 실패·권한·검증 오류를 포함한 **모든 에러**는 위 `error` 형식으로 응답  
> 인증 헤더: `Authorization: Bearer <token>` — 교수 전용 API에 학생 토큰을 쓰면 403 `FORBIDDEN`, 토큰 없음/만료/위조는 401 `UNAUTHORIZED`

---

## 인증 (Dev A)

### POST `/auth/login`
교수 로그인 (FEAT-002)  
인증 불필요

**Request**
```json
{ "email": "prof@example.com", "password": "secret" }
```

**Response 200** (snake_case 예외)
```json
{ "access_token": "eyJ...", "token_type": "bearer" }
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 401 | UNAUTHORIZED | 이메일/비밀번호 불일치 |
| 422 | VALIDATION_ERROR | 필수 필드 누락 |

---

## 세션 (Dev A)

> 회차 객체: `{ "id", "professorId", "title", "unitIds", "scheduledAt", "status", "joinCode", "joinUrl", "participantCount", "createdAt", "startedAt", "endedAt" }`  
> `startedAt`·`endedAt`은 각각 시작·종료 후에만 존재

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
`unitIds`는 생략 가능 (기본 `[]`)

**Response 201**
```json
{
  "id": "uuid", "professorId": "uuid", "title": "...", "unitIds": [],
  "scheduledAt": "...", "status": "READY",
  "joinCode": "K7Q2MX", "joinUrl": "https://example.com/j/K7Q2MX",
  "participantCount": 0, "createdAt": "..."
}
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 422 | VALIDATION_ERROR | `title`/`scheduledAt` 누락 또는 형식 오류 |

---

### GET `/sessions`
내 회차 목록 (최신 생성순)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** — 회차 객체의 배열

---

### GET `/sessions/{sessionId}`
회차 상세  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** — 회차 객체

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 회차 없음 |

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
| 404 | NOT_FOUND | 회차 없음 |
| 409 | CONFLICT | READY 상태 아님 |

---

### PATCH `/sessions/{sessionId}/end`
수업 종료 — ACTIVE → ENDED (FEAT-011)  
헤더: `Authorization: Bearer <accessToken>`

WS 이벤트 `session.ended` 발행됨. 이어서 종료 리포트(`GET /sessions/{id}/report`)와 단원별 이해도(`GET /professors/me/concept-scores`)를 집계함 (집계 실패해도 종료는 성공 처리).

**Response 200**
```json
{ "sessionId": "uuid", "status": "ENDED" }
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 회차 없음 |
| 409 | CONFLICT | ACTIVE 상태 아님 |

---

### GET `/sessions/{sessionId}/qr`
QR 이미지 반환 (FEAT-012) — `joinUrl`을 담은 PNG  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `Content-Type: image/png`

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 회차 없음 |

---

### POST `/sessions/join`
학생 익명 입장 (FEAT-013)  
인증 불필요

**Request**
```json
{ "join_code": "K7Q2MX" }
```
`joinCode`도 허용. 코드는 앞뒤 공백 제거 후 대소문자 무관하게 비교. 회차 상태(READY/ACTIVE/ENDED)와 무관하게 입장 가능하며, 입장 시 `participantCount` 1 증가.

**Response 200**
```json
{
  "anonToken": "eyJ...",
  "sessionId": "uuid",
  "sessionTitle": "2강 미분 기초",
  "nickname": "익명의 펭귄 23"
}
```
`anonToken`은 발급 후 24시간 유효

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 404 | NOT_FOUND | 존재하지 않는 입장 코드 |

---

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

**에러**: 403 `FORBIDDEN`(소유 교수 아님), 404 `NOT_FOUND`(회차 없음)

---

### GET `/sessions/{sessionId}/timeline`
분 단위 질문 수 (첫~마지막 질문 사이 빈 분은 0으로 채움, 시각은 UTC `HH:MM`, 질문이 없으면 `[]`)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `[{ "minute": "10:05", "count": 3 }]`

**에러**: 403, 404

---

### GET `/sessions/{sessionId}/prior-concepts`
이해도 점수가 낮은 단원 Top 3 — 교수의 누적 이해도(`concept_scores`) 중 점수 오름차순 3개. 현재 회차 외에 종료된 회차가 없으면 `[]`  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `[{ "unitId": "uuid", "title": "스택과 큐", "score": 42 }]`

**에러**: 403, 404

---

### GET `/sessions/{sessionId}/report`
회차 종료 리포트. `PATCH /sessions/{id}/end` 시 생성됨  
헤더: `Authorization: Bearer <accessToken>`

**Response 200**
```json
{
  "sessionId": "uuid", "title": "...", "endedAt": "...",
  "participantCount": 12, "questionCount": 10, "aiFailedCount": 0,
  "topClusters": [{ "clusterId": "uuid", "title": "...", "confusionScore": 72.5, "questionCount": 4 }],
  "createdAt": "..."
}
```
`topClusters`는 `confusionScore` 내림차순 최대 3개

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 회차 없음 또는 리포트 미생성 |

---

### GET `/sessions/{sessionId}/report/pdf`
수업 리포트 PDF 다운로드 (클러스터 혼란도 순위 + 수업 통계)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="report_{sessionId 앞 8자}.pdf"`  
리포트 문서가 아직 없어도 회차·클러스터 정보로 PDF를 생성함

**에러**: 403 `FORBIDDEN`(소유 교수 아님), 404 `NOT_FOUND`(회차 없음)

---

## 질문 (Dev B)

> 질문 객체: `{ "id", "content", "clusterId", "aiStatus", "status", "upvoteCount", "answerContent", "createdAt" }`  
> `status`: `OPEN` | `ANSWERED` | `HIDDEN`, `aiStatus`: `PENDING` | `DONE` | `FAILED`  
> 구 경로 `/api/v1/questions/sessions/{sessionId}/questions...`도 동일하게 동작 (호환용, OpenAPI 문서에는 숨김 — 프론트 전환 후 제거 예정)

### POST `/sessions/{sessionId}/questions`
익명 질문 작성 (FEAT-014)  
헤더: `Authorization: Bearer <anonToken>`

**Request**
```json
{ "content": "미분과 적분의 관계가 뭔가요?" }
```
`content`: 1~500자, 공백만 불가

**Response 201** — 질문 객체
```json
{
  "id": "uuid", "content": "...",
  "clusterId": null, "aiStatus": "PENDING",
  "status": "OPEN", "upvoteCount": 0,
  "answerContent": null, "createdAt": "..."
}
```

WS 이벤트 `question.created` 발행됨 (anonId 미포함). 이후 AI 배치 분석이 비동기로 진행됨 (`aiStatus`: PENDING → DONE/FAILED, 결과에 따라 `question.blocked`·`question.decomposed`·`cluster.updated`·`cluster.top_changed` 발행).

> 키워드 필터에 걸린 질문은 AI 없이 즉시 차단: 201로 `status: "HIDDEN"`, `aiStatus: "DONE"`인 질문 객체를 반환하고, `question.created` 대신 `question.blocked`를 작성자에게만 발행

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 토큰의 회차와 경로 `sessionId` 불일치, 교수 토큰 |
| 404 | NOT_FOUND | 회차 없음 |
| 409 | SESSION_NOT_ACTIVE | 세션이 ACTIVE 아님 |
| 422 | VALIDATION_ERROR | 빈 내용 / 공백만 / 500자 초과 |
| 429 | RATE_LIMITED | 1분 5개 초과 |

---

### GET `/sessions/{sessionId}/questions`
질문 목록 조회  
헤더: `Authorization: Bearer <accessToken 또는 anonToken>`

> 학생: OPEN/ANSWERED만 조회. 교수: 본인 회차의 전체(HIDDEN 포함) 조회.

**Response 200** — 질문 객체의 배열
```json
[{
  "id": "...", "content": "...", "status": "OPEN",
  "upvoteCount": 3, "answerContent": null,
  "clusterId": null, "aiStatus": "PENDING", "createdAt": "..."
}]
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 교수: 소유 교수 아님(회차 없음 포함) / 학생: 토큰의 회차와 경로 `sessionId` 불일치 |

---

### POST `/sessions/{sessionId}/questions/{questionId}/upvote`
나도 궁금해요 (FEAT-017)  
헤더: `Authorization: Bearer <anonToken>`

**Response 200**
```json
{ "questionId": "uuid", "upvoteCount": 5 }
```

WS 이벤트 `question.upvoted` 발행됨. 질문이 클러스터에 속해 있으면 해당 클러스터의 헷갈림 점수 재계산.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 토큰의 회차와 경로 불일치, 해당 회차의 질문 아님 |
| 404 | NOT_FOUND | 질문 없음 |
| 409 | CONFLICT | 이미 공감함 |

---

### DELETE `/sessions/{sessionId}/questions/{questionId}/upvote`
공감 취소 (FEAT-017)  
헤더: `Authorization: Bearer <anonToken>`

**Response 200**
```json
{ "questionId": "uuid", "upvoteCount": 4 }
```

WS 이벤트 `question.upvoted` 발행됨 (감소된 `upvoteCount`). 카운트는 0 미만으로 내려가지 않음.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 토큰의 회차와 경로 불일치 |
| 404 | NOT_FOUND | 질문 없음 |
| 409 | CONFLICT | 공감한 적 없음 |

---

### PATCH `/sessions/{sessionId}/questions/{questionId}/answer`
교수 답변 작성  
헤더: `Authorization: Bearer <accessToken>`

> **답변 수정 정책**: 이미 답변된 질문(`status: ANSWERED`)에 재호출 시 덮어쓰기 허용 (기존 `PATCH /status`와 동일한 관대한 정책). 수정 금지가 필요한 경우 별도 팀 협의 후 반영.

**Request**
```json
{ "answerContent": "미분은 순간 변화율입니다." }
```
`answerContent`: 1~2000자, 공백만 불가 (camelCase만 허용)

**Response 200**
```json
{ "questionId": "uuid", "answerContent": "미분은 순간 변화율입니다.", "status": "ANSWERED" }
```

WS 이벤트 `question.answered` 발행됨 (DB 저장 성공 후). 질문이 클러스터에 속해 있으면 해당 클러스터의 헷갈림 점수 재계산.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님(회차 없음 포함), 해당 회차의 질문 아님, 학생 토큰 |
| 404 | NOT_FOUND | 질문 없음 |
| 422 | VALIDATION_ERROR | 빈 답변 / 공백만 / 2000자 초과 |
| 500 | INTERNAL_ERROR | 답변 저장 실패 |

---

### PATCH `/sessions/{sessionId}/questions/{questionId}/status`
질문 상태 변경 (FEAT-019)  
헤더: `Authorization: Bearer <accessToken>`

**Request**
```json
{ "status": "HIDDEN" }
```
`status`: `OPEN` | `ANSWERED` | `HIDDEN`

**Response 200**
```json
{ "questionId": "uuid", "status": "HIDDEN" }
```

WS 이벤트 없음. 질문이 클러스터에 속해 있으면 해당 클러스터의 헷갈림 점수 재계산.

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님(회차 없음 포함), 해당 회차의 질문 아님 |
| 404 | NOT_FOUND | 질문 없음 |
| 422 | VALIDATION_ERROR | 허용되지 않은 `status` 값 |

---

## 보충자료 (Dev B — F-10)

> 보충자료는 `POST /units/{unitId}/supplement`로 AI 생성된 후(보충자료 id = `jobId`) 교수가 배포를 호출한다.

### POST `/sessions/{sessionId}/supplements/{supplementId}/distribute`
보충자료 배포  
헤더: `Authorization: Bearer <accessToken>`

> 중복 배포 불가 (트랜잭션으로 보호). DB 저장 성공 후에만 WS 이벤트 발행.

**Response 200**
```json
{ "supplementId": "uuid", "distributed": true, "distributedAt": "..." }
```

WS 이벤트 `supplement.distributed` 발행됨 (해당 회차 전체).

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 세션 소유자 아님(회차 없음 포함), 보충자료 생성 교수 아님, 학생 토큰 |
| 404 | NOT_FOUND | 보충자료 없음 |
| 409 | CONFLICT | 이미 배포됨 |
| 500 | INTERNAL_ERROR | 배포 처리 실패 |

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

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 세션 소유자 아님(회차 없음 포함), 보충자료 생성 교수 아님 |
| 404 | NOT_FOUND | 보충자료 없음 |

---

## 클러스터 (Dev C)

### GET `/sessions/{sessionId}/clusters/top`
헷갈리는 주제 Top N (FEAT-025) — `confusionScore` 내림차순  
헤더: `Authorization: Bearer <accessToken 또는 anonToken>`  
Query: `limit` (기본 3, 1~10, 범위 밖이면 422)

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
      "unitId": "uuid",
      "sampleQuestions": ["질문1", "질문2"]
    }
  ]
}
```
`updatedAt`은 응답 생성 시각, `sampleQuestions`는 클러스터의 OPEN 질문 최대 3개, `unitId`는 단원 미배정 시 `null`

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 교수: 소유 교수 아님 / 학생: 토큰의 회차와 경로 `sessionId` 불일치 |
| 404 | NOT_FOUND | 회차 없음 (교수 토큰) |
| 422 | VALIDATION_ERROR | `limit` 범위 밖 |

---

### GET `/sessions/{sessionId}/clusters/{clusterId}`
클러스터 상세 + 소속 질문 목록 (FEAT-026)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** — 클러스터 문서 전체 + `questions`
```json
{
  "id": "uuid", "sessionId": "uuid", "title": "...", "summary": "...",
  "questionCount": 8, "uniqueStudentCount": 6, "confusionScore": 72.5,
  "rank": 1, "unitId": "uuid", "status": "ACTIVE", "updatedAt": "...",
  "questions": [{ "id": "...", "sessionId": "...", "content": "...", "status": "OPEN", "upvoteCount": 2, "clusterId": "...", ... }]
}
```
`questions`는 소속 질문 문서 전체(HIDDEN 포함, `anonId` 제외)

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 (회차 없음 포함) |
| 404 | NOT_FOUND | 클러스터 없음 |

---

## 재설명 초안 / 작업 (Dev C)

### POST `/clusters/{clusterId}/explanation`
재설명 초안 생성 (FEAT-031) — **동기 방식**: AI 호출 후 결과를 즉시 반환 (3~8초 소요). 결과는 `jobs`에 `COMPLETED` 상태로 저장됨  
헤더: `Authorization: Bearer <accessToken>`

**Request** (모두 생략 가능)
```json
{
  "style": "비유형",
  "targetLevel": "학부 2학년",
  "maxLength": 600
}
```
기본값: `style` "쉽고 친근하게", `targetLevel` "학부 1학년", `maxLength` 800

**Response 200**
```json
{
  "jobId": "uuid",
  "clusterId": "uuid",
  "result": {
    "headline": "미분은 순간 변화율",
    "explanation": "...",
    "example": "...",
    "checkQuestion": "..."
  },
  "pdfUrl": "/api/v1/jobs/{jobId}/pdf"
}
```

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 소유 교수 아님 |
| 404 | NOT_FOUND | 클러스터 없음 |
| 500 | AI_ERROR | AI 생성 실패 |

---

### GET `/jobs/{jobId}`
작업 상태 조회 — 작업 문서 전체 반환  
헤더: `Authorization: Bearer <accessToken>`

`status`: `PENDING` | `PROCESSING` | `COMPLETED` | `FAILED` (재설명 초안은 항상 `COMPLETED`로 생성)

**Response 200** (재설명 초안)
```json
{
  "id": "uuid", "type": "EXPLANATION_DRAFT",
  "clusterId": "uuid", "sessionId": "uuid", "professorId": "uuid",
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

**Response 200** (보충자료)
```json
{
  "id": "uuid", "type": "SUPPLEMENT",
  "unitId": "uuid", "professorId": "uuid",
  "status": "COMPLETED",
  "result": { "explanation": "...", "examples": ["..."], "checkQuestion": "..." },
  "createdAt": "..."
}
```
완료 전에는 `result: null`

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 작업 소유 교수 아님 |
| 404 | NOT_FOUND | 작업 없음 |

---

### GET `/jobs/{jobId}/pdf`
재설명 초안 PDF 다운로드  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="explanation_{jobId 앞 8자}.pdf"`

**에러**
| 상태 | code | 조건 |
|------|------|------|
| 403 | FORBIDDEN | 작업 소유 교수 아님 |
| 404 | NOT_FOUND | 작업 없음 |
| 409 | NOT_READY | 작업이 COMPLETED가 아니거나 결과 없음 |

---

## 단원 `/units`
헤더: `Authorization: Bearer <accessToken>`

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/units` | 생성. Request `{ "title": "스택과 큐", "description": "..." }` (`title` 1~100자, `description` 선택) → 201 단원 객체. 검증 실패 422 |
| GET | `/units` | 내 단원 목록 (최신 생성순) |
| GET | `/units/{unitId}` | 상세 (403, 404) |
| DELETE | `/units/{unitId}` | 삭제 → `{ "deleted": "unitId" }` (403, 404) |
| POST | `/units/{unitId}/supplement` | 보충자료 AI 생성 (비동기) → 202 `{ "jobId", "type": "SUPPLEMENT" }` (403, 404). 완료 시 `jobId`와 같은 id로 보충자료 생성. WS 알림 없음 — `GET /jobs/{jobId}` 폴링 |

단원 객체: `{ "id", "professorId", "title", "description", "createdAt" }`

---

## 교수

### GET `/professors/me/concept-scores`
단원별 누적 이해도 (점수 오름차순, 회차 종료 시 갱신)  
헤더: `Authorization: Bearer <accessToken>`

**Response 200** `[{ "professorId", "unitId", "questionCount", "uniqueStudentCount", "unresolvedRatio", "score", "updatedAt" }]`

---

## 기타

### GET `/health` (Base URL 밖)
헬스 체크. 인증 불필요  
**Response 200** `{ "success": true, "data": { "status": "ok" } }`

---

## WebSocket (Dev B)

### `wss://{host}/ws/sessions/{sessionId}?token={token}`
연결 (FEAT-049) — Base URL(`/api/v1`) 밖  
`token`: accessToken(교수) 또는 anonToken(학생)

**연결 거부 (close code)**
| code | 조건 |
|------|------|
| 4001 | 토큰 검증 실패, 알 수 없는 역할 |
| 4003 | 학생 토큰의 회차와 경로 불일치, 교수가 회차 소유자 아님(회차 없음 포함) |

**클라이언트 → 서버** (ping만 처리, 그 외 메시지는 무시)
```json
{ "event": "ping" }
```
서버는 `{ "event": "pong" }`으로 응답하며, 35초간 메시지가 없으면 서버가 먼저 `pong`을 보냄

**서버 → 클라이언트** 이벤트 목록

| event | 대상 | data |
|-------|------|------|
| `question.created` | 전체 | `{ questionId, content, aiStatus, upvoteCount, createdAt }` |
| `question.upvoted` | 전체 | `{ questionId, upvoteCount }` — 공감·공감 취소 모두 |
| `question.answered` | 전체 | `{ questionId, answerContent }` |
| `question.blocked` | 작성자만 | `{ questionId, reason }` — 작성 시 키워드 필터 또는 AI 분석에서 차단 |
| `question.decomposed` | 전체 | `{ parentQuestionId, questions: [{ questionId, content, aiStatus, upvoteCount, createdAt }] }` — 복합 질문이 하위 질문으로 나뉨. 원 질문은 목록에서 숨기고 하위 질문을 추가 |
| `supplement.distributed` | 전체 | `{ supplementId, unitId, explanation, examples, checkQuestion }` |
| `cluster.updated` | 전체 | `{ clusterId, rank }` — AI 배치 처리 후 회차의 모든 클러스터마다 발행 |
| `cluster.top_changed` | 전체 | `{ sessionId }` — Top 3 구성·순서가 바뀐 경우 |
| `session.ended` | 전체 | `{ sessionId }` |
| `pong` | 요청자 | — (`data`·`ts` 없음) |

> `pong`을 제외한 모든 이벤트: `{ "event": "...", "data": {...}, "ts": "ISO8601" }`  
> 재연결 시: `GET /sessions/{id}/clusters/top`으로 최신 상태 복구  
> ~~`job.completed`~~ (미구현): 재설명 초안이 동기 방식으로 바뀌어 발행하지 않음. 보충자료 생성 완료도 이벤트 없이 `GET /jobs/{jobId}` 폴링

---

## 공통 에러 코드

| HTTP | code | 설명 |
|------|------|------|
| 422 | VALIDATION_ERROR | 요청 값 오류 (`message`에 필드명 포함) |
| 401 | UNAUTHORIZED | 토큰 없음 / 만료 / 위조, 로그인 실패 |
| 403 | FORBIDDEN | 권한 없음 (역할 불일치, 소유자 아님) |
| 404 | NOT_FOUND | 리소스 없음 (존재하지 않는 경로 포함) |
| 405 | METHOD_NOT_ALLOWED | 허용되지 않은 메서드 |
| 409 | CONFLICT | 중복 / 상태 전이 불가 |
| 409 | SESSION_NOT_ACTIVE | 비활성 세션 |
| 409 | NOT_READY | 작업 미완료 (재설명 초안 PDF) |
| 429 | RATE_LIMITED | 1분 5개 초과 |
| 500 | INTERNAL_ERROR | 서버 오류 |
| 500 | AI_ERROR | AI 생성 실패 (재설명 초안) |

> 이전 명세의 `422 CONTENT_BLOCKED`(부적절 질문)와 `502 AI_UPSTREAM_ERROR`는 코드에 없음. 부적절 질문은 201로 저장 후 `question.blocked` 이벤트로 알리고, AI 실패는 `500 AI_ERROR` 또는 `aiStatus: FAILED`/작업 `status: FAILED`로 표현됨
