import pytest
import json
from unittest.mock import AsyncMock, MagicMock, patch
from starlette.testclient import TestClient

from app.main import app
from app.core.security import create_access_token, create_anon_token
from app.ws.event_bus import _connections, connect as bus_connect, publish

SESSION_ID = "sess-ws-001"
PROF_ID = "prof-001"

PROF_TOKEN = create_access_token({"sub": PROF_ID, "email": "p@test.com", "role": "PROFESSOR"})
ANON_TOKEN = create_anon_token(session_id=SESSION_ID, anon_id="anon-001")
OTHER_SESSION_TOKEN = create_anon_token(session_id="other-sess", anon_id="anon-999")

SESSION_DOC = {
    "id": SESSION_ID,
    "professor_id": PROF_ID,
    "title": "테스트 수업",
    "status": "ACTIVE",
}


@pytest.fixture(autouse=True)
def clear_connections():
    _connections.clear()
    yield
    _connections.clear()


def _make_session_doc(exists=True, data=None):
    doc = MagicMock()
    doc.exists = exists
    doc.to_dict.return_value = data or SESSION_DOC
    return doc


def _ws_url(session_id=SESSION_ID, token=None):
    t = token or ANON_TOKEN
    return f"/ws/sessions/{session_id}?token={t}"


# ── 정상 연결 ──────────────────────────────────────────────

def test_student_connect_success():
    client = TestClient(app)
    with client.websocket_connect(_ws_url()) as ws:
        assert SESSION_ID in _connections


def test_professor_connect_success():
    doc = _make_session_doc()
    with patch("app.ws.handler.get_db") as mock_db:
        mock_db.return_value.collection.return_value.document.return_value.get = AsyncMock(return_value=doc)
        client = TestClient(app)
        with client.websocket_connect(_ws_url(token=PROF_TOKEN)) as ws:
            assert SESSION_ID in _connections


# ── 잘못된 / 만료된 JWT ────────────────────────────────────

def test_invalid_token_rejected():
    client = TestClient(app)
    with pytest.raises(Exception):
        with client.websocket_connect(_ws_url(token="invalid.token.here")):
            pass


def test_expired_token_rejected():
    from datetime import datetime, timedelta, timezone
    from jose import jwt
    from app.core.config import settings

    expired_payload = {
        "sub": "anon-exp",
        "session_id": SESSION_ID,
        "role": "ANON",
        "exp": datetime.now(timezone.utc) - timedelta(hours=1),
    }
    expired_token = jwt.encode(expired_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

    client = TestClient(app)
    with pytest.raises(Exception):
        with client.websocket_connect(_ws_url(token=expired_token)):
            pass


# ── 세션 접근 차단 ─────────────────────────────────────────

def test_student_wrong_session_rejected():
    """학생 JWT의 session_id와 경로 session_id 불일치 → 차단"""
    client = TestClient(app)
    with pytest.raises(Exception):
        with client.websocket_connect(_ws_url(token=OTHER_SESSION_TOKEN)):
            pass


def test_professor_not_owner_rejected():
    """다른 교수 소유 세션 → 차단"""
    doc = _make_session_doc(data={**SESSION_DOC, "professor_id": "other-prof"})
    with patch("app.ws.handler.get_db") as mock_db:
        mock_db.return_value.collection.return_value.document.return_value.get = AsyncMock(return_value=doc)
        client = TestClient(app)
        with pytest.raises(Exception):
            with client.websocket_connect(_ws_url(token=PROF_TOKEN)):
                pass


def test_professor_session_not_found_rejected():
    doc = _make_session_doc(exists=False)
    with patch("app.ws.handler.get_db") as mock_db:
        mock_db.return_value.collection.return_value.document.return_value.get = AsyncMock(return_value=doc)
        client = TestClient(app)
        with pytest.raises(Exception):
            with client.websocket_connect(_ws_url(token=PROF_TOKEN)):
                pass


# ── ping/pong ─────────────────────────────────────────────

def test_ping_returns_pong():
    client = TestClient(app)
    with client.websocket_connect(_ws_url()) as ws:
        ws.send_text(json.dumps({"event": "ping"}))
        msg = json.loads(ws.receive_text())
        assert msg["event"] == "pong"


# ── 다중 클라이언트 전체 발송 ──────────────────────────────

@pytest.mark.asyncio
async def test_publish_reaches_all_connected_clients():
    ws1_mock = MagicMock()
    ws1_mock.send_text = AsyncMock()
    ws2_mock = MagicMock()
    ws2_mock.send_text = AsyncMock()

    await bus_connect(SESSION_ID, ws1_mock, "anon-1")
    await bus_connect(SESSION_ID, ws2_mock, "anon-2")

    payload = {"event": "question.created", "data": {"id": "q-1"}, "ts": "2026-01-01T00:00:00Z"}
    await publish(SESSION_ID, payload)

    ws1_mock.send_text.assert_awaited_once()
    ws2_mock.send_text.assert_awaited_once()


# ── 연결 해제 후 정리 ──────────────────────────────────────

def test_disconnect_cleans_up_on_close():
    client = TestClient(app)
    with client.websocket_connect(_ws_url()) as ws:
        assert SESSION_ID in _connections
    # with 블록 종료 → disconnect 호출
    assert len(_connections.get(SESSION_ID, {})) == 0


# ── 회귀: event_bus import 정상 ────────────────────────────

def test_event_bus_import_no_regression():
    from app.ws.event_bus import connect, disconnect, publish
    assert callable(connect)
    assert callable(disconnect)
    assert callable(publish)
