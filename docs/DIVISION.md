# 백엔드 3인 분담표

## 1차 (구현 완료)

### Dev A — 인증 + 세션

| 파일 | 내용 |
|------|------|
| `app/api/v1/auth/routes.py` | POST /auth/login (FEAT-002) |
| `app/api/v1/sessions/routes.py` | POST /sessions, PATCH start/end, GET qr, POST join (FEAT-009,011,012,013) |
| `app/core/security.py` | JWT 발급/검증, bcrypt, 익명 토큰 |
| `app/core/firebase.py` | Firebase Admin SDK 초기화 |
| `app/core/config.py` | 환경변수 |
| `app/services/qr_service.py` | QR PNG 생성 |
| `tests/test_auth/` | 로그인 테스트 |
| `tests/test_sessions/` | 세션 CRUD 테스트 |

**완료 기준**
- [ ] 로그인 성공/실패 테스트 통과
- [ ] 회차 생성 → start → end 플로우 테스트 통과
- [ ] QR 반환 image/png 확인
- [ ] 익명 토큰 발급 및 JWT 검증 통과

---

### Dev B — 질문 + 공감 + WebSocket

| 파일 | 내용 |
|------|------|
| `app/api/v1/questions/routes.py` | POST/GET questions, POST/DELETE upvote, PATCH status (FEAT-014,017,019) |
| `app/ws/handler.py` | WS 엔드포인트 (FEAT-049) |
| `app/ws/event_bus.py` | 메모리 내 pub/sub |
| `tests/test_questions/` | 질문 테스트 |

**완료 기준**
- [ ] 질문 작성 → `question.created` WS 수신 확인
- [ ] 레이트 리밋 429 반환 확인
- [ ] 공감 중복 409 반환 확인
- [ ] 비활성 세션 409 SESSION_NOT_ACTIVE 반환 확인
- [ ] WS ping/pong 동작 확인

---

### Dev C — AI 파이프라인

| 파일 | 내용 |
|------|------|
| `app/workers/ai_batch.py` | 배치 큐 (3개 or 3초) (FEAT-023) |
| `app/services/ai/filter_service.py` | Claude 필터 호출 (FEAT-020) |
| `app/services/ai/cluster_service.py` | 클러스터 배정 + 순위 (FEAT-022) |
| `app/services/ai/explanation_service.py` | 재설명 초안 생성 (FEAT-031) |
| `app/services/confusion_score.py` | confusionScore 산식 (POL-001) |
| `app/api/v1/clusters/routes.py` | GET top, GET detail (FEAT-025,026) |
| `app/api/v1/jobs/routes.py` | POST explanation, GET job (FEAT-031) |
| `tests/test_ai/` | AI 서비스 테스트 |

**완료 기준**
- [ ] 질문 3개 도달 시 배치 처리 트리거 확인
- [ ] 3초 타임아웃 배치 처리 트리거 확인
- [ ] 필터 차단 시 `question.blocked` WS 발행, 상태 HIDDEN 확인
- [ ] 클러스터 배정 후 `cluster.updated` + Top 3 갱신 확인
- [ ] AI 3회 실패 시 `ai_status: FAILED` 확인
- [ ] 재설명 초안 `job.completed` WS 발행 확인

---

## 공유 경계

- `app/core/deps.py` — 공통 인증 의존성 (셋 다 사용)
- `app/core/responses.py` — 공통 응답 헬퍼
- `app/ws/event_bus.py` — Dev B 소유, Dev A/C가 `publish()` 호출

---

## 2차 (추가 기능)

기능 설명은 `README.md`의 "기능 현황 > 추가 예정", DB 변경은 `docs/DB_STRUCTURE.md`의 "2차 추가" 항목을 참고합니다.

### Dev A — 회차 조회 · 단원/개념 · 대시보드 · 리포트

