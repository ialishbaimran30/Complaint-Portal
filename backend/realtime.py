"""Shared cookie-authenticated, origin-checked stream of committed DB snapshots."""
import asyncio
from fastapi import HTTPException, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from auth import FRONTEND_ORIGIN, SessionLocal, get_current_user


async def stream_snapshots(websocket, role, snapshot, message_type):
    def load():
        with SessionLocal() as db:
            user = get_current_user(websocket, db)
            if user.role != role:
                raise HTTPException(403, "This role cannot access this stream.")
            return snapshot(db, user)

    if websocket.headers.get("origin") != FRONTEND_ORIGIN:
        await websocket.close(code=1008)
        return
    try:
        payload = await run_in_threadpool(load)
    except HTTPException:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    previous, heartbeat = None, 0
    try:
        while True:
            if payload != previous or heartbeat >= 15:
                await websocket.send_json({"type": message_type, **payload})
                previous, heartbeat = payload, 0
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=1)
            except asyncio.TimeoutError:
                pass
            heartbeat += 1
            payload = await run_in_threadpool(load)
    except HTTPException:
        await websocket.close(code=1008)
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
