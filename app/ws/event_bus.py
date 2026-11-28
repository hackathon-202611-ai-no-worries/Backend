# Dev B 담당: 이벤트 버스 (FEAT-049)
import json
import asyncio
from typing import Dict
from fastapi import WebSocket

# session_id -> {ws: anon_id | None}
# anon_id가 None인 경우 교수 연결
_connections: Dict[str, Dict[WebSocket, str | None]] = {}


def _get_or_create(session_id: str) -> Dict[WebSocket, str | None]:
    if session_id not in _connections:
        _connections[session_id] = {}
    return _connections[session_id]


async def connect(session_id: str, ws: WebSocket, anon_id: str | None = None):
    _get_or_create(session_id)[ws] = anon_id


async def disconnect(session_id: str, ws: WebSocket):
    conns = _connections.get(session_id, {})
    conns.pop(ws, None)


async def publish(
    session_id: str,
    payload: dict,
    only_to: str | None = None,
    professors_only: bool = False,
):
    """
    only_to: anon_id — question.blocked처럼 특정 학생에게만 보낼 때.
    only_to가 지정된 경우 해당 anon_id의 연결에만 발송하며,
    대상이 없더라도 전체 발송하지 않는다.
    professors_only: job.completed처럼 교수 연결(anon_id 없음)에만 보낼 때.
    """
    conns = _connections.get(session_id, {})
    text = json.dumps(payload, ensure_ascii=False, default=str)
    dead = []

    for ws, aid in list(conns.items()):
        if only_to is not None and aid != only_to:
            continue
        if professors_only and aid is not None:
            continue
        try:
            await ws.send_text(text)
        except Exception:
            dead.append(ws)

    for ws in dead:
        conns.pop(ws, None)
