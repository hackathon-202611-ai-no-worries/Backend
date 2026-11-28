"""Issue #6: 공감 등록·취소 및 질문 상태 변경"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.security import create_access_token, create_anon_token

SESSION_ID = "sess-upvote-001"
PROF_ID = "prof-001"
ANON_ID = "anon-upvoter-001"
ANON_ID_2 = "anon-upvoter-002"
QUESTION_ID = "q-upvote-001"

PROF_TOKEN = create_access_token({"sub": PROF_ID, "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_anon_token(session_id=SESSION_ID, anon_id=ANON_ID)
ANON_TOKEN_2 = create_anon_token(session_id=SESSION_ID, anon_id=ANON_ID_2)
OTHER_SESSION_TOKEN = create_anon_token(session_id="other-sess", anon_id="anon-other")

ACTIVE_SESSION = {
    "id": SESSION_ID, "professor_id": PROF_ID,
    "title": "테스트 수업", "status": "ACTIVE", "participant_count": 10,
}
QUESTION_DOC = {
    "id": QUESTION_ID, "session_id": SESSION_ID, "anon_id": "anon-author",
    "content": "미분이란?", "cluster_id": None,
    "status": "OPEN", "ai_status": "PENDING",
    "upvote_count": 2, "created_at": "2026-11-29T00:00:00+00:00",
}
QUESTION_WITH_CLUSTER = {**QUESTION_DOC, "cluster_id": "cluster-001"}


def _make_doc(exists=True, data=None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


UPVOTE_URL = f"/api/v1/questions/sessions/{SESSION_ID}/questions/{QUESTION_ID}/upvote"
STATUS_URL = f"/api/v1/questions/sessions/{SESSION_ID}/questions/{QUESTION_ID}/status"


# ─────────────────────────────────────────────────────────────
# POST upvote — 공감 등록
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_upvote_success_200():
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True


@pytest.mark.asyncio
async def test_upvote_response_camelcase():
    """응답 필드가 questionId, upvoteCount인지 검증"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    data = resp.json()["data"]
    assert "questionId" in data
    assert "upvoteCount" in data
    assert "question_id" not in data
    assert "upvote_count" not in data
    assert data["questionId"] == QUESTION_ID
    assert data["upvoteCount"] == QUESTION_DOC["upvote_count"] + 1


@pytest.mark.asyncio
async def test_upvote_ws_event_camelcase():
    """WS question.upvoted data가 camelCase인지 검증"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_DOC)
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", side_effect=capture):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert published["event"] == "question.upvoted"
    ws_data = published["data"]
    assert "questionId" in ws_data
    assert "upvoteCount" in ws_data
    assert "question_id" not in ws_data
    assert "upvote_count" not in ws_data


@pytest.mark.asyncio
async def test_upvote_duplicate_409():
    """동일 학생 중복 공감 → 409 CONFLICT"""
    already_upvoted = _make_doc(exists=True)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=already_upvoted)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_upvote_different_student_success():
    """다른 학생도 공감 등록 가능"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN_2}"})

    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_upvote_wrong_session_403():
    """다른 회차 학생 JWT → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {OTHER_SESSION_TOKEN}"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_upvote_question_not_found_404():
    no_upvote = _make_doc(exists=False)
    no_q = _make_doc(exists=False)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, no_q]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_upvote_question_wrong_session_403():
    """질문이 해당 회차 소속이 아니면 403"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, {**QUESTION_DOC, "session_id": "other-sess"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_upvote_triggers_cluster_recalculate():
    """cluster_id가 있으면 recalculate 호출"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_WITH_CLUSTER)
    recalc_mock = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.services.confusion_score.recalculate", recalc_mock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    recalc_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_upvote_no_cluster_no_recalculate():
    """cluster_id가 없으면 recalculate 호출 안 함"""
    no_upvote = _make_doc(exists=False)
    q_doc = _make_doc(True, QUESTION_DOC)  # cluster_id=None
    recalc_mock = AsyncMock()

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock), \
         patch("app.services.confusion_score.recalculate", recalc_mock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[no_upvote, q_doc]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    recalc_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_upvote_professor_token_rejected():
    """교수 토큰으로 공감 → 403 (get_student 가드)"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(UPVOTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})
    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────
