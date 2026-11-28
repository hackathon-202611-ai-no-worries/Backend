# Dev B 담당: WebSocket 핸들러 (FEAT-049)
import json
import asyncio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.core.security import decode_token
from app.ws.event_bus import connect, disconnect

router = APIRouter()


@router.websocket("/ws/sessions/{session_id}")
async def websocket_endpoint(
    session_id: str,
    ws: WebSocket,
    token: str = Query(...),
):
    try:
        payload = decode_token(token)
    except Exception:
        await ws.close(code=4001)
        return

    await ws.accept()
    await connect(session_id, ws)

    try:
        while True:
            try:
                raw = await asyncio.wait_for(ws.receive_text(), timeout=35.0)
                msg = json.loads(raw)
                # 클라이언트는 ping만 허용
                if msg.get("event") == "ping":
                    await ws.send_text(json.dumps({"event": "pong"}))
            except asyncio.TimeoutError:
                # 30초 핑 없으면 연결 유지용 pong 발송
                await ws.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        await disconnect(session_id, ws)
