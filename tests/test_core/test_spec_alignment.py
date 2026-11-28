"""API 명세 정합성 테스트
- 응답 camelCase 변환 + 내부 필드(anon_id) 제거
- 에러 응답 envelope 통일 (토큰 누락 401, 검증 실패 422)
- 질문 API 명세 경로 + 구 경로 호환
- 요청 camelCase 필드 허용
- 회차 종료 시 ended_at 기록, session.ended payload, 리포트·이해도 집계 호출
- job.completed 교수 전용 발송
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.casing import camelize
from app.core.security import create_access_token

PROF_HEADERS = {"Authorization": "Bearer " + create_access_token({"sub": "prof-001", "role": "PROFESSOR"})}


def _doc(exists=True, data=None):
    d = MagicMock()
    d.exists = exists
    d.to_dict.return_value = data or {}
    return d


def test_camelize_nested_and_drops_private_fields():
    src = {"session_id": "s", "anon_id": "secret", "ai_status": {"done_count": 1},
           "top_clusters": [{"cluster_id": "c", "anon_id": "x"}], "is_mock": True}
    assert camelize(src) == {"sessionId": "s", "aiStatus": {"doneCount": 1}, "topClusters": [{"clusterId": "c"}]}


@pytest.mark.asyncio
async def test_missing_token_returns_401_envelope(client):
    resp = await client.get("/api/v1/sessions")
    assert resp.status_code == 401
    assert resp.json() == {"success": False, "error": {"code": "UNAUTHORIZED", "message": "인증이 필요하거나 토큰이 만료되었습니다."}}


@pytest.mark.asyncio
async def test_invalid_token_returns_401_envelope(client):
    resp = await client.get("/api/v1/sessions", headers={"Authorization": "Bearer garbage"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.asyncio
async def test_student_token_on_professor_api_returns_403_envelope(client):
    from app.core.security import create_anon_token
    headers = {"Authorization": "Bearer " + create_anon_token("sess-001", "anon-1")}
    resp = await client.get("/api/v1/sessions", headers=headers)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_validation_error_envelope(client):
    resp = await client.post("/api/v1/auth/login", json={"email": "a@b.c"})
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False and body["error"]["code"] == "VALIDATION_ERROR"
    assert "password" in body["error"]["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [
    "/api/v1/sessions/sess-001/questions",            # 명세 경로
    "/api/v1/questions/sessions/sess-001/questions",  # 구 경로 (호환)
])
async def test_question_paths(client, path):
    with patch("app.api.v1.questions.routes.get_db") as get_db:
        get_db.return_value.collection.return_value.document.return_value.get = AsyncMock(
            return_value=_doc(True, {"professor_id": "prof-001"}))

        async def empty():
            return
            yield
        get_db.return_value.collection.return_value.where.return_value.stream = lambda: empty()
        resp = await client.get(path, headers=PROF_HEADERS)
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_spec_path_in_openapi_and_legacy_hidden(client):
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/api/v1/sessions/{session_id}/questions" in paths
    assert not any(p.startswith("/api/v1/questions/") for p in paths)


@pytest.mark.asyncio
async def test_create_session_accepts_camel_case_body(client):
    with patch("app.api.v1.sessions.routes.get_db") as get_db:
        get_db.return_value.collection.return_value.document.return_value.set = AsyncMock()
        resp = await client.post("/api/v1/sessions", headers=PROF_HEADERS, json={
            "title": "t", "unitIds": ["u-1"], "scheduledAt": "2026-12-01T09:00:00Z"})
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["unitIds"] == ["u-1"] and "joinCode" in data and "professor_id" not in data


@pytest.mark.asyncio
async def test_join_returns_camel_case(client):
    session = {"id": "sess-001", "title": "수업", "participant_count": 0}
    with patch("app.api.v1.sessions.routes.get_db") as get_db:
        db = get_db.return_value

        async def one():
            yield _doc(True, session)
        db.collection.return_value.where.return_value.limit.return_value.stream = lambda: one()
        db.collection.return_value.document.return_value.collection.return_value.document.return_value.set = AsyncMock()
        db.collection.return_value.document.return_value.update = AsyncMock()
        resp = await client.post("/api/v1/sessions/join", json={"joinCode": "abc123"})
    assert resp.status_code == 200
    assert set(resp.json()["data"]) == {"anonToken", "sessionId", "sessionTitle", "nickname"}


@pytest.mark.asyncio
async def test_end_session_records_time_publishes_and_finalizes(client):
    ref = AsyncMock()
    ref.get = AsyncMock(return_value=_doc(True, {"id": "sess-001", "professor_id": "prof-001", "status": "ACTIVE"}))
    ref.update = AsyncMock()

    with patch("app.api.v1.sessions.routes.get_db") as get_db, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock) as publish, \
         patch("app.services.report_service.create_session_report", new_callable=AsyncMock) as report, \
         patch("app.services.concept_score_service.accumulate_concept_scores", new_callable=AsyncMock) as scores:
        get_db.return_value.collection.return_value.document.return_value = ref
        resp = await client.patch("/api/v1/sessions/sess-001/end", headers=PROF_HEADERS)

    assert resp.status_code == 200
    assert resp.json()["data"] == {"sessionId": "sess-001", "status": "ENDED"}
    update = ref.update.call_args[0][0]
    assert update["status"] == "ENDED" and "ended_at" in update
    event = publish.call_args[0][1]
    assert event["event"] == "session.ended" and event["data"] == {"sessionId": "sess-001"} and "ts" in event
    report.assert_awaited_once()
    scores.assert_awaited_once_with("sess-001", "prof-001", get_db.return_value)


@pytest.mark.asyncio
async def test_end_session_succeeds_even_if_report_fails(client):
    ref = AsyncMock()
    ref.get = AsyncMock(return_value=_doc(True, {"id": "sess-001", "professor_id": "prof-001", "status": "ACTIVE"}))
    with patch("app.api.v1.sessions.routes.get_db") as get_db, \
         patch("app.ws.event_bus.publish", new_callable=AsyncMock), \
         patch("app.services.report_service.create_session_report", new_callable=AsyncMock, side_effect=Exception("boom")), \
         patch("app.services.concept_score_service.accumulate_concept_scores", new_callable=AsyncMock) as scores:
        get_db.return_value.collection.return_value.document.return_value = ref
        resp = await client.patch("/api/v1/sessions/sess-001/end", headers=PROF_HEADERS)
    assert resp.status_code == 200
    scores.assert_awaited_once()


@pytest.mark.asyncio
async def test_job_completed_professors_only_camel_case():
    db = MagicMock()
    db.collection.return_value.document.return_value.update = AsyncMock()

    class Body:
        style, target_level, max_length = "비유형", "학부", 600

    result = {"headline": "h", "explanation": "e", "example": "x", "check_question": "q"}
    with patch("app.api.v1.jobs.routes.generate_explanation", new_callable=AsyncMock, return_value=result), \
         patch("app.api.v1.jobs.routes.publish", new_callable=AsyncMock) as publish:
        from app.api.v1.jobs.routes import _run_explanation
        await _run_explanation("job-1", {"session_id": "sess-1", "title": "t", "summary": "s"}, Body(), db)

    event = publish.call_args[0][1]
    assert event["data"]["jobId"] == "job-1"
    assert event["data"]["result"]["checkQuestion"] == "q"
    assert publish.call_args.kwargs["professors_only"] is True


@pytest.mark.asyncio
async def test_event_bus_professors_only():
    from app.ws import event_bus
    prof_ws, student_ws = AsyncMock(), AsyncMock()
    event_bus._connections.clear()
    await event_bus.connect("s", prof_ws, None)
    await event_bus.connect("s", student_ws, "anon-1")

    await event_bus.publish("s", {"event": "job.completed"}, professors_only=True)

    prof_ws.send_text.assert_awaited_once()
    student_ws.send_text.assert_not_awaited()
    event_bus._connections.clear()
