"""Firestore 목데이터 시드 스크립트.

사용법 (프로젝트 루트에서, .env 필요):
    python -m scripts.seed_mock           # 목데이터 넣기 (여러 번 실행해도 같은 결과)
    python -m scripts.seed_mock --clear   # 목데이터만 삭제

- 모든 문서 id는 `mock-` 접두어로 고정 → 재실행해도 중복 없음
- 모든 문서에 `is_mock: true` → 실데이터와 구분
- 데모 교수 계정: demo@heotgallim.dev / demo1234
- 학생 입장 코드: DEMO01 (ACTIVE 회차), DEMO02 (READY 회차)
"""
import asyncio
import sys
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.core.firebase import get_db
from app.core.security import hash_password

PROF_EMAIL = "demo@heotgallim.dev"
PROF_PASSWORD = "demo1234"
PROF_ID = "mock-prof-1"

NOW = datetime.now(timezone.utc).replace(microsecond=0)
MOCK = {"is_mock": True}


def iso(dt: datetime) -> str:
    return dt.isoformat()


def join_url(code: str) -> str:
    base = settings.CORS_ORIGINS[0] if settings.CORS_ORIGINS else "http://localhost:3000"
    return f"{base}/j/{code}"


# ── 단원 / 개념 ─────────────────────────────────────────────────────────────
UNITS = [
    ("mock-unit-stack", "스택과 큐", "LIFO/FIFO 자료구조, push/pop, enqueue/dequeue"),
    ("mock-unit-recursion", "재귀", "재귀 함수, 기저 조건, 호출 스택"),
    ("mock-unit-tree", "트리", "이진 트리, 순회(전위/중위/후위), BST"),
]

CONCEPTS = [
    ("mock-concept-lifo", "mock-unit-stack", "LIFO 동작", "마지막에 넣은 원소가 먼저 나오는 스택의 성질"),
    ("mock-concept-queue-bfs", "mock-unit-stack", "큐와 BFS", "BFS에서 큐로 방문 순서를 관리하는 이유"),
    ("mock-concept-base-case", "mock-unit-recursion", "기저 조건", "재귀를 멈추는 조건"),
    ("mock-concept-call-stack", "mock-unit-recursion", "호출 스택", "재귀 호출이 쌓이고 반환되는 순서"),
]

# ── 회차 ────────────────────────────────────────────────────────────────────
# (id, title, status, join_code, unit_ids, participant_count, start offset)
SESSIONS = [
    ("mock-session-ended", "자료구조 4주차 - 스택과 큐", "ENDED", "DEMO00",
     ["mock-unit-stack"], 12, timedelta(days=-7)),
    ("mock-session-active", "자료구조 5주차 - 재귀", "ACTIVE", "DEMO01",
     ["mock-unit-recursion", "mock-unit-stack"], 8, timedelta(minutes=-25)),
    ("mock-session-ready", "자료구조 6주차 - 트리", "READY", "DEMO02",
     ["mock-unit-tree"], 0, timedelta(days=7)),
]

# ── 클러스터와 질문 ─────────────────────────────────────────────────────────
# cluster: (id, session, title, summary, unit_id, concept_id)
CLUSTERS = [
    ("mock-cl-e1", "mock-session-ended", "스택의 LIFO 순서", "push/pop 시 어떤 원소가 먼저 나오는지 혼동",
     "mock-unit-stack", "mock-concept-lifo"),
    ("mock-cl-e2", "mock-session-ended", "스택과 큐의 차이", "두 자료구조의 꺼내는 순서와 용도 구분이 어려움",
     "mock-unit-stack", "mock-concept-lifo"),
    ("mock-cl-e3", "mock-session-ended", "BFS에서 큐를 쓰는 이유", "탐색 순서와 큐의 관계 이해 부족",
     "mock-unit-stack", "mock-concept-queue-bfs"),
    ("mock-cl-a1", "mock-session-active", "기저 조건이 없을 때", "재귀가 언제 멈추는지, 없으면 어떻게 되는지 혼동",
     "mock-unit-recursion", "mock-concept-base-case"),
    ("mock-cl-a2", "mock-session-active", "재귀 호출의 반환 순서", "호출이 끝나고 돌아오는 순서가 헷갈림",
     "mock-unit-recursion", "mock-concept-call-stack"),
    ("mock-cl-a3", "mock-session-active", "재귀와 스택의 관계", "호출 스택이 스택 자료구조와 어떻게 연결되는지",
     "mock-unit-stack", "mock-concept-lifo"),
]

