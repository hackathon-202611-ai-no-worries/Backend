# 무엇이든 물어보시오 — Backend

> 수업 중 학생이 익명으로 남긴 질문을 AI가 실시간으로 묶고, 교수에게 **"지금 가장 많은 학생이 헷갈려하는 개념"** 을 순위로 보여 주는 서비스의 백엔드입니다.

질문 수가 많은 대형 강의에서는 교수가 질문을 하나하나 읽기 어렵고, 학생은 손을 들기 부담스럽습니다.
무엇이든 물어보시오는 다음 흐름으로 이 문제를 풉니다.

1. 교수가 수업 회차를 열면 **QR 코드 / 6자리 입장 코드**가 생깁니다.
2. 학생은 로그인 없이 **익명으로 입장**해 질문하고, 다른 학생의 질문에 **공감**합니다.
3. AI(Claude)가 질문을 몇 초 단위로 모아 **부적절한 질문을 거르고, 복합 질문을 나누고, 같은 개념끼리 묶습니다.**
4. 묶음마다 **헷갈림 점수**를 계산해 교수 화면에 **Top 3**를 실시간(WebSocket)으로 띄웁니다.
5. 교수는 묶음 하나를 골라 **AI 재설명 초안**을 받고, 단원별 **보충자료**를 만들어 학생에게 배포합니다.
6. 수업이 끝나면 **회차 리포트**와 **개념별 이해도**가 쌓여, 다음 수업에서 지난 시간의 취약 개념을 다시 보여 줍니다.

---

## 프로젝트 정보

| 항목 | 내용 |
|---|---|
| 대회 | 구름 해커톤 |
| 기간 | 2026.11.28 ~ 11.29 |
| 팀 | AI No Worries |

### 팀원

| 역할 | 이름 |
|---|---|
| 백엔드 | 윤준수, 이규빈, 한유수 |
| 프론트엔드 | 정성용, 이우솔 |

---

## 목차

