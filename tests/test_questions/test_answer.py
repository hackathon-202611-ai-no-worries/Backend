"""교수 답변 작성 API 테스트"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.security import create_access_token, create_anon_token

SESSION_ID = "sess-answer-001"
PROF_ID = "prof-answer-001"
QUESTION_ID = "q-answer-001"

PROF_TOKEN = create_access_token({"sub": PROF_ID, "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_anon_token(session_id=SESSION_ID, anon_id="anon-001")

ACTIVE_SESSION = {
    "id": SESSION_ID, "professor_id": PROF_ID,
    "title": "테스트 수업", "status": "ACTIVE", "participant_count": 10,
}
QUESTION_DOC = {
    "id": QUESTION_ID, "session_id": SESSION_ID, "anon_id": "anon-author",
    "content": "미분이란?", "cluster_id": None,
    "status": "OPEN", "ai_status": "DONE",
    "upvote_count": 2, "answer_content": None,
    "created_at": "2026-11-29T00:00:00+00:00",
}

ANSWER_URL = f"/api/v1/questions/sessions/{SESSION_ID}/questions/{QUESTION_ID}/answer"


def _make_doc(exists=True, data=None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


# ─────────────────────────────────────────────────────────────
# 성공 케이스
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_answer_success_200():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "미분은 순간 변화율입니다."},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    assert resp.json()["success"] is True


@pytest.mark.asyncio
async def test_answer_response_fields():
    """응답에 questionId, answerContent, status 포함"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "미분은 순간 변화율입니다."},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    data = resp.json()["data"]
    assert data["questionId"] == QUESTION_ID
    assert data["answerContent"] == "미분은 순간 변화율입니다."
    assert data["status"] == "ANSWERED"


@pytest.mark.asyncio
async def test_answer_saves_to_firestore():
    """answer_content와 status=ANSWERED를 원자적으로 저장"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)
    update_mock = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = update_mock

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.patch(
                ANSWER_URL,
                json={"answerContent": "답변 본문"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    update_mock.assert_awaited_once()
    call_kwargs = update_mock.await_args[0][0]
    assert call_kwargs["answer_content"] == "답변 본문"
    assert call_kwargs["status"] == "ANSWERED"


@pytest.mark.asyncio
async def test_answer_status_becomes_answered():
    """상태가 ANSWERED로 변경됨"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "답변"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.json()["data"]["status"] == "ANSWERED"


@pytest.mark.asyncio
async def test_answer_ws_event_published():
    """question.answered WS 이벤트 발행"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", side_effect=capture):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.patch(
                ANSWER_URL,
                json={"answerContent": "WS 테스트 답변"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert published["event"] == "question.answered"
    ws_data = published["data"]
    assert ws_data["questionId"] == QUESTION_ID
    assert ws_data["answerContent"] == "WS 테스트 답변"
    assert "ts" in published


@pytest.mark.asyncio
async def test_answer_ws_not_published_on_db_failure():
    """DB 저장 실패 시 WS 이벤트 미발행"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)
    ws_mock = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", ws_mock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock(
            side_effect=Exception("Firestore 오류")
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "DB 실패 테스트"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 500
    ws_mock.assert_not_awaited()


# ─────────────────────────────────────────────────────────────
# 권한 검증
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_answer_student_rejected_403():
    """학생 토큰으로 호출 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            ANSWER_URL,
            json={"answerContent": "학생이 답변 시도"},
            headers={"Authorization": f"Bearer {ANON_TOKEN}"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_answer_no_token_401():
    """토큰 없이 호출 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(ANSWER_URL, json={"answerContent": "답변"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_answer_not_owner_prof_403():
    """비소유 교수 → 403"""
    session_doc = _make_doc(True, {**ACTIVE_SESSION, "professor_id": "other-prof"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "답변"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────
# 입력값 검증
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_answer_empty_string_422():
    """빈 문자열 → 422"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            ANSWER_URL,
            json={"answerContent": ""},
            headers={"Authorization": f"Bearer {PROF_TOKEN}"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_answer_whitespace_only_422():
    """공백만으로 구성된 답변 → 422"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            ANSWER_URL,
            json={"answerContent": "   \t\n  "},
            headers={"Authorization": f"Bearer {PROF_TOKEN}"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_answer_missing_field_422():
    """answerContent 필드 누락 → 422"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            ANSWER_URL,
            json={},
            headers={"Authorization": f"Bearer {PROF_TOKEN}"},
        )
    assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────
# 질문 존재 여부 검증
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_answer_question_not_found_404():
    """존재하지 않는 질문 → 404"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    no_q = _make_doc(exists=False)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, no_q]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "답변"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_answer_question_wrong_session_403():
    """질문이 해당 회차 소속이 아님 → 403"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, {**QUESTION_DOC, "session_id": "other-sess"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "답변"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────
# 하위 호환성
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_includes_answer_content():
    """질문 목록 응답에 answerContent 포함"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_with_answer = {**QUESTION_DOC, "status": "ANSWERED", "answer_content": "이미 답변된 질문"}

    async def stream_docs():
        doc = _make_doc(True, q_with_answer)
        yield doc

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.where.return_value.where.return_value.stream = stream_docs
        db.collection.return_value.where.return_value.stream = stream_docs

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) > 0
    assert "answerContent" in items[0]
    assert items[0]["answerContent"] == "이미 답변된 질문"


@pytest.mark.asyncio
async def test_list_answer_content_none_for_no_answer():
    """answer_content 없는 기존 문서 → answerContent: null (하위 호환)"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_no_answer = {k: v for k, v in QUESTION_DOC.items() if k != "answer_content"}

    async def stream_docs():
        doc = _make_doc(True, q_no_answer)
        yield doc

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)
        db.collection.return_value.where.return_value.where.return_value.stream = stream_docs
        db.collection.return_value.where.return_value.stream = stream_docs

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                f"/api/v1/questions/sessions/{SESSION_ID}/questions",
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) > 0
    assert "answerContent" in items[0]
    assert items[0]["answerContent"] is None


@pytest.mark.asyncio
async def test_answer_recalculates_cluster_score():
    """클러스터에 속한 질문에 답변하면 해당 클러스터 점수를 바로 다시 계산"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, {**QUESTION_DOC, "cluster_id": "cluster-001"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.services.confusion_score.recalculate", new_callable=AsyncMock) as recalc:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(side_effect=[session_doc, q_doc])
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                ANSWER_URL,
                json={"answerContent": "미분은 순간 변화율입니다."},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    recalc.assert_awaited_once_with(SESSION_ID, "cluster-001", db)


@pytest.mark.asyncio
async def test_status_change_recalculates_cluster_score():
    """질문 상태 변경(숨김·답변 처리)도 해당 클러스터 점수를 다시 계산"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, {**QUESTION_DOC, "cluster_id": "cluster-001"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.services.confusion_score.recalculate", new_callable=AsyncMock) as recalc:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(side_effect=[session_doc, q_doc])
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                f"/api/v1/sessions/{SESSION_ID}/questions/{QUESTION_ID}/status",
                json={"status": "HIDDEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    recalc.assert_awaited_once_with(SESSION_ID, "cluster-001", db)
