# 헷갈림 지도 — Backend

Python + FastAPI + Firebase Firestore + Anthropic Claude

## 명세서

### PRD
![PRD](docs/images/prd.png)

### 기능명세서
![기능명세서](docs/images/feature_spec.png)

### 유저플로우
![유저플로우](docs/images/user_flow.png)

---

## 빠른 시작

```bash
cd D:\nono\Back
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# .env 설정
copy .env.example .env
# .env 편집: FIREBASE_PROJECT_ID, JWT_SECRET_KEY, ANTHROPIC_API_KEY

# Firebase 서비스 계정 키 파일 위치
# firebase-credentials.json 를 Back\ 루트에 배치

uvicorn app.main:app --reload --port 8000
```

## 구조

```
app/
├── main.py               # FastAPI 앱 진입점
├── core/
│   ├── config.py         # 환경변수
│   ├── firebase.py       # Firestore 클라이언트
│   ├── security.py       # JWT + bcrypt
│   ├── deps.py           # 인증 의존성
│   └── responses.py      # 공통 응답 헬퍼
├── api/v1/
│   ├── auth/             # Dev A: 로그인
│   ├── sessions/         # Dev A: 세션 + 익명 입장
│   ├── questions/        # Dev B: 질문 + 공감
│   ├── clusters/         # Dev C: Top3 + 상세
│   └── jobs/             # Dev C: 재설명 초안
├── ws/
│   ├── handler.py        # Dev B: WebSocket 엔드포인트
│   └── event_bus.py      # Dev B: 메모리 pub/sub
├── services/
│   ├── qr_service.py     # QR PNG 생성
│   ├── confusion_score.py # POL-001 산식
│   └── ai/
│       ├── filter_service.py      # 부적절 필터
│       ├── cluster_service.py     # 클러스터 배정
│       └── explanation_service.py # 재설명 초안
└── workers/
    └── ai_batch.py       # Dev C: 배치 큐 (3개 or 3초)

docs/
├── API_SPEC.md           # API 명세서
├── DB_STRUCTURE.md       # Firestore 구조
└── DIVISION.md           # 3인 분담표
```

## 분담

| Dev | 담당 | 주요 파일 |
|-----|------|----------|
| A | 인증 + 세션 | auth/, sessions/, core/security.py |
| B | 질문 + WS | questions/, ws/ |
| C | AI 파이프라인 | workers/, services/ai/, clusters/, jobs/ |

자세한 분담: `docs/DIVISION.md`

## 이슈 처리 순서

GitHub 이슈 번호 기준 권장 처리 순서입니다.

### 1단계 — 환경 세팅 (병렬 가능)

| 이슈 | 담당 | 내용 |
|------|------|------|
| [#1](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/1) | Dev A | 환경 세팅 및 Firebase 초기화 |

### 2단계 — 인증 + 익명 입장 (Dev A 선행 필요)

| 이슈 | 담당 | 내용 | 의존 |
|------|------|------|------|
| [#2](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/2) | Dev A | 교수 로그인 | #1 |
| [#4](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/4) | Dev A | 학생 익명 입장 | #1 |

### 3단계 — 세션 + WebSocket 기반 (2단계 완료 후)

| 이슈 | 담당 | 내용 | 의존 |
|------|------|------|------|
| [#3](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/3) | Dev A | 회차 생성·시작·종료·QR | #2 |
| [#7](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/7) | Dev B | WebSocket 실시간 이벤트 | #1 |

### 4단계 — 질문·공감 (3단계 완료 후, Dev B)

| 이슈 | 담당 | 내용 | 의존 |
|------|------|------|------|
| [#5](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/5) | Dev B | 익명 질문 작성 및 목록 조회 | #3, #4, #7 |
| [#6](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/6) | Dev B | 공감 및 질문 상태 변경 | #5 |

### 5단계 — AI 파이프라인 (4단계 완료 후, Dev C)

| 이슈 | 담당 | 내용 | 의존 |
|------|------|------|------|
| [#8](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/8) | Dev C | AI 배치 처리 및 필터 | #5 |
| [#9](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/9) | Dev C | 클러스터링 및 Top 3 조회 | #8 |
| [#10](https://github.com/hackathon-202611-ai-no-worries/Backend/issues/10) | Dev C | 재설명 초안 생성 | #9 |

> Dev B의 #7은 Dev A의 #1 완료 직후 병렬로 시작 가능.  
> Dev C의 #8~#10은 #5 완료 후 순차 진행.

## 환경변수 (.env)

| 키 | 설명 |
|----|------|
| FIREBASE_PROJECT_ID | Firebase 프로젝트 ID |
| FIREBASE_CREDENTIALS_PATH | 서비스 계정 키 경로 |
| JWT_SECRET_KEY | JWT 서명 키 |
| ANTHROPIC_API_KEY | Anthropic API 키 (`sk-ant-...`) |
| ANTHROPIC_MODEL | 기본 `claude-sonnet-4-6` |
| CORS_ORIGINS | 프론트 URL (JSON 배열 형식) |
