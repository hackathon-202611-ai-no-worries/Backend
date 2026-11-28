# Dev B 담당: WebSocket 핸들러 (FEAT-049)
import json
import asyncio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.core.security import decode_token
from app.core.firebase import get_db
from app.ws.event_bus import connect, disconnect

router = APIRouter()


@router.websocket("/ws/sessions/{session_id}")
async def websocket_endpoint(
    session_id: str,
    ws: WebSocket,
    token: str = Query(...),
):
    # JWT 검증
    try:
        payload = decode_token(token)
    except Exception:
        await ws.close(code=4001)
        return

    role = payload.get("role")
    anon_id: str | None = None

    if role == "ANON":
        # 학생: JWT의 session_id와 경로의 session_id 일치 여부 검증
        if payload.get("session_id") != session_id:
            await ws.close(code=4003)
            return
        anon_id = payload.get("sub")

    elif role == "PROFESSOR":
        # 교수: 해당 세션의 소유 교수인지 검증
        db = get_db()
        try:
            doc = await db.collection("sessions").document(session_id).get()
            if not doc.exists or doc.to_dict().get("professor_id") != payload.get("sub"):
                await ws.close(code=4003)
                return
        except Exception:
            await ws.close(code=4003)
            return
    else:
        await ws.close(code=4001)
        return

    await ws.accept()
    await connect(session_id, ws, anon_id)

    try:
        while True:
            try:
                raw = await asyncio.wait_for(ws.receive_text(), timeout=35.0)
                msg = json.loads(raw)
                if msg.get("event") == "ping":
                    await ws.send_text(json.dumps({"event": "pong"}))
            except asyncio.TimeoutError:
                # 35초 내 메시지 없으면 pong 발송으로 연결 유지
                await ws.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        await disconnect(session_id, ws)
