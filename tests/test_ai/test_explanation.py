"""
#10: 재설명 초안 생성 테스트 (FEAT-031)
- POST /clusters/{clusterId}/explanation — 202 반환 및 job 생성
- GET /jobs/{jobId} — 작업 상태 조회
- 재설명 완료 시 job.completed WS 발행
- AI 3회 실패 시 job status: FAILED
- 클러스터 없음 404, 권한 없음 403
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
        "check_question": "확인 질문",
    },
    "created_at": "2026-11-29T10:00:00+00:00",
}

EXPLANATION_REQUEST = {
    "style": "비유형",
    "target_level": "학부 2학년",
    "max_length": 600,
}


def _make_doc(exists: bool, data: dict = None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


@pytest.mark.asyncio
async def test_create_explanation_accepted(client):
    """POST /clusters/{clusterId}/explanation — 202 반환, jobId 포함"""
    job_ref = AsyncMock()
    job_ref.set = AsyncMock()

    with patch("app.api.v1.jobs.routes.get_db") as mock_get_db, \
         patch("app.api.v1.jobs.routes._run_explanation", new_callable=AsyncMock), \
         patch("app.api.v1.jobs.routes.asyncio.create_task", side_effect=lambda coro: (coro.close(), MagicMock())[1]):

        db = mock_get_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[_make_doc(True, CLUSTER_DATA), _make_doc(True, SESSION_DATA)]
        )
        db.collection.return_value.document.return_value.set = AsyncMock()

        resp = await client.post(
            "/api/v1/clusters/cluster-001/explanation",
            json=EXPLANATION_REQUEST,
            headers=PROF_HEADERS,
        )

    assert resp.status_code == 202
    body = resp.json()
    assert body["success"] is True
    assert "jobId" in body["data"]
    assert body["data"]["type"] == "EXPLANATION_DRAFT"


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
async def test_get_job_status(client):
    """GET /jobs/{jobId} — 작업 상태 조회"""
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


@pytest.mark.asyncio
async def test_explanation_job_completed_ws_event():
    """재설명 완료 시 job.completed WS 이벤트 발행"""
    ai_result = {
        "headline": "미분은 순간 변화율",
        "explanation": "본문",
        "example": "예시",
        "check_question": "확인 질문",
    }

    mock_db = MagicMock()
    job_ref = AsyncMock()
    job_ref.update = AsyncMock()
    mock_db.collection.return_value.document.return_value = job_ref

    class FakeBody:
        style = "비유형"
        target_level = "학부 2학년"
        max_length = 600

    with patch("app.api.v1.jobs.routes.generate_explanation", new_callable=AsyncMock, return_value=ai_result), \
         patch("app.api.v1.jobs.routes.publish", new_callable=AsyncMock) as mock_publish:

        from app.api.v1.jobs.routes import _run_explanation
        await _run_explanation("job-001", CLUSTER_DATA, FakeBody(), mock_db)

        job_ref.update.assert_called_with({"status": "COMPLETED", "result": ai_result})
        mock_publish.assert_called_once()
        event = mock_publish.call_args[0][1]
        assert event["event"] == "job.completed"
        assert event["data"]["jobId"] == "job-001"


@pytest.mark.asyncio
async def test_explanation_ai_failure_sets_failed():
    """AI 3회 실패 시 job status: FAILED"""
    mock_db = MagicMock()
    job_ref = AsyncMock()
    job_ref.update = AsyncMock()
    mock_db.collection.return_value.document.return_value = job_ref

    class FakeBody:
        style = "비유형"
        target_level = "학부 2학년"
        max_length = 600

    with patch("app.api.v1.jobs.routes.generate_explanation", new_callable=AsyncMock, side_effect=Exception("AI error")), \
         patch("app.core.config.settings") as mock_settings:
        mock_settings.AI_MAX_RETRIES = 3

        from app.api.v1.jobs.routes import _run_explanation
        await _run_explanation("job-001", CLUSTER_DATA, FakeBody(), mock_db)

        job_ref.update.assert_called_with({"status": "FAILED"})
