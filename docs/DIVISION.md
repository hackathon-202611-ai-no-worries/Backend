# 백엔드 3인 분담표

## Dev A — 인증 + 세션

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

## Dev B — 질문 + 공감 + WebSocket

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

## Dev C — AI 파이프라인

| 파일 | 내용 |
|------|------|
| `app/workers/ai_batch.py` | 배치 큐 (3개 or 3초) (FEAT-023) |
| `app/services/ai/filter_service.py` | OpenAI 필터 호출 (FEAT-020) |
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
