"""Issue #5: 익명 질문 작성 및 목록 조회"""
import pytest
import json
from unittest.mock import AsyncMock, MagicMock, patch, call
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.security import create_access_token, create_anon_token
from app.api.v1.questions.routes import _rate_cache

SESSION_ID = "sess-q-001"
PROF_ID = "prof-001"
ANON_ID = "anon-student-001"

PROF_TOKEN = create_access_token({"sub": PROF_ID, "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_anon_token(session_id=SESSION_ID, anon_id=ANON_ID)
OTHER_SESSION_TOKEN = create_anon_token(session_id="other-sess", anon_id="anon-999")

ACTIVE_SESSION = {
    "id": SESSION_ID,
    "professor_id": PROF_ID,
    "title": "테스트 수업",
    "status": "ACTIVE",
    "participant_count": 10,
}
READY_SESSION = {**ACTIVE_SESSION, "status": "READY"}

QUESTION_DOC = {
    "id": "q-001",
    "session_id": SESSION_ID,
    "anon_id": ANON_ID,
    "content": "미분과 적분의 관계가 뭔가요?",
    "cluster_id": None,
    "status": "OPEN",
    "ai_status": "PENDING",
    "upvote_count": 0,
    "created_at": "2026-11-29T00:00:00+00:00",
}

ANSWERED_QUESTION_DOC = {
    **QUESTION_DOC,
    "id": "q-002",
    "status": "ANSWERED",
    "upvote_count": 3,
}

HIDDEN_QUESTION_DOC = {
    **QUESTION_DOC,
    "id": "q-003",
    "status": "HIDDEN",
    "anon_id": "other-anon",
}


@pytest.fixture(autouse=True)
def clear_rate_cache():
    _rate_cache.clear()
    yield
    _rate_cache.clear()


def _make_doc(exists=True, data=None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


async def _aiter(items):
    for item in items:
        d = MagicMock()
        d.to_dict.return_value = item
        yield d


# ─────────────────────────────────────────────────────────────
# POST /sessions/{session_id}/questions
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_question_success_201():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_ref = AsyncMock()
    q_ref.set = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "미분과 적분의 관계가 뭔가요?"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    assert resp.status_code == 201
    body = resp.json()
    assert body["success"] is True


@pytest.mark.asyncio
async def test_create_question_response_camelcase():
    """응답 필드가 camelCase인지 검증"""
    session_doc = _make_doc(True, ACTIVE_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    data = resp.json()["data"]
    # camelCase 필드 존재 확인
    assert "clusterId" in data
    assert "aiStatus" in data
    assert "upvoteCount" in data
    assert "createdAt" in data
    # snake_case 필드 없어야 함
    assert "cluster_id" not in data
    assert "ai_status" not in data
    assert "upvote_count" not in data
    assert "created_at" not in data
    # 익명 정보 미포함
    assert "anonId" not in data
    assert "anon_id" not in data


@pytest.mark.asyncio
async def test_create_question_initial_values():
    """초기값 검증: aiStatus=PENDING, upvoteCount=0, clusterId=null"""
    session_doc = _make_doc(True, ACTIVE_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    data = resp.json()["data"]
    assert data["aiStatus"] == "PENDING"
    assert data["upvoteCount"] == 0
    assert data["clusterId"] is None
    assert data["status"] == "OPEN"


@pytest.mark.asyncio
async def test_create_question_firestore_saved_snake_case():
    """Firestore 저장 시 snake_case 구조 검증"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    saved_data = {}

    async def capture_set(data):
        saved_data.update(data)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock(side_effect=capture_set)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    # Firestore에 snake_case로 저장됐는지
    assert "session_id" in saved_data
    assert "anon_id" in saved_data
    assert "cluster_id" in saved_data
    assert "ai_status" in saved_data
    assert "upvote_count" in saved_data
    assert "created_at" in saved_data
    assert saved_data["anon_id"] == ANON_ID


@pytest.mark.asyncio
async def test_create_question_ws_event_published():
    """question.created WS 이벤트 발행 검증 (camelCase, anonId 미포함)"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    published_payload = {}

    async def capture_publish(session_id, payload, **kwargs):
        published_payload.update(payload)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", side_effect=capture_publish), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    assert published_payload["event"] == "question.created"
    ws_data = published_payload["data"]
    assert "questionId" in ws_data
    assert "aiStatus" in ws_data
    assert "upvoteCount" in ws_data
    assert "createdAt" in ws_data
    # anonId 미포함
    assert "anonId" not in ws_data
    assert "anon_id" not in ws_data


@pytest.mark.asyncio
async def test_create_question_enqueue_called():
    """AI 배치 큐 enqueue_question 호출 검증"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    enqueue_mock = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", enqueue_mock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    enqueue_mock.assert_awaited_once()
    args = enqueue_mock.call_args[0]
    assert args[0] == SESSION_ID


# ── 에러 케이스 ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_question_session_not_active_409():
    session_doc = _make_doc(True, READY_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "SESSION_NOT_ACTIVE"


@pytest.mark.asyncio
async def test_create_question_rate_limit_429():
    """1분에 5개 초과 시 429"""
    session_doc = _make_doc(True, ACTIVE_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.api.v1.questions.routes.enqueue_question", new_callable=AsyncMock):

        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.document.return_value.set = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            headers = {"Authorization": f"Bearer {ANON_TOKEN}"}
            # 5개 성공
            for _ in range(5):
                r = await client.post(
                    f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                    json={"content": "테스트 질문"},
                    headers=headers,
                )
                assert r.status_code == 201
            # 6번째 429
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers=headers,
            )

    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "RATE_LIMITED"


@pytest.mark.asyncio
async def test_create_question_empty_content_422():
    """빈 질문 → 422 Validation Error"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/api/v1/questions/sessions/{SESSION_ID}/questions",
            json={"content": ""},
            headers={"Authorization": f"Bearer {ANON_TOKEN}"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_question_too_long_422():
    """500자 초과 → 422 Validation Error"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/api/v1/questions/sessions/{SESSION_ID}/questions",
            json={"content": "x" * 501},
            headers={"Authorization": f"Bearer {ANON_TOKEN}"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_question_whitespace_only_422():
    """공백만 있는 질문 → 422 Validation Error"""
    for content in [" ", "   ", "\t", "\n", "  \t  "]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": content},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )
        assert resp.status_code == 422, f"공백 질문 '{repr(content)}'이 422를 반환해야 합니다."


@pytest.mark.asyncio
async def test_create_question_no_token_401():
    """토큰 없음 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/api/v1/questions/sessions/{SESSION_ID}/questions",
            json={"content": "테스트 질문"},
        )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_create_question_professor_token_rejected():
    """교수 토큰으로 질문 작성 → 403 (get_student 가드)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/api/v1/questions/sessions/{SESSION_ID}/questions",
            json={"content": "테스트 질문"},
            headers={"Authorization": f"Bearer {PROF_TOKEN}"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_question_wrong_session_403():
    """다른 회차 JWT로 접근 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/api/v1/questions/sessions/{SESSION_ID}/questions",
            json={"content": "테스트 질문"},
            headers={"Authorization": f"Bearer {OTHER_SESSION_TOKEN}"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_question_session_not_found_404():
    no_doc = _make_doc(exists=False)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=no_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                json={"content": "테스트 질문"},
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    assert resp.status_code == 404


# ─────────────────────────────────────────────────────────────
# GET /sessions/{session_id}/questions
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_questions_student_sees_open_and_answered_only():
    """학생: OPEN, ANSWERED만 조회, HIDDEN 제외"""
    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value

        async def stream_questions():
            for q in [QUESTION_DOC, ANSWERED_QUESTION_DOC]:
                d = MagicMock()
                d.to_dict.return_value = q
                yield d

        db.collection.return_value.where.return_value.where.return_value.stream = stream_questions

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 2
    statuses = {q["status"] for q in items}
    assert statuses <= {"OPEN", "ANSWERED"}


@pytest.mark.asyncio
async def test_list_questions_student_response_camelcase():
    """학생 목록 응답 camelCase 검증"""
    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value

        async def stream_questions():
            d = MagicMock()
            d.to_dict.return_value = QUESTION_DOC
            yield d

        db.collection.return_value.where.return_value.where.return_value.stream = stream_questions

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {ANON_TOKEN}"},
            )

    item = resp.json()["data"][0]
    assert "clusterId" in item
    assert "aiStatus" in item
    assert "upvoteCount" in item
    assert "createdAt" in item
    assert "cluster_id" not in item
    assert "ai_status" not in item
    assert "anon_id" not in item
    assert "anonId" not in item


@pytest.mark.asyncio
async def test_list_questions_professor_sees_all_statuses():
    """교수: 소유 세션이면 HIDDEN 포함 전체 조회"""
    session_doc = _make_doc(True, ACTIVE_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async def stream_all():
            for q in [QUESTION_DOC, ANSWERED_QUESTION_DOC, HIDDEN_QUESTION_DOC]:
                d = MagicMock()
                d.to_dict.return_value = q
                yield d

        db.collection.return_value.where.return_value.stream = stream_all

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 3


@pytest.mark.asyncio
async def test_list_questions_professor_not_owner_403():
    """교수: 타 교수 소유 세션 → 403"""
    session_doc = _make_doc(True, {**ACTIVE_SESSION, "professor_id": "other-prof"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_list_questions_no_anon_id_exposed():
    """모든 역할에서 anon_id 미노출"""
    session_doc = _make_doc(True, ACTIVE_SESSION)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async def stream():
            d = MagicMock()
            d.to_dict.return_value = QUESTION_DOC
            yield d

        db.collection.return_value.where.return_value.stream = stream

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    for item in resp.json()["data"]:
        assert "anon_id" not in item
        assert "anonId" not in item


@pytest.mark.asyncio
async def test_list_questions_no_token_401():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/api/v1/questions/sessions/{SESSION_ID}/questions")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_list_questions_student_other_session_403():
    """학생: 다른 회차에 입장한 토큰으로 이 회차 질문 목록 조회 → 403"""
    with patch("app.api.v1.questions.routes.get_db"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {OTHER_SESSION_TOKEN}"},
            )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"