# question: (cluster_id | None, session, student idx, content, status, answer, minutes after start, upvoter idxs)
QUESTIONS = [
    # 종료된 회차
    ("mock-cl-e1", "mock-session-ended", 1, "스택은 왜 마지막에 넣은 게 먼저 나와요?", "ANSWERED",
     "접시를 쌓는 것과 같아요. 맨 위(마지막)에 올린 접시를 먼저 꺼내죠.", 3, [2, 3, 4]),
    ("mock-cl-e1", "mock-session-ended", 2, "pop 하면 어느 쪽 데이터가 빠지는 거예요?", "OPEN", None, 5, [5]),
    ("mock-cl-e1", "mock-session-ended", 6, "push 3번 하고 pop 하면 첫 번째 값이 나오나요?", "OPEN", None, 9, [1, 7]),
    ("mock-cl-e1", "mock-session-ended", 8, "top이 가리키는 게 정확히 뭔가요?", "OPEN", None, 14, []),
    ("mock-cl-e2", "mock-session-ended", 3, "큐랑 스택 차이를 잘 모르겠어요", "ANSWERED",
     "스택은 LIFO(나중에 들어온 게 먼저), 큐는 FIFO(먼저 들어온 게 먼저)입니다.", 6, [9]),
    ("mock-cl-e2", "mock-session-ended", 4, "언제 스택 대신 큐를 써야 하나요?", "OPEN", None, 11, [10]),
    ("mock-cl-e2", "mock-session-ended", 9, "큐도 배열로 구현할 수 있나요?", "OPEN", None, 18, []),
    ("mock-cl-e3", "mock-session-ended", 5, "BFS에서 큐를 쓰는 이유가 뭔가요?", "OPEN", None, 21, [6, 11]),
    ("mock-cl-e3", "mock-session-ended", 7, "DFS는 스택, BFS는 큐인 이유가 궁금해요", "OPEN", None, 23, []),
    (None, "mock-session-ended", 10, "과제 마감이 언제예요?", "HIDDEN", None, 25, []),
    # 진행 중 회차
    ("mock-cl-a1", "mock-session-active", 1, "재귀 함수에서 기저 조건이 없으면 어떻게 되나요?", "OPEN", None, 2, [2, 3, 5]),
    ("mock-cl-a1", "mock-session-active", 2, "팩토리얼을 재귀로 짤 때 언제 멈추는지 모르겠어요", "OPEN", None, 6, [4]),
    ("mock-cl-a1", "mock-session-active", 6, "기저 조건을 여러 개 둬도 되나요?", "ANSWERED",
     "네, 피보나치처럼 n==0, n==1 두 개를 두는 경우도 많아요.", 9, []),
    ("mock-cl-a1", "mock-session-active", 7, "StackOverflowError가 왜 나는 거예요?", "OPEN", None, 15, [1, 8]),
    ("mock-cl-a2", "mock-session-active", 3, "재귀 호출이 끝나고 돌아오는 순서가 헷갈려요", "OPEN", None, 5, [6, 7]),
    ("mock-cl-a2", "mock-session-active", 4, "return 값이 어떻게 위로 전달되는지 모르겠어요", "OPEN", None, 12, []),
    ("mock-cl-a2", "mock-session-active", 8, "hanoi(3) 출력 순서를 손으로 따라가기 어려워요", "OPEN", None, 18, [3]),
    ("mock-cl-a3", "mock-session-active", 5, "호출 스택이 지난주에 배운 스택이랑 같은 건가요?", "OPEN", None, 10, [2]),
    ("mock-cl-a3", "mock-session-active", 2, "재귀를 반복문+스택으로 바꿀 수 있나요?", "OPEN", None, 20, []),
    (None, "mock-session-active", 6, "방금 슬라이드 다시 보여주실 수 있나요?", "OPEN", None, 23, []),
]


