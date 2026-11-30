# Firestore DB 구조

현재 코드가 실제로 읽고 쓰는 컬렉션과 필드만 정리합니다.
필드명은 Firestore에 저장되는 그대로 **snake_case**이며, API 응답에서는 camelCase로 바뀝니다.

## 컬렉션 개요

```
professors/{email}
sessions/{session_id}
  └── participants/{anon_id}
questions/{question_id}
upvotes/{question_id}_{anon_id}
clusters/{cluster_id}
jobs/{job_id}
units/{unit_id}
supplements/{job_id}
reports/{session_id}
concept_scores/{professor_id}_{unit_id}
```

공통 규칙

- 시각은 모두 ISO 8601 UTC 문자열입니다.
- Firestore는 스키마가 없으므로, 나중에 추가된 필드는 기존 문서에 없을 수 있습니다. 읽을 때 `.get("필드", 기본값)`으로 읽습니다.
- 학생 이름, 학번, IP는 **어디에도 저장하지 않습니다.** 학생은 `anon_id`로만 구분하며, 이 값은 API 응답·WebSocket 이벤트·로그·AI 입력에 포함하지 않습니다.
- `scripts/seed_mock.py`로 넣은 데모 문서는 ID가 `mock-`으로 시작하고 `is_mock: true` 필드를 가집니다.

---

## professors/{email}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string | 교수 식별자 (JWT `sub`) |
| email | string | 로그인 이메일 |
| password_hash | string | bcrypt 해시 |
| name | string | 이름 |
| created_at | string | 생성 시각 |

> 회원가입 API는 없습니다. 교수 계정은 직접 등록하거나 시드 스크립트로 만듭니다.

---

## sessions/{session_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 회차 식별자 |
| professor_id | string | 소유 교수 id |
| title | string | 회차 제목 |
| unit_ids | array\<string\> | 이 회차에서 다루는 단원 id 목록. AI가 클러스터를 단원에 매핑할 때 사용 |
| scheduled_at | string | 예정 시각 |
| status | string | `READY` → `ACTIVE` → `ENDED` |
| join_code | string | 6자리 입장 코드 (예: `K7Q2MX`) |
| join_url | string | 학생 입장 URL (`FRONTEND_URL` 기준). QR에 담기는 값 |
| participant_count | number | 입장한 학생 수 |
| created_at | string | 생성 시각 |
| started_at | string | 시작 시각 (`PATCH /start`) |
| ended_at | string | 종료 시각 (`PATCH /end`) |

### sessions/{session_id}/participants/{anon_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| anon_id | string (UUID) | 익명 식별자 (내부용) |
| nickname | string | 화면 표시용 닉네임 (예: 익명의 펭귄 42) |
| joined_at | string | 입장 시각 |

---

## questions/{question_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 질문 식별자 |
| session_id | string | 소속 회차 id |
| anon_id | string | 작성자 (내부용, 응답에서 제외) |
| content | string | 질문 내용 |
| cluster_id | string \| null | 배정된 클러스터 id |
| status | string | `OPEN` \| `ANSWERED` \| `HIDDEN` |
| ai_status | string | `PENDING` \| `DONE` \| `FAILED` |
| upvote_count | number | 공감 수 |
| answer_content | string \| null | 교수 답변 내용 |
| created_at | string | 작성 시각 |
| parent_question_id | string | 복합 질문을 나눈 하위 질문에만 있음. 원 질문 id |

상태 변화

- 키워드 사전 필터나 AI가 부적절하다고 판단하면 `status = HIDDEN`, `ai_status = DONE`
- AI가 복합 질문으로 판단하면 하위 질문을 새 문서로 만들고(`parent_question_id` 설정), 원 질문은 `HIDDEN`
- 교수가 답변하면 `answer_content` 저장 + `status = ANSWERED`
- AI 분석이 최종 실패하면 `ai_status = FAILED` (질문 자체는 보임)

---

## upvotes/{question_id}_{anon_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| question_id | string | 공감한 질문 id |
| anon_id | string | 공감한 학생 (내부용) |

> 문서 ID를 `{question_id}_{anon_id}`로 고정해 같은 학생의 중복 공감을 막습니다. 공감 수는 `questions.upvote_count`에 따로 누적합니다.

---

## clusters/{cluster_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 클러스터 식별자 |
| session_id | string | 소속 회차 id |
| title | string | AI가 붙인 개념 이름 (15자 이내) |
| summary | string | 학생들이 무엇을 헷갈려하는지 한 문장 |
| question_count | number | 소속 질문 수 |
| unique_student_count | number | 질문자 + 공감자 고유 인원 |
| confusion_score | number | 0~100 헷갈림 점수 |
| rank | number | 회차 내 순위 (1부터, 생성 직후 0) |
| unit_id | string \| null | AI가 매핑한 단원 id |
| status | string | `ACTIVE` |
| updated_at | string | 마지막 갱신 시각 |