| 기능 | 파일 | 내용 |
|------|------|------|
| F-01 | `app/api/v1/sessions/routes.py` | `GET /sessions` (내 회차 목록), `GET /sessions/{id}` (상세) |
| F-01 | `app/api/v1/sessions/routes.py` | start/end 시 `sessions.started_at`, `ended_at` 기록 |
| F-04 | `app/api/v1/units/` (신규) | `POST/GET /units`, `POST/GET /units/{id}/concepts` |
| F-07 | `app/api/v1/dashboard/` (신규) | `GET /sessions/{id}/dashboard`: 숫자 카드, 묶음별 점수·reach, AI 처리 상태 집계 (타임라인은 Dev B 함수 호출) |
| F-08 | `app/services/report_service.py` (신규) | 수업 종료 시 `reports/{session_id}` 생성, `GET /sessions/{id}/report` |
| F-11 | `app/api/v1/sessions/routes.py` | `GET /sessions/{id}/recommendations`: 지난 회차 부족 개념 (F-06 결과 조회) |

**완료 기준**
- [ ] 다른 교수의 회차·단원은 목록에 나오지 않음 (403/필터 테스트)
- [ ] 종료된 회차 대시보드는 `reports` 캐시에서 응답
- [ ] `started_at`이 없는 기존 회차도 대시보드 오류 없이 응답

### Dev B — 답변 · 타임라인 · 보충자료 배포

| 기능 | 파일 | 내용 |
|------|------|------|
| F-02 | `app/api/v1/questions/routes.py` | `POST /sessions/{id}/questions/{qid}/answer`: `answer`, `answered_at` 저장, 상태 ANSWERED, 점수 재계산 |
| F-02 | `app/ws/` | `question.answered` 이벤트 (전체 발송) |
| F-07 | `app/api/v1/questions/routes.py` | 공감 시 `upvotes.session_id`, `created_at` 저장 |
| F-07 | `app/services/timeline_service.py` (신규) | 분 단위 질문·공감 집계 함수 + `GET /sessions/{id}/timeline` |
| F-10 | `app/api/v1/supplements/` (신규) | `PATCH /supplements/{id}/publish` (교수), `GET /sessions/{id}/supplements` (학생) |
| F-10 | `app/ws/` | `supplement.published` 이벤트 (학생 발송) |

**완료 기준**
- [ ] 답변 작성 후 `question.answered` 수신, 해당 묶음 점수 하락 확인
- [ ] 질문 목록 응답에 `anon_id` 등 내부 필드가 나가지 않음
- [ ] 공개되지 않은(DRAFT) 보충자료는 학생에게 보이지 않음

### Dev C — AI 세분화 · 개념 매핑 · 이해도 · 보충자료 생성

| 기능 | 파일 | 내용 |
|------|------|------|
| F-03 | `app/services/ai/cluster_service.py` | 복합 질문을 하위 질문으로 분리, `parent_question_id` 저장 |
| F-05 | `app/services/ai/cluster_service.py` | 프롬프트에 회차 단원의 개념 목록 포함, 묶음에 `concept_id` 배정 |
| F-06 | `app/services/concept_score.py` (신규) | `concept_stats/{concept_id}_{session_id}` 계산·갱신 |
| F-09 | `app/services/ai/supplement_service.py` (신규) | `POST /concepts/{id}/supplement` → job `SUPPLEMENT_DRAFT`, 완료 시 `supplements` 문서 생성 (DRAFT) |

**완료 기준**
- [ ] 개념 목록이 없는 회차에서도 기존 묶기가 그대로 동작 (`concept_id: null`)
- [ ] 시연용 질문 20~30개로 세분화·개념 배정 결과 수동 검수
- [ ] AI 실패 시 기존과 같이 3회 재시도 후 FAILED

### 2차 진행 순서와 의존

| 단계 | A | B | C |
|------|---|---|---|
| 1 | F-01, F-04 | F-02, upvotes 필드 | F-03 |
| 2 | F-07, F-08 | F-07 타임라인 | F-05 (F-04 필요) |
| 3 | F-11 (F-06 필요) | F-10 (F-09 필요) | F-06, F-09 |

**파일 겹침 주의**
- `sessions/routes.py`: Dev A만 수정
- `questions/routes.py`: Dev B만 수정
- `cluster_service.py`, `confusion_score.py`: Dev C만 수정 (F-02 점수 재계산은 기존 `recalculate()` 호출만)
