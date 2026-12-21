"""G3: live order tracking pushed to the browser with Server-Sent Events.

EventSource cannot set headers, so this one endpoint accepts the token as a query parameter.
"""
import asyncio
import json

from anyio import to_thread
from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.db import SessionLocal
from app.errors import TwiggyError
from app.services.auth import user_for_token
from app.services.orders import track_order

router = APIRouter(prefix="/api", tags=["tracking"])

POLL_SECONDS = 2.0
MAX_STREAM_SECONDS = 30 * 60
FINAL = {"DELIVERED", "CANCELLED"}


def _snapshot(token: str, order_id: str) -> dict:
    with SessionLocal() as session:
        user = user_for_token(session, token)
        if user is None:
            raise TwiggyError("UNAUTHORIZED", "Missing or invalid token.")
        return track_order(session, user, order_id)


@router.get("/orders/{order_id}/events")
async def order_events(order_id: str, token: str = ""):
    first = await to_thread.run_sync(_snapshot, token, order_id)  # raises 401/404 before streaming

    async def stream():
        last_status = None
        snap = first
        waited = 0.0
        while True:
            if snap["status"] != last_status:
                last_status = snap["status"]
                yield f"event: status\ndata: {json.dumps(snap)}\n\n"
            if last_status in FINAL or waited > MAX_STREAM_SECONDS:
                return
            await asyncio.sleep(POLL_SECONDS)
            waited += POLL_SECONDS
            snap = await to_thread.run_sync(_snapshot, token, order_id)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