### 헷갈림 점수 (confusion_score)

```
reach      = (질문자 + 공감자 고유 인원) / 회차 참여 인원      (최대 1)
volume     = 이 클러스터 질문 수 / 회차 내 최대 클러스터 질문 수
unresolved = 1 - (답변 완료 수 / 숨김 제외 질문 수)
score      = 100 × (0.5·reach + 0.3·volume + 0.2·unresolved)
```

구현: `app/services/confusion_score.py`의 `compute_score()`

---

## jobs/{job_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 작업 식별자 |
| type | string | `EXPLANATION_DRAFT` \| `SUPPLEMENT` |
| professor_id | string | 요청 교수 id |
| status | string | `PENDING` \| `PROCESSING` \| `COMPLETED` \| `FAILED` |
| result | object \| null | 완료 시 AI 생성 결과 |
| created_at | string | 생성 시각 |
| cluster_id | string | `EXPLANATION_DRAFT`만. 대상 클러스터 id |
| session_id | string | `EXPLANATION_DRAFT`만. 대상 회차 id |
| unit_id | string | `SUPPLEMENT`만. 대상 단원 id |

### 작업 종류별 흐름

| type | 생성 | result |
|------|------|------|
| `EXPLANATION_DRAFT` | `POST /clusters/{id}/explanation`에서 **동기**로 생성하고 바로 `COMPLETED`로 저장 | `headline`, `explanation`, `example`, `checkQuestion` |
| `SUPPLEMENT` | `POST /units/{id}/supplement`가 `PENDING`으로 저장 후 백그라운드에서 `PROCESSING` → `COMPLETED`/`FAILED` | `explanation`, `examples`, `check_question` |

---

## units/{unit_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 단원 식별자 |
| professor_id | string | 소유 교수 id |
| title | string | 단원 제목 |
| description | string \| null | 단원 설명 (보충자료 생성 프롬프트에 사용) |
| created_at | string | 생성 시각 |

---

## supplements/{job_id}

보충자료 문서 ID는 생성 작업의 `job_id`와 같습니다.

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string | 보충자료 식별자 (= job_id) |
| unit_id | string | 대상 단원 id |
| professor_id | string | 소유 교수 id |
| explanation | string | 보충 설명 |
| examples | array\<string\> | 예시 목록 |
| check_question | string | 확인 문제 |
| distributed | boolean | 학생 배포 여부 |
| distributed_at | string \| null | 배포 시각 |
| created_at | string | 생성 시각 |

> 배포는 Firestore 트랜잭션으로 처리해 같은 보충자료가 두 번 배포되지 않게 합니다.

---

## reports/{session_id}

회차 종료(`PATCH /sessions/{id}/end`) 시 생성됩니다.

| 필드 | 타입 | 설명 |
|------|------|------|
| session_id | string | 대상 회차 id |
| title | string | 회차 제목 |
| ended_at | string | 종료 시각 |
| participant_count | number | 최종 참여 인원 |
| question_count | number | 총 질문 수 |
| ai_failed_count | number | AI 처리 실패 질문 수 |
| top_clusters | array\<object\> | 종료 시점 Top 3 (`cluster_id`, `title`, `confusion_score`, `question_count`) |
| created_at | string | 생성 시각 |

---

## concept_scores/{professor_id}_{unit_id}

회차 종료 시 단원별로 누적됩니다. 단원이 매핑된 클러스터만 집계합니다.

| 필드 | 타입 | 설명 |
|------|------|------|
| professor_id | string | 교수 id |
| unit_id | string | 단원 id |
| question_count | number | 누적 질문 수 |
| unique_student_count | number | 누적 고유 학생 수 |
| unresolved_ratio | number | 가장 최근 회차의 미답변 비율 |
| score | number | 0~100 이해도 점수. `100 × (1 - unresolved_ratio)`, 낮을수록 보충 필요 |
| updated_at | string | 마지막 갱신 시각 |

구현: `app/services/concept_score_service.py`

---

## 쿼리와 색인

코드는 등호(`==`)와 `in` 조건만 사용하고, 정렬(`order_by`)은 복합 색인이 필요하지 않도록 메모리에서 합니다.

| 컬렉션 | 조건 |
|--------|------|
| sessions | `join_code ==`, `professor_id ==` |
| questions | `session_id ==` (+ `status in`), `cluster_id ==` (+ `status ==` / `status in`) |
| clusters | `session_id ==` |
| upvotes | `question_id in` (30개씩 나눠 조회) |
| units | `professor_id ==` |
| concept_scores | `professor_id ==` |

> 새 쿼리에 `order_by`나 범위 조건(`<`, `>`)을 추가하면 Firestore 복합 색인이 필요할 수 있습니다. 쿼리 실행 시 에러 메시지에 색인 생성 링크가 나옵니다.
