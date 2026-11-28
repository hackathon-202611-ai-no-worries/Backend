# Dev B 담당: 이벤트 버스 (FEAT-049)
import asyncio
from typing import Dict, Set
from fastapi import WebSocket

# session_id -> set of WebSocket connections
_connections: Dict[str, Set[WebSocket]] = {}


def _get_or_create(session_id: str) -> Set[WebSocket]:
    if session_id not in _connections:
        _connections[session_id] = set()
    return _connections[session_id]


async def connect(session_id: str, ws: WebSocket):
    _get_or_create(session_id).add(ws)


async def disconnect(session_id: str, ws: WebSocket):
    conns = _connections.get(session_id, set())
    conns.discard(ws)


async def publish(session_id: str, payload: dict, only_to: str | None = None):
    """
    only_to: anon_id — question.blocked처럼 특정 학생에게만 보낼 때.
    현재 구현은 anon_id 매핑 없이 전체 발송; 필요 시 확장.
    """
    import json
    conns = _connections.get(session_id, set())
    dead = set()
    for ws in list(conns):
        try:
            await ws.send_text(json.dumps(payload, ensure_ascii=False, default=str))
        except Exception:
            dead.add(ws)
    for ws in dead:
        conns.discard(ws)
