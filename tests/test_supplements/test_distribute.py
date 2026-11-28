"""F-10: 보충자료 배포 API 테스트 (Mock 데이터 사용)
트랜잭션 경계(_run_distribute_transaction)를 mock하여 비즈니스 로직만 검증.
실제 Firestore 동시성 검증은 별도 통합 테스트(F-09 완료 후) 필요.
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.core.security import create_access_token, create_anon_token
from app.api.v1.supplements.routes import _AlreadyDistributed

SESSION_ID = "sess-supp-001"
PROF_ID = "prof-supp-001"
SUPPLEMENT_ID = "supp-001"
UNIT_ID = "unit-001"

PROF_TOKEN = create_access_token({"sub": PROF_ID, "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_anon_token(session_id=SESSION_ID, anon_id="anon-001")
OTHER_PROF_TOKEN = create_access_token({"sub": "other-prof", "email": "other@test.com", "role": "PROFESSOR"})

ACTIVE_SESSION = {
    "id": SESSION_ID, "professor_id": PROF_ID,
    "title": "테스트 수업", "status": "ACTIVE", "participant_count": 10,
}

# Dev C가 F-09에서 생성할 보충자료 Mock 데이터 (DB_STRUCTURE.md 기준)
MOCK_SUPPLEMENT = {
    "id": SUPPLEMENT_ID,
    "unit_id": UNIT_ID,
    "professor_id": PROF_ID,
    "explanation": "미분은 순간 변화율로, f'(x) = lim(h→0) [f(x+h)-f(x)]/h 로 정의됩니다.",
    "examples": ["속도는 위치의 미분", "가속도는 속도의 미분"],
    "check_question": "f(x)=x²의 미분은?",
    "distributed": False,
    "distributed_at": None,
    "created_at": "2026-11-29T00:00:00+00:00",
}

DISTRIBUTE_URL = f"/api/v1/sessions/{SESSION_ID}/supplements/{SUPPLEMENT_ID}/distribute"
GET_URL = f"/api/v1/sessions/{SESSION_ID}/supplements/{SUPPLEMENT_ID}"

TXN_PATH = "app.api.v1.supplements.routes._run_distribute_transaction"


def _make_doc(exists=True, data=None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or {}
    return doc


def _setup_db(mock_db, session_data, supp_data, update_mock=None):
    """공통 DB mock 셋업 헬퍼"""
    db = mock_db.return_value
    session_doc = _make_doc(True, session_data)
    supp_doc = _make_doc(True, supp_data)
    db.collection.return_value.document.return_value.get = AsyncMock(
        side_effect=[session_doc, supp_doc]
    )
    if update_mock is not None:
        db.collection.return_value.document.return_value.update = update_mock
    return db


# ─────────────────────────────────────────────────────────────
# POST /distribute — 성공 케이스
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_distribute_success_200():
    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, new_callable=AsyncMock), \
         patch("app.api.v1.supplements.routes.publish", new_callable=AsyncMock):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 200
    assert resp.json()["success"] is True


@pytest.mark.asyncio
async def test_distribute_response_fields():
    """응답에 supplementId, distributed, distributedAt 포함"""
    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, new_callable=AsyncMock), \
         patch("app.api.v1.supplements.routes.publish", new_callable=AsyncMock):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    data = resp.json()["data"]
    assert data["supplementId"] == SUPPLEMENT_ID
    assert data["distributed"] is True
    assert data["distributedAt"] is not None


@pytest.mark.asyncio
async def test_distribute_transaction_called():
    """트랜잭션 함수(_run_distribute_transaction)가 호출되는지 확인"""
    txn_mock = AsyncMock()

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, txn_mock), \
         patch("app.api.v1.supplements.routes.publish", new_callable=AsyncMock):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    txn_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_distribute_ws_event_published():
    """트랜잭션 성공 후 supplement.distributed WS 이벤트 발행"""
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, new_callable=AsyncMock), \
         patch("app.api.v1.supplements.routes.publish", side_effect=capture):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert published["event"] == "supplement.distributed"
    ws_data = published["data"]
    assert ws_data["supplementId"] == SUPPLEMENT_ID
    assert ws_data["unitId"] == UNIT_ID
    assert "explanation" in ws_data
    assert "examples" in ws_data
    assert "checkQuestion" in ws_data
    assert "ts" in published


@pytest.mark.asyncio
async def test_distribute_ws_camelcase():
    """WS data 필드가 camelCase인지 확인"""
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, new_callable=AsyncMock), \
         patch("app.api.v1.supplements.routes.publish", side_effect=capture):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    ws_data = published["data"]
    assert "supplementId" in ws_data
    assert "unitId" in ws_data
    assert "checkQuestion" in ws_data
    assert "supplement_id" not in ws_data
    assert "unit_id" not in ws_data
    assert "check_question" not in ws_data


@pytest.mark.asyncio
async def test_distribute_ws_full_content():
    """WS 이벤트가 보충자료 전체 내용을 포함하는지 확인"""
    published = {}

    async def capture(session_id, payload, **kwargs):
        published.update(payload)

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, new_callable=AsyncMock), \
         patch("app.api.v1.supplements.routes.publish", side_effect=capture):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    ws_data = published["data"]
    assert ws_data["explanation"] == MOCK_SUPPLEMENT["explanation"]
    assert ws_data["examples"] == MOCK_SUPPLEMENT["examples"]
    assert ws_data["checkQuestion"] == MOCK_SUPPLEMENT["check_question"]


@pytest.mark.asyncio
async def test_distribute_ws_not_published_on_txn_failure():
    """트랜잭션 실패(INTERNAL_ERROR) 시 WS 이벤트 미발행"""
    ws_mock = AsyncMock()

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, side_effect=Exception("Firestore 오류")), \
         patch("app.api.v1.supplements.routes.publish", ws_mock):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 500
    ws_mock.assert_not_awaited()


# ─────────────────────────────────────────────────────────────
# 중복 배포 방지
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_distribute_duplicate_409_optimistic():
    """낙관적 체크: 이미 배포된 보충자료 → 409 (트랜잭션 진입 전)"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    already_distributed = _make_doc(True, {
        **MOCK_SUPPLEMENT, "distributed": True, "distributed_at": "2026-11-29T01:00:00+00:00"
    })

    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, already_distributed]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_distribute_duplicate_409_via_transaction():
    """트랜잭션이 _AlreadyDistributed를 발생시키면 409"""
    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, side_effect=_AlreadyDistributed()):
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CONFLICT"


