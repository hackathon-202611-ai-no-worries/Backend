"""
#9: 클러스터링 및 Top 3 조회 테스트 (FEAT-022, FEAT-025, FEAT-026)
- 클러스터 배정 후 cluster.updated WS 발행
- Top 3 갱신 시 cluster.top_changed 발행
- GET /sessions/{sessionId}/clusters/top 응답 형식
- GET /sessions/{sessionId}/clusters/{clusterId} 상세 조회
- 클러스터 상세 403/404 에러 처리
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_access_token({"sub": "anon-001", "session_id": "sess-001", "role": "ANON"})
PROF_HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}
ANON_HEADERS = {"Authorization": f"Bearer {ANON_TOKEN}"}

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "테스트 수업",
    "status": "ACTIVE",
    "participant_count": 10,
}

CLUSTER_DATA = {
    "id": "cluster-001",
    "session_id": "sess-001",
    "title": "미분의 개념",
    "summary": "미분 관련 질문 클러스터",
    "question_count": 5,
    "unique_student_count": 8,
    "confusion_score": 72.5,
    "rank": 1,
    "status": "ACTIVE",
    "updated_at": "2026-11-29T10:00:00+00:00",
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


def _async_iter(items):
    """async for 에서 사용 가능한 MagicMock 스트림 반환"""
    async def _gen():
        for item in items:
            yield item
    mock = MagicMock()
    mock.__aiter__ = lambda self: _gen()
    return mock


@pytest.mark.asyncio
async def test_get_top_clusters(client):
    """GET /sessions/{sessionId}/clusters/top — Top N 반환"""
    cluster_doc = MagicMock()
    cluster_doc.to_dict.return_value = CLUSTER_DATA

    sample_q_doc = MagicMock()
    sample_q_doc.to_dict.return_value = {"content": "샘플 질문"}

    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        # 교수 소유 확인용 회차 조회
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, SESSION_DATA)
        )
        # 클러스터 목록 조회
        db.collection.return_value.where.return_value.stream = MagicMock(
            return_value=_async_iter([cluster_doc])
        )
        # 샘플 질문 조회
        db.collection.return_value.where.return_value.where.return_value.limit.return_value.stream = MagicMock(
            return_value=_async_iter([sample_q_doc])
        )

        resp = await client.get("/api/v1/sessions/sess-001/clusters/top", headers=PROF_HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    items = body["data"]["items"]
    assert len(items) == 1
    assert items[0]["rank"] == 1
    assert items[0]["clusterId"] == "cluster-001"
    assert items[0]["confusionScore"] == 72.5
    assert "updatedAt" in body["data"]


@pytest.mark.asyncio
async def test_get_top_clusters_limit(client):
    """GET /sessions/{sessionId}/clusters/top?limit=1 — limit 파라미터"""
    cluster_docs = [
        MagicMock(**{"to_dict.return_value": {**CLUSTER_DATA, "id": f"c-00{i}", "rank": i, "confusion_score": 80 - i * 10}})
        for i in range(1, 4)
    ]

    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.where.return_value.stream = MagicMock(
            return_value=_async_iter(cluster_docs)
        )
        db.collection.return_value.where.return_value.where.return_value.limit.return_value.stream = MagicMock(
            return_value=_async_iter([])
        )

        resp = await client.get("/api/v1/sessions/sess-001/clusters/top?limit=1", headers=ANON_HEADERS)

    assert resp.status_code == 200
    assert len(resp.json()["data"]["items"]) == 1


@pytest.mark.asyncio
async def test_get_top_clusters_professor_not_owner_403(client):
    """다른 교수의 회차 Top N 조회 → 403"""
    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, {**SESSION_DATA, "professor_id": "other-prof"})
        )
        resp = await client.get("/api/v1/sessions/sess-001/clusters/top", headers=PROF_HEADERS)

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_get_top_clusters_session_not_found_404(client):
    """없는 회차 Top N 조회(교수) → 404"""
    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=_make_doc(False))
        resp = await client.get("/api/v1/sessions/sess-001/clusters/top", headers=PROF_HEADERS)

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_top_clusters_student_other_session_403(client):
    """다른 회차에 입장한 학생 토큰으로 Top N 조회 → 403"""
    other = create_access_token({"sub": "anon-002", "session_id": "other-sess", "role": "ANON"})
    with patch("app.api.v1.clusters.routes.get_db"):
        resp = await client.get(
            "/api/v1/sessions/sess-001/clusters/top",
            headers={"Authorization": f"Bearer {other}"},
        )

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_get_cluster_detail(client):
    """GET /sessions/{sessionId}/clusters/{clusterId} — 상세 조회 및 anon_id 제외"""
    q_doc = MagicMock()
    q_doc.to_dict.return_value = {
        "id": "q-001", "content": "질문1", "status": "OPEN",
        "ai_status": "DONE", "upvote_count": 2, "anon_id": "anon-secret",
    }

    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, SESSION_DATA), _make_doc(True, CLUSTER_DATA)]
        )
        db.collection.return_value.where.return_value.stream = MagicMock(
            return_value=_async_iter([q_doc])
        )

        resp = await client.get("/api/v1/sessions/sess-001/clusters/cluster-001", headers=PROF_HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["id"] == "cluster-001"
    questions = body["data"]["questions"]
    assert len(questions) == 1
    assert "anon_id" not in questions[0]


@pytest.mark.asyncio
async def test_get_cluster_detail_forbidden(client):
    """다른 교수의 세션 — 403 반환"""
    other_session = {**SESSION_DATA, "professor_id": "other-prof"}

    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, other_session)
        )

        resp = await client.get("/api/v1/sessions/sess-001/clusters/cluster-001", headers=PROF_HEADERS)

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_get_cluster_detail_not_found(client):
    """존재하지 않는 클러스터 — 404 반환"""
    with patch("app.api.v1.clusters.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, SESSION_DATA), _make_doc(False)]
        )

        resp = await client.get("/api/v1/sessions/sess-001/clusters/nonexistent", headers=PROF_HEADERS)

    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_cluster_updated_ws_event():
    """클러스터 배정 후 cluster.updated WS 이벤트 발행"""
    questions = [{"id": "q-001", "content": "질문1", "anon_id": "anon-1"}]

    cluster_doc = MagicMock()
    cluster_doc.id = "cluster-001"
    cluster_doc.to_dict.return_value = CLUSTER_DATA

    mock_db = MagicMock()

    ai_response = '{"results": [{"question_id": "q-001", "blocked": false, "parts": [{"content": "질문1", "cluster_id": "cluster-001"}]}]}'
    mock_message = MagicMock()
    mock_message.content = [MagicMock(type="text", text=ai_response)]

    with patch("app.services.ai.cluster_service._client") as mock_client, \
         patch("app.services.ai.cluster_service.recalculate_session", new_callable=AsyncMock), \
         patch("app.services.ai.cluster_service.publish", new_callable=AsyncMock) as mock_publish:

        mock_client.messages.create = AsyncMock(return_value=mock_message)

        mock_db.collection.return_value.where.return_value.stream = MagicMock(
            return_value=_async_iter([cluster_doc])
        )
        sess_doc = MagicMock()
        sess_doc.exists = True
        sess_doc.to_dict.return_value = {"id": "sess-001", "unit_ids": []}
        mock_db.collection.return_value.document.return_value.get = AsyncMock(return_value=sess_doc)
        mock_db.collection.return_value.document.return_value.update = AsyncMock()
        mock_db.collection.return_value.document.return_value.set = AsyncMock()

        from app.services.ai.cluster_service import analyze_batch
        await analyze_batch("sess-001", questions, mock_db)

        events = [call[0][1]["event"] for call in mock_publish.call_args_list]
        assert "cluster.updated" in events