- [프로젝트 정보](#프로젝트-정보)
- [기술 스택](#기술-스택)
- [빠른 시작](#빠른-시작)
- [환경변수](#환경변수)
- [프로젝트 구조](#프로젝트-구조)
- [핵심 동작](#핵심-동작)
- [API 요약](#api-요약)
- [WebSocket 이벤트](#websocket-이벤트)
- [데이터 저장소 (Firestore)](#데이터-저장소-firestore)
- [테스트](#테스트)
- [배포 (Railway)](#배포-railway)
- [개발 규칙](#개발-규칙)
- [관련 문서](#관련-문서)

---

## 기술 스택

| 영역 | 사용 기술 |
|---|---|
| 언어 / 웹 프레임워크 | Python 3.12+, FastAPI 0.115, Uvicorn |
| 데이터베이스 | Firebase Firestore (`firebase-admin` 비동기 클라이언트) |
| 인증 | JWT (`python-jose`), bcrypt (`passlib`) |
| AI | Anthropic Claude (`anthropic` SDK, LiteLLM 등 프록시 주소 지원) |
| 실시간 | FastAPI WebSocket + 메모리 기반 이벤트 버스 |
| 파일 생성 | QR 코드 (`qrcode`), PDF (`fpdf2` + 나눔고딕 폰트) |
| 설정 | `pydantic-settings` (`.env`) |
| 테스트 | pytest, pytest-asyncio, httpx `AsyncClient` |
| 배포 | Railway (Nixpacks) |

---

## 빠른 시작

### 1. 설치

```bash
git clone https://github.com/hackathon-202611-ai-no-worries/Backend.git
cd Backend

python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. 환경 설정

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

`.env`에서 최소한 아래 값을 채웁니다.

- `FIREBASE_PROJECT_ID`
- `JWT_SECRET_KEY`
- `ANTHROPIC_API_KEY`

Firebase 서비스 계정 키는 프로젝트 루트에 `firebase-credentials.json`으로 두거나, `FIREBASE_CREDENTIALS_JSON`에 JSON 전체를 한 줄로 넣습니다. 키 파일은 `.gitignore`에 포함되어 있으니 절대 커밋하지 마세요.

### 3. 데모 데이터 넣기 (선택)

```bash
python -m scripts.seed_mock           # 목데이터 생성 (여러 번 실행해도 결과 동일)
python -m scripts.seed_mock --clear   # 목데이터만 삭제
```

| 항목 | 값 |
|---|---|
| 데모 교수 계정 | `demo@heotgallim.dev` / `demo1234` |
| 학생 입장 코드 (진행 중 회차) | `DEMO01` |
| 학생 입장 코드 (대기 중 회차) | `DEMO02` |

목데이터는 모두 `mock-` 접두어 ID와 `is_mock: true` 필드를 가지므로 실데이터와 섞이지 않습니다.

### 4. 서버 실행

```bash
uvicorn app.main:app --reload --port 8000
```

| 주소 | 내용 |
|---|---|
| http://localhost:8000/docs | Swagger UI (응답 예시 포함, Authorize 버튼에 토큰만 입력) |
| http://localhost:8000/redoc | ReDoc |
| http://localhost:8000/health | 헬스 체크 |

---

## 환경변수

| 키 | 필수 | 기본값 | 설명 |
|---|:---:|---|---|
| `FIREBASE_PROJECT_ID` | O | | Firebase 프로젝트 ID |
| `FIREBASE_CREDENTIALS_PATH` | | `./firebase-credentials.json` | 서비스 계정 키 파일 경로 |
| `FIREBASE_CREDENTIALS_JSON` | | | 서비스 계정 키 JSON 문자열. 설정하면 PATH보다 우선 (배포용) |
| `JWT_SECRET_KEY` | O | | JWT 서명 키 |
| `JWT_ALGORITHM` | | `HS256` | JWT 알고리즘 |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | | `60` | 교수 토큰 만료 시간(분). 학생 토큰은 24시간 고정 |
| `ANTHROPIC_API_KEY` | O | | Claude API 키. `CLAUDE_API_KEY`로도 인식 |
| `ANTHROPIC_MODEL` | | `claude-sonnet-4-6` | 사용할 모델. `CLAUDE_MODEL`로도 인식 |
| `ANTHROPIC_BASE_URL` | | | 프록시(LiteLLM 등) 주소. 비우면 공식 API. `CLAUDE_BASE_URL`로도 인식 |
| `APP_ENV` | | `development` | 실행 환경 |
| `BASE_URL` | | `http://localhost:8000` | 백엔드 공개 주소 (PDF 링크 등) |
| `FRONTEND_URL` | | `http://localhost:3000` | 프론트 주소. QR에 담기는 입장 URL을 만드는 데 사용 |
| `CORS_ORIGINS` | | `["http://localhost:3000"]` | 허용할 Origin 목록 (JSON 배열) |
| `AI_BATCH_SIZE` | | `3` | 이 개수만큼 질문이 쌓이면 바로 AI 분석 |
| `AI_BATCH_TIMEOUT_SEC` | | `3.0` | 질문이 덜 쌓여도 이 시간이 지나면 AI 분석 |
| `AI_MAX_RETRIES` | | `3` | AI 호출 재시도 횟수 |

`.env`에 쓰지 않는 키나 같은 설정을 두 이름으로 넣어도 서버는 정상 기동합니다 (`extra = "ignore"`).

---

## 프로젝트 구조

```
app/
├── main.py                    # FastAPI 앱, 라우터 등록, 공통 에러 핸들러, /health
├── core/
│   ├── config.py              # 환경변수 (pydantic-settings)
│   ├── firebase.py            # Firestore 비동기 클라이언트
│   ├── security.py            # JWT 발급·검증, bcrypt, 학생 익명 토큰
│   ├── deps.py                # 교수/학생 인증 의존성
│   ├── responses.py           # {success, data} / {success, error} 응답 헬퍼
│   ├── casing.py              # snake_case → camelCase 응답 변환
│   └── openapi_docs.py        # Swagger 설명·응답 예시
├── api/v1/
│   ├── auth/                  # 교수 로그인
│   ├── sessions/              # 회차 CRUD, 시작·종료, QR, 학생 입장, 통계·타임라인·리포트
│   ├── questions/             # 질문 작성·조회, 공감, 답변, 상태 변경
│   ├── clusters/              # 헷갈림 Top N, 클러스터 상세
│   ├── jobs/                  # 재설명 초안 생성, 작업 조회, PDF
│   ├── units/                 # 단원 관리, 보충자료 AI 생성 요청
│   ├── supplements/           # 보충자료 조회·학생 배포
│   └── professors/            # 교수별 개념 이해도
├── models/                    # 상태값 Enum과 요청·응답 Pydantic 모델
├── services/
│   ├── ai/
│   │   ├── _common.py         # Claude 클라이언트 생성, JSON 추출, 재시도
│   │   ├── cluster_service.py # 필터 + 질문 분해 + 클러스터 배정 (AI 1회 호출)
│   │   ├── explanation_service.py  # 재설명 초안
│   │   └── supplement_service.py   # 단원 보충자료
│   ├── profanity_filter.py    # 욕설·도배 키워드 사전 필터 (AI 호출 전 즉시 차단)
│   ├── confusion_score.py     # 헷갈림 점수 계산
│   ├── concept_score_service.py    # 회차 종료 시 단원별 이해도 누적
│   ├── report_service.py      # 회차 종료 리포트
│   ├── pdf_service.py         # 재설명 초안·리포트 PDF
│   └── qr_service.py          # 입장 QR PNG
├── workers/
│   └── ai_batch.py            # 세션별 질문 배치 큐 (N개 또는 N초)
└── ws/
    ├── handler.py             # WebSocket 엔드포인트, 토큰·권한 검증, ping/pong
    └── event_bus.py           # 세션별 연결 관리, 이벤트 발행

docs/        # API 명세, Firestore 구조, 역할 분담
fonts/       # PDF용 나눔고딕 (한글 출력)
scripts/     # seed_mock.py — 데모 데이터
tests/       # 도메인별 테스트
```

---

## 핵심 동작

### 1. 회차와 익명 입장

```
교수: POST /sessions        → READY  (6자리 입장 코드 + 입장 URL 생성)
교수: PATCH /sessions/{id}/start → ACTIVE (질문 받기 시작)
학생: POST /sessions/join   → 익명 토큰(anon_token, 24시간) 발급, 참여 인원 +1
교수: PATCH /sessions/{id}/end   → ENDED  (리포트·이해도 집계)
```

- 학생은 이름·학번·IP를 저장하지 않고, 내부 식별용 `anon_id`만 가집니다.
- `anon_id`는 **어떤 API 응답이나 WebSocket 이벤트에도 포함되지 않습니다.**
- 학생 토큰은 입장한 회차에서만 쓸 수 있고(질문·공감·목록·Top N·WebSocket), 교수는 본인 회차만 조회·관리할 수 있습니다.

### 2. 질문 처리 파이프라인

```
학생 질문 작성
   │
   ├─ 레이트 리밋 (학생당 1분 5개) ── 초과 시 429
   │
   ├─ 키워드 사전 필터 (욕설·자모 난타·도배)
   │     └─ 걸리면 즉시 HIDDEN + 작성자에게만 question.blocked
   │
   ├─ 저장 (aiStatus = PENDING) → question.created 발행
   │
   └─ AI 배치 큐 (세션별)
         │  질문 3개가 쌓이거나 3초가 지나면 처리
         │  같은 세션의 배치는 한 번에 하나만 (asyncio.Lock)
         ▼
      Claude 1회 호출로 동시에 처리
         ├─ blocked : 부적절한 질문 판정 → HIDDEN
         ├─ parts   : 복합 질문을 하위 질문으로 분해 → question.decomposed
         └─ cluster : 기존 클러스터 배정 또는 새 클러스터 생성, 단원 매핑
         ▼
      회차 전체 클러스터 점수 재계산 → cluster.updated / cluster.top_changed
```

- 처음에는 필터 → 분해 → 배정을 따로 호출했지만, 배치당 10초 넘게 걸려 **AI 호출 1번으로 합쳤습니다.**
- 재시도는 AI 호출에만 하고 DB 반영은 성공한 결과로 1번만 해서, 재시도 때문에 클러스터가 중복 생성되지 않습니다.
- 인증 오류·잘못된 요청처럼 재시도해도 소용없는 오류는 즉시 중단하고, 최종 실패한 질문은 `aiStatus = FAILED`로 표시합니다.
- 로그에는 질문 본문을 남기지 않습니다.

### 3. 헷갈림 점수

```
confusionScore = 100 × (0.5 × reach + 0.3 × volume + 0.2 × unresolved)
```

| 항목 | 의미 | 계산 |
|---|---|---|
| reach | 얼마나 많은 학생이 헷갈리는가 | (질문 작성자 + 공감자) 고유 인원 ÷ 회차 참여 인원 |
| volume | 질문이 얼마나 몰렸는가 | 이 클러스터 질문 수 ÷ 회차 내 최대 클러스터 질문 수 |
| unresolved | 아직 해결되지 않았는가 | 1 − (답변 완료 수 ÷ 숨김 제외 질문 수) |

- 점수는 0~100이며, 높을수록 지금 다시 설명할 필요가 큽니다.
- 새 질문이 배정되면 회차의 **모든 클러스터를 같은 기준으로 한 번에** 다시 계산합니다. 공감·답변·질문 상태 변경처럼 질문 수가 바뀌지 않는 이벤트는 해당 클러스터만 바로 다시 계산합니다.
- 계산식은 `app/services/confusion_score.py`의 `compute_score()` 순수 함수로 분리되어 있습니다.

### 4. 재설명 초안과 보충자료

| 기능 | 방식 | 결과 |
|---|---|---|
| 재설명 초안 | 클러스터의 질문들을 보고 **동기 생성** (3~8초) | `headline`, `explanation`, `example`, `checkQuestion` + PDF 다운로드 |
| 보충자료 | 단원 기준으로 **비동기 생성** (`202` + `jobId`, 폴링) | 보충 설명, 예시, 확인 문제 |
| 보충자료 배포 | 교수가 검토 후 배포 | 학생에게 `supplement.distributed` 이벤트 |

### 5. 수업 종료 후

- **회차 리포트**: 참여 인원, 질문 수, AI 처리 실패 수, 헷갈림 Top 3 클러스터를 저장하고 PDF로도 내려받습니다.
- **개념(단원) 이해도**: 단원별 질문 수·영향 학생 수·미답변 비율을 교수 단위로 누적합니다. (`score = 100 × (1 − 미답변 비율)`)
- **이전 회차 취약 개념**: 새 회차에서 지난 회차의 취약 개념 Top 3를 보여 줍니다.
- 리포트·이해도 집계가 실패해도 회차 종료 자체는 성공으로 처리합니다.

---

## API 요약

모든 경로는 `/api/v1` 아래에 있습니다. 자세한 요청·응답은 `/docs`(Swagger) 또는 `docs/API_SPEC.md`를 보세요.

### 인증

| 역할 | 발급 | 헤더 |
|---|---|---|
| 교수 | `POST /auth/login` → `access_token` | `Authorization: Bearer {token}` |
| 학생 | `POST /sessions/join` → `anon_token` | `Authorization: Bearer {token}` |

### 응답 형식

```json
// 성공
{ "success": true, "data": { } }

// 실패
{ "success": false, "error": { "code": "NOT_FOUND", "message": "세션을 찾을 수 없습니다." } }
```

| 상태 | 코드 | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 없음·만료·위조 |
| 403 | `FORBIDDEN` | 역할 불일치, 다른 교수의 리소스 |
| 404 | `NOT_FOUND` | 리소스 없음 |
| 409 | `CONFLICT`, `SESSION_NOT_ACTIVE` | 현재 상태에서 불가능한 요청, 중복 공감 |
| 422 | `VALIDATION_ERROR` | 요청 값 검증 실패 (문제 필드 포함) |
| 429 | `RATE_LIMITED` | 질문 1분 5개 초과 |

응답 필드는 **camelCase**입니다. 요청은 snake_case도 받습니다.

### 엔드포인트

| 메서드 | 경로 | 권한 | 설명 |
|---|---|---|---|
| POST | `/auth/login` | - | 교수 로그인 |
| GET | `/sessions` | 교수 | 내 회차 목록 |
| POST | `/sessions` | 교수 | 회차 생성 |
| GET | `/sessions/{id}` | 교수 | 회차 상세 |
| PATCH | `/sessions/{id}/start` | 교수 | 회차 시작 (READY → ACTIVE) |
| PATCH | `/sessions/{id}/end` | 교수 | 회차 종료 (ACTIVE → ENDED), 리포트·이해도 집계 |
| GET | `/sessions/{id}/qr` | 교수 | 입장 QR PNG |
| POST | `/sessions/join` | - | 입장 코드로 학생 익명 입장 |
| GET | `/sessions/{id}/stats` | 교수 | 참여 인원, 질문·답변·공감 수, 답변 비율, 클러스터 수, AI 처리 상태 |
| GET | `/sessions/{id}/timeline` | 교수 | 분 단위 질문 수 |
| GET | `/sessions/{id}/report` | 교수 | 회차 리포트 |
| GET | `/sessions/{id}/report/pdf` | 교수 | 회차 리포트 PDF |
| GET | `/sessions/{id}/prior-concepts` | 교수 | 이전 회차 취약 개념 Top 3 |
| POST | `/sessions/{id}/questions` | 학생 | 질문 작성 |
| GET | `/sessions/{id}/questions` | 교수·학생 | 질문 목록 |
| POST | `/sessions/{id}/questions/{qid}/upvote` | 학생 | 공감 |
| DELETE | `/sessions/{id}/questions/{qid}/upvote` | 학생 | 공감 취소 |
| PATCH | `/sessions/{id}/questions/{qid}/answer` | 교수 | 답변 작성 (ANSWERED) |
| PATCH | `/sessions/{id}/questions/{qid}/status` | 교수 | 질문 상태 변경 (OPEN·ANSWERED·HIDDEN) |
| GET | `/sessions/{id}/clusters/top` | 교수·학생 | 헷갈림 Top N 클러스터 (`limit` 기본 3, 최대 10) |
| GET | `/sessions/{id}/clusters/{cid}` | 교수 | 클러스터 상세 (소속 질문 포함) |
| POST | `/clusters/{cid}/explanation` | 교수 | AI 재설명 초안 생성 |
| GET | `/jobs/{jobId}` | 교수 | 작업 결과 조회 (보충자료 생성은 이걸로 폴링) |
| GET | `/jobs/{jobId}/pdf` | 교수 | 재설명 초안 PDF |
| POST | `/units` | 교수 | 단원 생성 |
| GET | `/units` | 교수 | 내 단원 목록 |
| GET | `/units/{uid}` | 교수 | 단원 상세 |
| DELETE | `/units/{uid}` | 교수 | 단원 삭제 |
| POST | `/units/{uid}/supplement` | 교수 | 보충자료 AI 생성 요청 (202) |
| GET | `/sessions/{id}/supplements/{sid}` | 교수 | 보충자료 조회 |
| POST | `/sessions/{id}/supplements/{sid}/distribute` | 교수 | 보충자료 학생 배포 |
| GET | `/professors/me/concept-scores` | 교수 | 단원별 이해도 점수 |
| GET | `/health` | - | 헬스 체크 (`/api/v1` 없음) |

> 구 질문 경로 `/api/v1/questions/sessions/...`도 호환용으로 동작하지만 문서에서는 숨겨져 있으며, 프론트 전환 후 제거할 예정입니다.

---

## WebSocket 이벤트

```
ws(s)://{host}/ws/sessions/{session_id}?token={JWT}
```

- 교수 토큰(본인 회차)과 학생 토큰(입장한 회차) 모두 연결할 수 있습니다.
- 연결 거부: `4001` 토큰 오류, `4003` 해당 회차 권한 없음
- `{"event": "ping"}`을 보내면 `{"event": "pong"}`을 받습니다. 35초 동안 메시지가 없으면 서버가 먼저 pong을 보냅니다.
- 서버 메시지 형식: `{"event": "...", "data": { ... }, "ts": "ISO 8601"}`

| 이벤트 | 받는 사람 | data |
|---|---|---|
| `question.created` | 전체 | `questionId, content, aiStatus, upvoteCount, createdAt` |
| `question.upvoted` | 전체 | `questionId, upvoteCount` |
| `question.answered` | 전체 | `questionId, answerContent` |
| `question.blocked` | 작성자만 | `questionId, reason` |
| `question.decomposed` | 전체 | `parentQuestionId, questions[]` (원 질문을 숨기고 하위 질문으로 대체) |
| `cluster.updated` | 전체 | `clusterId, rank` |
| `cluster.top_changed` | 전체 | `sessionId` (받으면 `clusters/top` 재조회) |
| `session.ended` | 전체 | `sessionId` |
| `supplement.distributed` | 전체 | `supplementId, unitId, explanation, examples, checkQuestion` |

> 이벤트 버스는 서버 메모리에 연결을 보관하므로, 현재 구조는 **서버 인스턴스 1대** 기준입니다.

---

## 데이터 저장소 (Firestore)

| 컬렉션 | 문서 ID | 내용 |
|---|---|---|
| `professors` | 이메일 | 교수 계정 (bcrypt 비밀번호 해시) |
| `sessions` | UUID | 회차 정보, 상태, 입장 코드, 참여 인원, 단원 목록 |
| `sessions/{id}/participants` | anon_id | 익명 참여자 (닉네임, 입장 시각) |
| `questions` | UUID | 질문 본문, 상태, AI 처리 상태, 클러스터, 답변, 원 질문 ID |
| `upvotes` | `{question_id}_{anon_id}` | 공감 (중복 방지) |
| `clusters` | UUID | 제목, 요약, 헷갈림 점수, 질문 수, 영향 학생 수, 단원 |
| `jobs` | UUID | 재설명 초안·보충자료 작업과 결과 |
| `units` | UUID | 교수가 등록한 단원 |
| `supplements` | jobId와 동일 | 보충자료, 배포 여부 |
| `reports` | session_id | 회차 종료 리포트 |
| `concept_scores` | `{professor_id}_{unit_id}` | 단원별 누적 이해도 |

Firestore는 스키마가 없으므로, 나중에 추가된 필드는 읽을 때 `.get("필드", 기본값)`으로 읽습니다. 필드 단위 정의는 `docs/DB_STRUCTURE.md`에 있습니다.

| 상태값 | 가능한 값 |
|---|---|
| 회차 `status` | `READY` → `ACTIVE` → `ENDED` |
| 질문 `status` | `OPEN`, `ANSWERED`, `HIDDEN` |
| 질문 `ai_status` | `PENDING`, `DONE`, `FAILED` |

---

## 테스트

```bash
pytest           # 전체
pytest -q tests/test_ai          # 도메인별
```

- Firestore와 Claude는 모두 Mock으로 대체되므로 **실제 키나 네트워크 없이** 돌아갑니다 (`tests/conftest.py`).
- AI 재시도 대기 시간은 테스트에서 0으로 바뀝니다.
- 현재 215개 테스트가 통과합니다.

| 폴더 | 대상 |
|---|---|
| `test_auth` | 로그인 |
| `test_sessions` | 회차 생성·상태 전환, 통계, 타임라인, 리포트, 이전 취약 개념 |
| `test_questions` | 질문 작성·목록, 공감, 상태 변경, 답변 |
| `test_ai` | 배치 큐, 클러스터 배정, 질문 분해, 단원 매핑, 점수 계산, 재설명 |
| `test_units` / `test_supplements` | 단원, 보충자료 생성·배포 |
| `test_concept_scores` | 개념 이해도 누적 |
| `test_ws` | WebSocket 핸들러, 이벤트 버스 |
| `test_pdf` | PDF 생성 |
| `test_core` | API 명세와 실제 응답 형식 일치 여부 |

---

## 배포 (Railway)

`railway.json` 설정으로 Nixpacks 빌드 후 아래 명령으로 실행합니다.

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

배포 환경에서는 키 파일 대신 `FIREBASE_CREDENTIALS_JSON`에 서비스 계정 JSON을 넣고, `FRONTEND_URL`·`CORS_ORIGINS`·`BASE_URL`을 실제 주소로 바꿉니다.

---

## 개발 규칙

- **API 계약의 기준은 `docs/API_SPEC.md`** 입니다. 응답 필드를 추가하거나 바꿀 때는 명세를 먼저 고칩니다.
- **익명성**: `anon_id`, 이메일, IP는 응답·이벤트·로그·AI 입력 어디에도 넣지 않습니다. 로그에는 질문 본문 대신 ID만 남깁니다.
- **AI 호출**은 `app/services/ai/_common.py`의 `make_client()`로 만든 클라이언트만 사용하고, 응답은 JSON으로 받아 `extract_json()`으로 파싱합니다.
- **이벤트**는 DB 저장 후에 `event_bus.publish()`로 발행합니다.
- `.env`, `firebase-credentials.json`, API 키, 실제 학생 질문 데이터는 커밋하지 않습니다.
- 브랜치: `main`(배포) ← `develop`(통합) ← `feature/*`, `fix/*`
- 커밋: `feat(questions): ...`, `fix(ai): ...`, `perf(...)`, `refactor(...)`, `docs(...)`, `chore(...)`

---

## 관련 문서

| 문서 | 내용 |
|---|---|
| [`docs/API_SPEC.md`](docs/API_SPEC.md) | API 명세 (요청·응답·에러 코드·이벤트) |
| [`docs/DB_STRUCTURE.md`](docs/DB_STRUCTURE.md) | Firestore 컬렉션·필드 구조 |
| [`docs/DIVISION.md`](docs/DIVISION.md) | 백엔드 3인 역할 분담 |
