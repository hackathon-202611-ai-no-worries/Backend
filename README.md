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

## 기능 현황

### 구현 완료 (1차)

| 기능 | 근거 |
|------|------|
| QR 입장, 익명 질문, 공감 | FEAT-009~017 |
| AI 중복 질문 묶기 | FEAT-022, `services/ai/cluster_service.py` (Claude API) |
| 부적절 질문 AI 필터 | FEAT-020 |
| 헷갈리는 주제 Top 3 | FEAT-025 |
| AI 재설명 초안 (교수 참고용) | FEAT-031 |
| 실시간 이벤트 (WebSocket) | FEAT-049 |

### 추가 예정 (2차)

수업 중 질의응답에서 끝나지 않고, 질문 데이터를 개념 단위로 다시 가공해 교수가 부족한 개념을 보고 보충 수업까지 이어 가는 것이 목표입니다.

| ID | 기능 | 설명 | 담당 |
|----|------|------|------|
| F-01 | 교수 회차 목록·상세 조회 | `GET /sessions`, `GET /sessions/{id}`. 유저플로우의 회차 목록 화면에 필요하지만 현재 API가 없음 | A |
| F-02 | 교수 답변 달기 | 질문에 답변 내용을 작성하고 ANSWERED로 변경. 현재는 상태값만 있고 답변 내용을 쓰는 기능이 없음 | B |
| F-03 | AI 질문 세분화 | 복합 질문을 하위 질문으로 나눔. `parent_question_id`는 명세에만 있고 코드에는 없음 | C |
| F-04 | 단원·개념 등록 | 단원·개념 데이터 추가. 현재 `unit_ids`는 저장만 되고 어디서도 쓰지 않음 | A |
| F-05 | 질문-개념 매핑 | AI 묶기 단계에서 묶음마다 개념을 배정 | C |
| F-06 | 개념별 이해도 | 개념별 질문 수·영향 인원·미답변 비율로 이해도 점수를 계산하고 회차를 넘어 누적 | C |
| F-07 | 회차별 대시보드 | 숫자 카드(참여·질문·공감·답변 비율), 묶음별 점수·reach, 분 단위 타임라인, AI 처리 상태 시각화 | A (집계), B (타임라인) |
| F-08 | 회차 종료 리포트 | 수업 종료 시 리포트를 만들어 저장. 수업 후에도 교수에게 남는 자료 | A |
| F-09 | AI 보충자료 생성 | 이해도가 낮은 개념의 보충 설명·예시·확인 문제를 AI로 생성 | C |
| F-10 | 보충자료 배포 | 교수가 검토한 보충자료를 학생에게 배포. 현재 재설명 초안은 교수만 볼 수 있음 | B |
| F-11 | 다음 시간 보충 추천 | 다음 회차를 열 때 지난 회차의 부족 개념을 보여 줌 | A |

**진행 순서**

1. F-01, F-02, F-04 + DB 필드 추가 (서로 독립, 병렬 가능)
2. F-03, F-05, F-07, F-08 (1단계 이후)
3. F-06, F-09, F-10, F-11 (F-05 이후)

**시작 전에 팀이 정해야 할 것**

- 세분화한 하위 질문을 묶음 질문 수와 헷갈림 점수에 어떻게 셀지
- 개념별 이해도 점수 산식
- 보충자료를 학생에게 공개하는 기준 (교수 승인 필수 여부)

DB 변경 사항: `docs/DB_STRUCTURE.md`의 "2차 추가" 표시 항목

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