# DELETE upvote — 공감 취소
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_remove_upvote_success_200():
    upvote_exists = _make_doc(exists=True)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[upvote_exists, q_doc]
        )
        db.collection.return_value.document.return_value.delete = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_remove_upvote_response_camelcase():
    """취소 응답 필드 questionId, upvoteCount 검증"""
    upvote_exists = _make_doc(exists=True)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[upvote_exists, q_doc]
        )
        db.collection.return_value.document.return_value.delete = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    data = resp.json()["data"]
    assert "questionId" in data
    assert "upvoteCount" in data
    assert "question_id" not in data
    assert "upvote_count" not in data
    assert data["upvoteCount"] == QUESTION_DOC["upvote_count"] - 1


@pytest.mark.asyncio
async def test_remove_upvote_no_negative():
    """공감 수 0일 때 취소해도 음수 안 됨"""
    upvote_exists = _make_doc(exists=True)
    q_doc = _make_doc(True, {**QUESTION_DOC, "upvote_count": 0})

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[upvote_exists, q_doc]
        )
        db.collection.return_value.document.return_value.delete = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 200
    assert resp.json()["data"]["upvoteCount"] == 0


@pytest.mark.asyncio
async def test_remove_upvote_not_found_409():
    """공감한 적 없는 경우 409"""
    no_upvote = _make_doc(exists=False)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=no_upvote)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_remove_upvote_wrong_session_403():
    """다른 회차 JWT → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {OTHER_SESSION_TOKEN}"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_remove_upvote_ws_event_camelcase():
    """취소 WS 이벤트 camelCase 검증"""
    upvote_exists = _make_doc(exists=True)
    q_doc = _make_doc(True, QUESTION_DOC)
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.questions.routes.get_db") as mock_db, \
         patch("app.api.v1.questions.routes.publish", side_effect=capture):
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[upvote_exists, q_doc]
        )
        db.collection.return_value.document.return_value.delete = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.delete(UPVOTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})

    assert published["event"] == "question.upvoted"
    ws_data = published["data"]
    assert "questionId" in ws_data
    assert "upvoteCount" in ws_data
    assert "question_id" not in ws_data


# ─────────────────────────────────────────────────────────────
# PATCH status — 질문 상태 변경
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_status_success_200():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "ANSWERED"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_update_status_response_camelcase():
    """응답 필드 questionId, status 검증"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, QUESTION_DOC)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "HIDDEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    data = resp.json()["data"]
    assert "questionId" in data
    assert "status" in data
    assert "question_id" not in data
    assert data["questionId"] == QUESTION_ID
    assert data["status"] == "HIDDEN"


@pytest.mark.asyncio
async def test_update_status_to_open():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, {**QUESTION_DOC, "status": "ANSWERED"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )
        db.collection.return_value.document.return_value.update = AsyncMock()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "OPEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "OPEN"


@pytest.mark.asyncio
async def test_update_status_student_rejected():
    """학생 토큰으로 상태 변경 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            STATUS_URL,
            json={"status": "HIDDEN"},
            headers={"Authorization": f"Bearer {ANON_TOKEN}"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_update_status_not_owner_prof_403():
    """비소유 교수 → 403"""
    session_doc = _make_doc(True, {**ACTIVE_SESSION, "professor_id": "other-prof"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "HIDDEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_update_status_question_not_found_404():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    no_q = _make_doc(exists=False)

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, no_q]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "HIDDEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_status_invalid_value_422():
    """명세에 없는 상태값 → 422"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            STATUS_URL,
            json={"status": "PENDING"},
            headers={"Authorization": f"Bearer {PROF_TOKEN}"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_update_status_question_wrong_session_403():
    """질문이 해당 회차 소속이 아니면 403"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    q_doc = _make_doc(True, {**QUESTION_DOC, "session_id": "other-sess"})

    with patch("app.api.v1.questions.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, q_doc]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                STATUS_URL,
                json={"status": "HIDDEN"},
                headers={"Authorization": f"Bearer {PROF_TOKEN}"},
            )

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_update_status_no_token_403():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(STATUS_URL, json={"status": "HIDDEN"})
    assert resp.status_code == 403
