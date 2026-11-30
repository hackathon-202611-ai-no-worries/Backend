# 백엔드 역할 분담

백엔드 3명(윤준수, 이규빈, 한유수)이 영역을 나눠 개발했습니다. 아래는 **현재 코드 기준** 영역별 파일과 책임입니다.

## 영역별 담당

### Dev A — 인증 · 회차 · 리포트

| 파일 | 내용 |
|------|------|
| `app/api/v1/auth/routes.py` | 교수 로그인 |
| `app/api/v1/sessions/routes.py` | 회차 목록·상세·생성, 시작·종료, QR, 학생 익명 입장, 통계, 타임라인, 리포트(+PDF), 이전 회차 취약 개념 |
| `app/api/v1/units/routes.py` | 단원 생성·조회·삭제, 보충자료 생성 요청 |
| `app/api/v1/professors/routes.py` | 교수별 단원 이해도 조회 |
| `app/services/report_service.py` | 회차 종료 리포트 생성 |
| `app/services/concept_score_service.py` | 회차 종료 시 단원별 이해도 누적 |
| `app/services/qr_service.py` | 입장 QR PNG |
| `app/core/` | 설정, Firestore, JWT·bcrypt, 인증 의존성, 응답 헬퍼, camelCase 변환, Swagger 문서 |
| `scripts/seed_mock.py` | 데모 데이터 |

### Dev B — 질문 · 공감 · 실시간 · 보충자료 배포

| 파일 | 내용 |
|------|------|
| `app/api/v1/questions/routes.py` | 질문 작성·목록, 공감·취소, 답변, 상태 변경, 레이트 리밋 |
| `app/services/profanity_filter.py` | 욕설·도배 키워드 사전 필터 |
| `app/ws/handler.py` | WebSocket 엔드포인트, 토큰·회차 권한 검증, ping/pong |
| `app/ws/event_bus.py` | 회차별 연결 관리, 이벤트 발행 (전체 / 특정 학생 / 교수만) |
| `app/api/v1/supplements/routes.py` | 보충자료 조회, 학생 배포 (`supplement.distributed`) |

### Dev C — AI 파이프라인 · 점수 · 재설명

| 파일 | 내용 |
|------|------|
| `app/workers/ai_batch.py` | 회차별 질문 배치 큐 (3개 또는 3초), 회차당 동시 처리 1개 |
| `app/services/ai/_common.py` | Claude 클라이언트 생성, JSON 추출, 재시도 |
| `app/services/ai/cluster_service.py` | AI 1회 호출로 필터 + 복합 질문 분해 + 클러스터 배정 + 단원 매핑, 순위 갱신 |
| `app/services/ai/explanation_service.py` | 재설명 초안 생성 |
| `app/services/ai/supplement_service.py` | 단원 보충자료 생성 |
| `app/services/confusion_score.py` | 헷갈림 점수 계산·재계산 |
| `app/services/pdf_service.py` | 재설명 초안·리포트 PDF |
| `app/api/v1/clusters/routes.py` | 헷갈림 Top N, 클러스터 상세 |
| `app/api/v1/jobs/routes.py` | 재설명 초안 생성, 작업 조회, PDF 다운로드 |

---

## 공유 경계

| 모듈 | 규칙 |
|------|------|
| `app/core/deps.py` | 인증 의존성 `get_professor`, `get_student`, `get_any_user`. 모든 라우터가 사용 |
| `app/core/responses.py` | `ok`, `created`, `accepted`, `err`로 응답 형식 통일 |
| `app/ws/event_bus.py` | 다른 영역은 `publish()`만 호출하고 WebSocket 객체를 직접 다루지 않음 |
| `app/workers/ai_batch.py` | 질문 라우터는 `enqueue_question()`만 호출 |
| `app/services/confusion_score.py` | 점수 재계산은 이 모듈 함수로만 함 — 공감·답변·상태 변경은 `recalculate()`, AI 배치는 `recalculate_session()` |
| `docs/API_SPEC.md` | 응답 필드·이벤트를 바꿀 때 먼저 수정하고 팀에 공유 |

---

## 협업 방식

- 브랜치: `main`(배포, 보호됨 — PR + 리뷰 승인 필요) ← `develop`(통합) ← `feature/*`, `fix/*`
- 커밋 메시지: `feat(questions): ...`, `fix(ai): ...`, `perf(...)`, `refactor(...)`, `docs(...)`, `chore(...)`
- 테스트: `pytest` (Firestore·Claude는 Mock, 외부 연결 없이 실행)

## 개발 단계

| 단계 | 내용 | 상태 |
|------|------|------|
| 1차 | 로그인, 회차·QR·익명 입장, 질문·공감, WebSocket, AI 필터·클러스터링, Top 3, 재설명 초안 | 완료 |
| 2차 | 회차 목록·상세, 답변, 복합 질문 분해, 단원 등록·매핑, 단원별 이해도, 통계·타임라인, 종료 리포트, 보충자료 생성·배포, 이전 회차 취약 개념 | 완료 |
| 개선 | AI 호출 1회 통합, 키워드 사전 필터, 점수 일괄 재계산, LiteLLM 프록시 지원, PDF 다운로드, 재설명 동기화 | 완료 |

### 구현하지 않은 것

초기 계획에 있었지만 현재 코드에는 없습니다.

- 단원 하위의 **개념(concept)** 단위 관리와 회차별 개념 통계 — 현재는 단원(unit) 단위로 매핑·집계
- 별도 대시보드 API — 통계(`/stats`)와 타임라인(`/timeline`)으로 나눠 제공
- 서버 여러 대 간 이벤트 공유 (Redis 등) — 이벤트 버스가 메모리 기반이라 단일 인스턴스 기준