def anon(session_id: str, idx: int) -> str:
    return f"mock-anon-{session_id.split('-')[-1]}-{idx}"


def build_docs() -> dict[str, dict[str, dict]]:
    """{collection: {doc_id: data}} — participants는 'sessions/{id}/participants' 키 사용."""
    docs: dict[str, dict[str, dict]] = {}

    def put(col: str, doc_id: str, data: dict):
        docs.setdefault(col, {})[doc_id] = {**data, **MOCK}

    put("professors", PROF_EMAIL, {
        "id": PROF_ID, "email": PROF_EMAIL, "password_hash": hash_password(PROF_PASSWORD),
        "name": "데모 교수", "created_at": iso(NOW - timedelta(days=30)),
    })

    for uid, title, desc in UNITS:
        put("units", uid, {"id": uid, "professor_id": PROF_ID, "title": title,
                           "description": desc, "created_at": iso(NOW - timedelta(days=30))})
    for cid, uid, name, desc in CONCEPTS:
        put("concepts", cid, {"id": cid, "unit_id": uid, "professor_id": PROF_ID, "name": name,
                              "description": desc, "created_at": iso(NOW - timedelta(days=30))})

    session_start: dict[str, datetime] = {}
    for sid, title, status, code, unit_ids, count, offset in SESSIONS:
        start = NOW + offset
        session_start[sid] = start
        put("sessions", sid, {
            "id": sid, "professor_id": PROF_ID, "title": title, "unit_ids": unit_ids,
            "scheduled_at": iso(start), "status": status, "join_code": code,
            "join_url": join_url(code), "participant_count": count,
            "created_at": iso(start - timedelta(days=1)),
            "started_at": iso(start) if status != "READY" else None,
            "ended_at": iso(start + timedelta(minutes=75)) if status == "ENDED" else None,
        })
        for i in range(1, count + 1):
            put(f"sessions/{sid}/participants", anon(sid, i), {
                "anon_id": anon(sid, i), "nickname": f"익명의 학생 {i}",
                "joined_at": iso(start + timedelta(minutes=i % 3)),
            })

    # 질문 + 공감
    for n, (cl, sid, who, content, status, answer, minute, upvoters) in enumerate(QUESTIONS, start=1):
        qid = f"mock-q-{n:02d}"
        created = session_start[sid] + timedelta(minutes=minute)
        put("questions", qid, {
            "id": qid, "session_id": sid, "anon_id": anon(sid, who), "content": content,
            "parent_question_id": None, "cluster_id": cl, "status": status,
            "ai_status": "DONE", "upvote_count": len(upvoters), "answer_content": answer,
            "created_at": iso(created),
            "answered_at": iso(created + timedelta(minutes=4)) if answer else None,
        })
        for u in upvoters:
            put("upvotes", f"{qid}_{anon(sid, u)}", {
                "question_id": qid, "anon_id": anon(sid, u), "session_id": sid,
                "created_at": iso(created + timedelta(minutes=1)),
            })

    # 클러스터: POL-001 산식으로 점수 계산 (app/services/confusion_score.py와 동일)
    participants = {s[0]: s[5] for s in SESSIONS}
    cluster_rows = []
    for cid, sid, title, summary, uid, concept in CLUSTERS:
        qs = [(i, q) for i, q in enumerate(QUESTIONS, start=1) if q[0] == cid]
        students = {q[2] for _, q in qs} | {u for _, q in qs for u in q[7]}
        answered = sum(1 for _, q in qs if q[4] == "ANSWERED")
        cluster_rows.append([cid, sid, title, summary, uid, concept, len(qs), len(students), answered])
    for sid in participants:
        rows = [r for r in cluster_rows if r[1] == sid]
        max_q = max((r[6] for r in rows), default=1)
        for r in rows:
            reach = r[7] / max(1, participants[sid])
            volume = r[6] / max(1, max_q)
            unresolved = 1 - r[8] / max(1, r[6])
            r.append(round(100 * (0.5 * reach + 0.3 * volume + 0.2 * unresolved), 2))
        rows.sort(key=lambda r: r[-1], reverse=True)
        for rank, r in enumerate(rows, start=1):
            cid, _, title, summary, uid, concept, qc, sc, _, score = r
            put("clusters", cid, {
                "id": cid, "session_id": sid, "title": title, "summary": summary,
                "question_count": qc, "unique_student_count": sc, "confusion_score": score,
                "rank": rank, "unit_id": uid, "concept_id": concept, "status": "ACTIVE",
                "updated_at": iso(NOW),
            })

    # 종료 회차 리포트
    ended = "mock-session-ended"
    ended_clusters = sorted((d for d in docs["clusters"].values() if d["session_id"] == ended),
                            key=lambda d: d["confusion_score"], reverse=True)
    put("reports", ended, {
        "session_id": ended, "title": SESSIONS[0][1],
        "ended_at": iso(session_start[ended] + timedelta(minutes=75)),
        "participant_count": participants[ended],
        "question_count": sum(1 for q in QUESTIONS if q[1] == ended),
        "ai_failed_count": 0,
        "top_clusters": [{"cluster_id": c["id"], "title": c["title"],
                          "confusion_score": c["confusion_score"],
                          "question_count": c["question_count"]} for c in ended_clusters[:3]],
        "created_at": iso(session_start[ended] + timedelta(minutes=76)),
    })

    # 개념(단원) 이해도 점수 — 낮을수록 취약
    for uid, score, qc, sc, ratio in [("mock-unit-stack", 42.5, 16, 14, 0.75),
                                      ("mock-unit-recursion", 55.0, 9, 8, 0.89),
                                      ("mock-unit-tree", 88.0, 0, 0, 0.0)]:
        put("concept_scores", f"{PROF_ID}_{uid}", {
            "professor_id": PROF_ID, "unit_id": uid, "question_count": qc,
            "unique_student_count": sc, "unresolved_ratio": ratio, "score": score,
            "updated_at": iso(NOW),
        })
    for cid, sid, uid, qc, sc, unresolved, score in [
        ("mock-concept-lifo", ended, "mock-unit-stack", 7, 10, 5, 38.0),
        ("mock-concept-queue-bfs", ended, "mock-unit-stack", 2, 4, 2, 61.0),
        ("mock-concept-base-case", "mock-session-active", "mock-unit-recursion", 4, 7, 3, 45.0),
        ("mock-concept-call-stack", "mock-session-active", "mock-unit-recursion", 3, 5, 3, 52.0),
    ]:
        put("concept_stats", f"{cid}_{sid}", {
            "concept_id": cid, "session_id": sid, "unit_id": uid, "question_count": qc,
            "unique_student_count": sc, "unresolved_count": unresolved,
            "understanding_score": score, "updated_at": iso(NOW),
        })

    # 재설명 초안 (완료된 작업)
    put("jobs", "mock-job-explain", {
        "id": "mock-job-explain", "type": "EXPLANATION_DRAFT", "cluster_id": "mock-cl-a1",
        "session_id": "mock-session-active", "professor_id": PROF_ID, "status": "COMPLETED",
        "concept_id": "mock-concept-base-case",
        "result": {
            "headline": "기저 조건은 재귀의 '멈춤 버튼'입니다",
            "explanation": "재귀 함수는 자기 자신을 다시 부르기 때문에, 언제 멈출지를 알려주는 조건이 반드시 필요합니다. "
                           "이 조건이 없으면 호출이 끝없이 쌓여 결국 StackOverflowError가 납니다.",
            "example": "factorial(n): n이 1이면 1을 반환(기저 조건), 아니면 n * factorial(n-1)",
            "check_question": "factorial(0)을 호출하면 위 코드는 어떻게 동작할까요?",
        },
        "created_at": iso(NOW - timedelta(minutes=5)),
        "completed_at": iso(NOW - timedelta(minutes=4)),
    })

    # 보충자료: 배포 완료 1개 + 미배포 1개 (supplement id == 생성 job id)
    for sup_id, uid, distributed, expl, examples, check in [
        ("mock-supp-stack", "mock-unit-stack", True,
         "스택은 한쪽 끝(top)에서만 넣고 빼는 구조라 마지막에 넣은 것이 먼저 나옵니다(LIFO). "
         "큐는 한쪽으로 넣고 반대쪽으로 빼서 먼저 넣은 것이 먼저 나옵니다(FIFO).",
         ["브라우저 뒤로가기는 스택", "프린터 대기열은 큐"],
         "push(1), push(2), pop(), push(3), pop() 후 스택에 남은 값은?"),
        ("mock-supp-recursion", "mock-unit-recursion", False,
         "재귀는 큰 문제를 같은 모양의 작은 문제로 나눠 푸는 방법입니다. 가장 작은 문제(기저 조건)에서 답을 바로 반환해야 합니다.",
         ["팩토리얼: n! = n × (n-1)!", "폴더 안의 모든 파일 세기"],
         "sum(n) = n + sum(n-1)의 기저 조건으로 알맞은 것은?"),
    ]:
        created = NOW - timedelta(days=6 if distributed else 0, minutes=10)
        put("supplements", sup_id, {
            "id": sup_id, "unit_id": uid, "professor_id": PROF_ID, "explanation": expl,
            "examples": examples, "check_question": check, "distributed": distributed,
            "distributed_at": iso(created + timedelta(minutes=30)) if distributed else None,
            "created_at": iso(created),
        })
        put("jobs", sup_id, {
            "id": sup_id, "type": "SUPPLEMENT", "unit_id": uid, "cluster_id": None,
            "session_id": None, "professor_id": PROF_ID, "status": "COMPLETED",
            "result": {"explanation": expl, "examples": examples, "check_question": check},
            "created_at": iso(created - timedelta(minutes=1)), "completed_at": iso(created),
        })

    return docs


async def seed():
    db = get_db()
    docs = build_docs()
    total = 0
    for col, items in docs.items():
        for doc_id, data in items.items():
            await db.collection(col).document(doc_id).set(data)
            total += 1
        print(f"  {col}: {len(items)}")
    print(f"완료: 문서 {total}개")
    print(f"\n교수 로그인: {PROF_EMAIL} / {PROF_PASSWORD}")
    print("학생 입장 코드: DEMO01 (진행 중), DEMO02 (시작 전)")


async def clear():
    """is_mock=true 문서만 삭제 (하위 participants 포함)."""
    db = get_db()
    total = 0
    cols = ["professors", "units", "concepts", "sessions", "questions", "upvotes", "clusters",
            "reports", "concept_scores", "concept_stats", "jobs", "supplements"]
    for col in cols:
        async for d in db.collection(col).where("is_mock", "==", True).stream():
            if col == "sessions":
                async for p in d.reference.collection("participants").stream():
                    await p.reference.delete()
                    total += 1
            await d.reference.delete()
            total += 1
    print(f"목데이터 삭제 완료: 문서 {total}개")


if __name__ == "__main__":
    asyncio.run(clear() if "--clear" in sys.argv else seed())
