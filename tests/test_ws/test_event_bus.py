import pytest
from unittest.mock import AsyncMock, MagicMock
from app.ws.event_bus import connect, disconnect, publish, _connections


def _make_ws(send_raises=False):
    ws = MagicMock()
    if send_raises:
        ws.send_text = AsyncMock(side_effect=Exception("연결 끊김"))
    else:
        ws.send_text = AsyncMock()
    return ws


@pytest.fixture(autouse=True)
def clear_connections():
    _connections.clear()
    yield
    _connections.clear()


# ── 연결 등록 ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_connect_student_stores_anon_id():
    ws = _make_ws()
    await connect("sess-1", ws, anon_id="anon-abc")
    assert _connections["sess-1"][ws] == "anon-abc"


@pytest.mark.asyncio
async def test_connect_professor_stores_none():
    ws = _make_ws()
    await connect("sess-1", ws, anon_id=None)
    assert _connections["sess-1"][ws] is None


@pytest.mark.asyncio
async def test_connect_multiple_clients_same_session():
    ws1, ws2, ws3 = _make_ws(), _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await connect("sess-1", ws2, "anon-2")
    await connect("sess-1", ws3, None)  # 교수
    assert len(_connections["sess-1"]) == 3


@pytest.mark.asyncio
async def test_connect_different_sessions_isolated():
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await connect("sess-2", ws2, "anon-2")
    assert "sess-2" not in _connections.get("sess-1", {})
    assert "sess-1" not in _connections.get("sess-2", {})


# ── 연결 해제 ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_disconnect_removes_ws():
    ws = _make_ws()
    await connect("sess-1", ws, "anon-abc")
    await disconnect("sess-1", ws)
    assert ws not in _connections.get("sess-1", {})


@pytest.mark.asyncio
async def test_disconnect_nonexistent_session_no_error():
    ws = _make_ws()
    await disconnect("nonexistent", ws)  # 예외 없어야 함


@pytest.mark.asyncio
async def test_disconnect_nonexistent_ws_no_error():
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await disconnect("sess-1", ws2)  # ws2는 등록된 적 없음, 예외 없어야 함
    assert ws1 in _connections["sess-1"]


# ── 전체 발송 ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_broadcasts_to_all():
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await connect("sess-1", ws2, None)  # 교수
    payload = {"event": "question.created", "data": {}, "ts": "2026-01-01T00:00:00Z"}

    await publish("sess-1", payload)

    ws1.send_text.assert_awaited_once()
    ws2.send_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_publish_session_isolation():
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await connect("sess-2", ws2, "anon-2")

    await publish("sess-1", {"event": "test"})

    ws1.send_text.assert_awaited_once()
    ws2.send_text.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_no_connections_no_error():
    await publish("empty-sess", {"event": "test"})  # 예외 없어야 함


# ── only_to 개별 발송 ──────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_only_to_sends_to_target_only():
    ws_target = _make_ws()
    ws_other = _make_ws()
    ws_prof = _make_ws()
    await connect("sess-1", ws_target, "anon-target")
    await connect("sess-1", ws_other, "anon-other")
    await connect("sess-1", ws_prof, None)

    await publish("sess-1", {"event": "question.blocked"}, only_to="anon-target")

    ws_target.send_text.assert_awaited_once()
    ws_other.send_text.assert_not_awaited()
    ws_prof.send_text.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_only_to_no_match_does_not_broadcast():
    """대상이 없을 때 전체 발송되지 않는지 검증"""
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-1")
    await connect("sess-1", ws2, None)

    await publish("sess-1", {"event": "question.blocked"}, only_to="anon-nonexistent")

    ws1.send_text.assert_not_awaited()
    ws2.send_text.assert_not_awaited()


@pytest.mark.asyncio
async def test_publish_only_to_multiple_connections_same_user():
    """같은 anon_id로 여러 연결이 있을 경우 모두 발송"""
    ws1, ws2 = _make_ws(), _make_ws()
    await connect("sess-1", ws1, "anon-dup")
    await connect("sess-1", ws2, "anon-dup")

    await publish("sess-1", {"event": "test"}, only_to="anon-dup")

    ws1.send_text.assert_awaited_once()
    ws2.send_text.assert_awaited_once()


# ── 전송 실패 처리 ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_publish_removes_dead_connection():
    ws_dead = _make_ws(send_raises=True)
    ws_alive = _make_ws()
    await connect("sess-1", ws_dead, "anon-dead")
    await connect("sess-1", ws_alive, "anon-alive")

    await publish("sess-1", {"event": "test"})

    assert ws_dead not in _connections["sess-1"]
    assert ws_alive in _connections["sess-1"]


@pytest.mark.asyncio
async def test_publish_only_to_removes_dead_connection():
    ws_dead = _make_ws(send_raises=True)
    await connect("sess-1", ws_dead, "anon-dead")

    await publish("sess-1", {"event": "test"}, only_to="anon-dead")

    assert ws_dead not in _connections["sess-1"]