@pytest.mark.asyncio
async def test_distribute_concurrent_only_one_succeeds():
    """동시 배포 요청: 트랜잭션이 순차 처리 — 첫 번째만 성공, 두 번째는 _AlreadyDistributed"""
    call_count = 0

    async def txn_once(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count > 1:
            raise _AlreadyDistributed()

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, side_effect=txn_once), \
         patch("app.api.v1.supplements.routes.publish", new_callable=AsyncMock):
        db = mock_db.return_value
        # 두 요청 모두 낙관적 체크를 통과할 수 있도록 미배포 상태로 설정
        session_doc = _make_doc(True, ACTIVE_SESSION)
        supp_doc = _make_doc(True, MOCK_SUPPLEMENT)
        db.collection.return_value.document.return_value.get = AsyncMock(
            return_value=session_doc  # 모든 호출에 동일 반환
        )
        # supp_ref.get()과 session_ref.get()이 같은 체인을 쓰므로
        # side_effect로 순서 지정
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, supp_doc, session_doc, supp_doc]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            results = await asyncio.gather(
                client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"}),
                client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"}),
            )

    statuses = sorted([r.status_code for r in results])
    assert statuses == [200, 409], f"Expected [200, 409], got {statuses}"


@pytest.mark.asyncio
async def test_distribute_ws_not_published_on_concurrent_duplicate():
    """동시 중복 배포 시 실패 요청은 WS 이벤트를 발행하지 않음"""
    published_events = []

    async def capture(session_id, payload, **kwargs):
        published_events.append(payload)

    call_count = 0

    async def txn_once(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count > 1:
            raise _AlreadyDistributed()

    with patch("app.api.v1.supplements.routes.get_db") as mock_db, \
         patch(TXN_PATH, side_effect=txn_once), \
         patch("app.api.v1.supplements.routes.publish", side_effect=capture):
        db = mock_db.return_value
        session_doc = _make_doc(True, ACTIVE_SESSION)
        supp_doc = _make_doc(True, MOCK_SUPPLEMENT)
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, supp_doc, session_doc, supp_doc]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await asyncio.gather(
                client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"}),
                client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"}),
            )

    # WS 이벤트는 성공한 1건만 발행
    assert len(published_events) == 1
    assert published_events[0]["event"] == "supplement.distributed"


# ─────────────────────────────────────────────────────────────
# 권한 검증
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_distribute_student_rejected_403():
    """학생 토큰 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_distribute_no_token_401():
    """토큰 없음 → 403"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(DISTRIBUTE_URL)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_distribute_not_session_owner_403():
    """세션 소유자 아닌 교수 → 403"""
    session_doc = _make_doc(True, {**ACTIVE_SESSION, "professor_id": "other-prof"})

    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(return_value=session_doc)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_distribute_not_supplement_owner_403():
    """보충자료 생성 교수가 아닌 경우 → 403"""
    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        _setup_db(mock_db, ACTIVE_SESSION, {**MOCK_SUPPLEMENT, "professor_id": "another-prof"})

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 403


# ─────────────────────────────────────────────────────────────
# 존재하지 않는 리소스
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_distribute_supplement_not_found_404():
    """존재하지 않는 보충자료 → 404"""
    session_doc = _make_doc(True, ACTIVE_SESSION)
    no_supp = _make_doc(exists=False)

    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, no_supp]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(DISTRIBUTE_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 404


# ─────────────────────────────────────────────────────────────
# GET /supplements/{id} — 보충자료 단건 조회
# ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_supplement_success_200():
    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(GET_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_get_supplement_response_camelcase():
    """응답 필드가 camelCase인지 확인"""
    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        _setup_db(mock_db, ACTIVE_SESSION, MOCK_SUPPLEMENT)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(GET_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    data = resp.json()["data"]
    assert "unitId" in data
    assert "checkQuestion" in data
    assert "distributedAt" in data
    assert "createdAt" in data
    assert "unit_id" not in data
    assert "check_question" not in data


@pytest.mark.asyncio
async def test_get_supplement_not_found_404():
    session_doc = _make_doc(True, ACTIVE_SESSION)
    no_supp = _make_doc(exists=False)

    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        db = mock_db.return_value
        db.collection.return_value.document.return_value.get = AsyncMock(
            side_effect=[session_doc, no_supp]
        )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(GET_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_supplement_not_owner_403():
    with patch("app.api.v1.supplements.routes.get_db") as mock_db:
        _setup_db(mock_db, ACTIVE_SESSION, {**MOCK_SUPPLEMENT, "professor_id": "another-prof"})

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(GET_URL, headers={"Authorization": f"Bearer {PROF_TOKEN}"})

    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_get_supplement_student_rejected_403():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(GET_URL, headers={"Authorization": f"Bearer {ANON_TOKEN}"})
    assert resp.status_code == 403
