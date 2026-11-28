# Firestore DB 구조

## 컬렉션 개요

```
professors/{email}
sessions/{session_id}
  └── participants/{anon_id}
questions/{question_id}
upvotes/{question_id}_{anon_id}
clusters/{cluster_id}
jobs/{job_id}
```

---

## professors/{email}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 교수 식별자 |
| email | string | 로그인 이메일 |
| password_hash | string | bcrypt 해시 |
| name | string | 이름 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |

> 시연용 계정은 사전 수동 등록. `password_hash`는 bcrypt.

---

## sessions/{session_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 회차 식별자 |
| professor_id | string | 소유 교수 id |
| title | string | 회차 제목 |
| unit_ids | array\<string\> | 대상 단원 ID 목록 |
| scheduled_at | string (ISO 8601 UTC) | 예정 시각 |
| status | string | READY \| ACTIVE \| ENDED |
| join_code | string | 6자리 입장 코드 (예: K7Q2MX) |
| join_url | string | 입장 URL |
| participant_count | number | 참여 인원 수 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |

### sessions/{session_id}/participants/{anon_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| anon_id | string (UUID) | 익명 식별자 (내부용) |
| nickname | string | 화면 표시용 닉네임 |
| joined_at | string (ISO 8601 UTC) | 입장 시각 |

> **절대 저장 안 함**: 이름, 학번, IP

---

## questions/{question_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 질문 식별자 |
| session_id | string | 소속 회차 id |
| anon_id | string | 작성자 (내부용, API 응답 제외) |
| content | string | 질문 내용 |
| cluster_id | string \| null | 배정된 클러스터 id |
| status | string | OPEN \| ANSWERED \| HIDDEN |
| ai_status | string | PENDING \| DONE \| FAILED |
| upvote_count | number | 공감 수 |
| answer_content | string \| null | 교수 답변 내용 (없으면 null) |
| created_at | string (ISO 8601 UTC) | 작성 시각 |

---

## upvotes/{question_id}_{anon_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| question_id | string | 공감된 질문 id |
| anon_id | string | 공감한 익명 사용자 (내부용) |

> 문서 ID = `{question_id}_{anon_id}` → 중복 공감 방지

---

## clusters/{cluster_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 클러스터 식별자 |
| session_id | string | 소속 회차 id |
| title | string | AI 생성 주제 제목 |
| summary | string | AI 생성 요약 |
| question_count | number | 소속 질문 수 |
| unique_student_count | number | 질문자 + 공감자 고유 인원 |
| confusion_score | number | 0~100 헷갈림 점수 (POL-001) |
| rank | number | 현재 순위 |
| status | string | ACTIVE |
| updated_at | string (ISO 8601 UTC) | 마지막 갱신 시각 |

### confusionScore 산식 (POL-001)
```
reach     = (질문자 + 공감자 고유 인원) / 세션 참여 인원
volume    = 클러스터 질문 수 / 세션 내 최대 클러스터 질문 수
unresolved = 미답변 질문 수 / 클러스터 질문 수
score = 100 × (0.5·reach + 0.3·volume + 0.2·unresolved)
```

---

## jobs/{job_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 작업 식별자 |
| type | string | EXPLANATION_DRAFT |
| cluster_id | string | 대상 클러스터 id |
| session_id | string | 대상 세션 id |
| professor_id | string | 요청 교수 id |
| status | string | PENDING \| PROCESSING \| COMPLETED \| FAILED |
| result | object \| null | 완료 시 초안 내용 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |

### result 구조 (COMPLETED 시)
```json
{
  "headline": "한 줄 핵심 요약",
  "explanation": "재설명 본문",
  "example": "구체적 예시",
  "check_question": "이해 확인 질문"
}
```

---

## Firestore 색인 필요 항목

| 컬렉션 | 필드 조합 |
|--------|----------|
| sessions | join_code (단일) |
| questions | session_id + status |
| questions | cluster_id |
| clusters | session_id + confusion_score (내림차순) |
| upvotes | question_id |
