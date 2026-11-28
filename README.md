# 헷갈림 지도 — Backend

Python + FastAPI + Firebase Firestore + OpenAI

## 빠른 시작

```bash
cd D:\nono\Back
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# .env 설정
copy .env.example .env
# .env 편집: FIREBASE_PROJECT_ID, JWT_SECRET_KEY, OPENAI_API_KEY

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

## 환경변수 (.env)

| 키 | 설명 |
|----|------|
| FIREBASE_PROJECT_ID | Firebase 프로젝트 ID |
| FIREBASE_CREDENTIALS_PATH | 서비스 계정 키 경로 |
| JWT_SECRET_KEY | JWT 서명 키 |
| OPENAI_API_KEY | OpenAI API 키 |
| OPENAI_MODEL | 기본 `gpt-4o-mini` |
| CORS_ORIGINS | 프론트 URL (JSON 배열 형식) |
