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
units/{unit_id}                          # 2차 추가
concepts/{concept_id}                    # 2차 추가
concept_stats/{concept_id}_{session_id}  # 2차 추가
reports/{session_id}                     # 2차 추가
supplements/{supplement_id}              # 2차 추가
```

> **2차 추가**로 표시한 필드·컬렉션은 아직 코드에 없습니다. 기능 ID(F-xx)는 `README.md`의 "추가 예정" 표를 따릅니다.
> Firestore는 스키마가 없어 마이그레이션은 필요 없지만, 기존 문서에는 새 필드가 없으므로 읽을 때 `.get("필드", 기본값)`으로 읽어야 합니다.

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
| started_at | string \| null | **2차 추가** (F-01) 질문 받기 시작 시각. 타임라인 기준점 |
| ended_at | string \| null | **2차 추가** (F-01) 수업 종료 시각 |

> `unit_ids`는 2차부터 `units/{unit_id}`를 가리킵니다.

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
| created_at | string (ISO 8601 UTC) | 작성 시각 |
| answer | string \| null | **2차 추가** (F-02) 교수 답변 내용 |
| answered_at | string \| null | **2차 추가** (F-02) 답변 시각 |
| parent_question_id | string \| null | **2차 추가** (F-03) 세분화된 하위 질문이면 원 질문 id |

> 질문 목록 API는 `anon_id`만 빼고 문서를 그대로 응답합니다. 내부용 필드를 추가하면 응답에서도 함께 제외해야 합니다.

---

## upvotes/{question_id}_{anon_id}

| 필드 | 타입 | 설명 |
|------|------|------|
| question_id | string | 공감된 질문 id |
| anon_id | string | 공감한 익명 사용자 (내부용) |
| session_id | string | **2차 추가** (F-07) 소속 회차 id. 타임라인 집계용 |
| created_at | string (ISO 8601 UTC) | **2차 추가** (F-07) 공감 시각 |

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
| concept_id | string \| null | **2차 추가** (F-05) AI가 배정한 개념 id. 개념 목록이 없으면 null |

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
| type | string | EXPLANATION_DRAFT \| SUPPLEMENT_DRAFT (**2차 추가**, F-09) |
| cluster_id | string \| null | 대상 클러스터 id (SUPPLEMENT_DRAFT는 null) |
| concept_id | string \| null | **2차 추가** (F-09) 보충자료 대상 개념 id |
| session_id | string | 대상 세션 id |
| professor_id | string | 요청 교수 id |
| status | string | PENDING \| PROCESSING \| COMPLETED \| FAILED |
| result | object \| null | 완료 시 초안 내용 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |
| completed_at | string \| null | **2차 추가** 완료 시각. 재설명 전후 비교 기준 |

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

## units/{unit_id} — 2차 추가 (F-04)

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 단원 식별자 |
| professor_id | string | 소유 교수 id |
| title | string | 단원명 (예: 3장 재귀) |
| order | number | 강의 내 순서 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |

---

## concepts/{concept_id} — 2차 추가 (F-04)

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 개념 식별자 |
| unit_id | string | 소속 단원 id |
| professor_id | string | 소유 교수 id |
| name | string | 개념명 (예: 기저 조건) |
| description | string | 개념 설명. AI 매핑 프롬프트에 사용 |
| created_at | string (ISO 8601 UTC) | 생성 시각 |

---

## concept_stats/{concept_id}_{session_id} — 2차 추가 (F-06)

회차별 개념 이해도. 문서 ID 조합으로 회차당 개념 하나만 존재.

| 필드 | 타입 | 설명 |
|------|------|------|
| concept_id | string | 개념 id |
| session_id | string | 회차 id |
| unit_id | string | 단원 id |
| question_count | number | 해당 개념 질문 수 |
| unique_student_count | number | 질문자 + 공감자 고유 인원 |
| unresolved_count | number | 미답변 질문 수 |
| understanding_score | number | 0~100 이해도 (낮을수록 보충 필요). 산식은 팀 결정 필요 |
| updated_at | string (ISO 8601 UTC) | 마지막 갱신 시각 |

---

## reports/{session_id} — 2차 추가 (F-08)

수업 종료 시 생성하는 회차 리포트. 종료된 회차 대시보드의 캐시로도 사용.

| 필드 | 타입 | 설명 |
|------|------|------|
| session_id | string | 회차 id |
| participant_count | number | 참여 인원 |
| question_count | number | 공개 질문 수 |
| upvote_count | number | 공감 수 |
| answered_ratio | number | 답변 비율 (0~1) |
| top_clusters | array\<object\> | 상위 묶음 `{cluster_id, title, confusion_score, reach, question_count}` |
| weak_concepts | array\<object\> | 이해도 낮은 개념 `{concept_id, name, understanding_score}` |
| timeline | array\<object\> | 분 단위 `{minute, questions, upvotes}` |
| ai_status | object | `{done, failed, blocked}` 개수 |
| generated_at | string (ISO 8601 UTC) | 생성 시각 |

---

## supplements/{supplement_id} — 2차 추가 (F-09, F-10)

| 필드 | 타입 | 설명 |
|------|------|------|
| id | string (UUID) | 보충자료 식별자 |
| concept_id | string | 대상 개념 id |
| source_session_id | string | 부족 개념이 발견된 회차 id |
| professor_id | string | 소유 교수 id |
| job_id | string | 생성한 job id |
| content | object | `{title, explanation, examples, check_questions}` |
| status | string | DRAFT \| PUBLISHED |
| published_session_id | string \| null | 배포한 회차 id (다음 시간 보충 등) |
| created_at | string (ISO 8601 UTC) | 생성 시각 |
| published_at | string \| null | 배포 시각 |

> 학생 API는 `status == PUBLISHED`만 응답합니다.

---

## Firestore 색인 필요 항목

| 컬렉션 | 필드 조합 |
|--------|----------|
| sessions | join_code (단일) |
| questions | session_id + status |
| questions | cluster_id |
| clusters | session_id + confusion_score (내림차순) |
| upvotes | question_id |
| sessions | professor_id + created_at (내림차순) — **2차 추가** (F-01) |
| questions | session_id + created_at — **2차 추가** (F-07) |
| upvotes | session_id + created_at — **2차 추가** (F-07) |
| concepts | unit_id — **2차 추가** (F-04) |
| concept_stats | concept_id + session_id — **2차 추가** (F-06) |
| supplements | published_session_id + status — **2차 추가** (F-10) |
