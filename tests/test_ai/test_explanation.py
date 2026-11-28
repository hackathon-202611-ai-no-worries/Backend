"""
#10: 재설명 초안 생성 테스트 (FEAT-031) — 동기 방식
- POST /clusters/{clusterId}/explanation — 200 반환, result·pdfUrl 포함
- GET /jobs/{jobId} — 작업 결과 조회
- 클러스터 없음 404, 권한 없음 403, AI 실패 500
"""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from app.core.security import create_access_token

PROF_TOKEN = create_access_token({"sub": "prof-001", "email": "p@test.com", "role": "PROFESSOR"})
PROF_HEADERS = {"Authorization": f"Bearer {PROF_TOKEN}"}

SESSION_DATA = {
    "id": "sess-001",
    "professor_id": "prof-001",
    "title": "테스트 수업",
    "status": "ACTIVE",
}

CLUSTER_DATA = {
    "id": "cluster-001",
    "session_id": "sess-001",
    "title": "미분의 개념",
    "summary": "미분 관련 질문 클러스터",
}

JOB_DATA = {
    "id": "job-001",
    "type": "EXPLANATION_DRAFT",
    "cluster_id": "cluster-001",
    "session_id": "sess-001",
    "professor_id": "prof-001",
    "status": "COMPLETED",
    "result": {
        "headline": "미분은 순간 변화율",
        "explanation": "본문",
        "example": "예시",
        "checkQuestion": "확인 질문",
    },
    "created_at": "2026-11-29T10:00:00+00:00",
}

EXPLANATION_REQUEST = {
    "style": "비유형",
    "targetLevel": "학부 2학년",
    "maxLength": 600,
}

AI_RESULT = {
    "headline": "미분은 순간 변화율",
    "explanation": "본문",
    "example": "예시",
    "checkQuestion": "확인 질문",
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


def _make_query_stream(items: list[dict]):
    """where().stream() 체인을 흉내내는 async generator mock."""
    async def _stream():
        for d in items:
            m = MagicMock()
            m.to_dict.return_value = d
            yield m

    query = MagicMock()
    query.where.return_value = query
    query.stream.return_value = _stream()
    return query


@pytest.mark.asyncio
async def test_create_explanation_success(client):
    """POST /clusters/{clusterId}/explanation — 200 반환, result·pdfUrl 포함"""
    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db, \
         patch("app.api.v1.jobs.routes.generate_explanation", new_callable=AsyncMock, return_value=AI_RESULT):

        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, CLUSTER_DATA), _make_doc(True, SESSION_DATA)]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.where.return_value = _make_query_stream([])

        resp = await client.post(
            "/api/v1/clusters/cluster-001/explanation",
            json=EXPLANATION_REQUEST,
            headers=PROF_HEADERS,
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert "jobId" in body["data"]
    assert body["data"]["result"]["headline"] == AI_RESULT["headline"]
    assert "pdfUrl" in body["data"]


@pytest.mark.asyncio
async def test_create_explanation_cluster_not_found(client):
    """클러스터 없음 — 404 반환"""
    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(False)
        )

        resp = await client.post(
            "/api/v1/clusters/nonexistent/explanation",
            json=EXPLANATION_REQUEST,
            headers=PROF_HEADERS,
        )

    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_create_explanation_forbidden(client):
    """다른 교수의 클러스터 — 403 반환"""
    other_session = {**SESSION_DATA, "professor_id": "other-prof"}

    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, CLUSTER_DATA), _make_doc(True, other_session)]
        )

        resp = await client.post(
            "/api/v1/clusters/cluster-001/explanation",
            json=EXPLANATION_REQUEST,
            headers=PROF_HEADERS,
        )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_create_explanation_ai_failure(client):
    """AI 호출 실패 — 500 반환"""
    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db, \
         patch("app.api.v1.jobs.routes.generate_explanation", new_callable=AsyncMock,
               side_effect=Exception("AI error")):

        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, CLUSTER_DATA), _make_doc(True, SESSION_DATA)]
        )
        db.collection.return_value.where.return_value = _make_query_stream([])

        resp = await client.post(
            "/api/v1/clusters/cluster-001/explanation",
            json=EXPLANATION_REQUEST,
            headers=PROF_HEADERS,
        )

    assert resp.status_code == 500
    assert resp.json()["error"]["code"] == "AI_ERROR"


@pytest.mark.asyncio
async def test_get_job_status(client):
    """GET /jobs/{jobId} — 작업 결과 조회"""
    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(True, JOB_DATA)
        )

        resp = await client.get("/api/v1/jobs/job-001", headers=PROF_HEADERS)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["data"]["status"] == "COMPLETED"
    assert body["data"]["result"]["headline"] == "미분은 순간 변화율"


@pytest.mark.asyncio
async def test_get_job_not_found(client):
    """존재하지 않는 job — 404 반환"""
    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db:
        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_make_doc(False)
        )

        resp = await client.get("/api/v1/jobs/nonexistent", headers=PROF_HEADERS)

    assert resp.status_code == 404
