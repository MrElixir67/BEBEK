"""Webhook subscription API routes.

POST /webhook/subscribe     — Register a webhook subscriber
POST /webhook/unsubscribe   — Remove a webhook subscriber
GET  /webhook/subscribers   — List active subscribers
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from engine.core.reporting.broadcast import (
    get_subscribers,
    register_subscriber,
    remove_subscriber,
)

router = APIRouter(tags=["webhook"])


class SubscribeRequest(BaseModel):
    url: str
    secret: str = ""
    channels: list[str] = []


class UnsubscribeRequest(BaseModel):
    subscriber_id: str


@router.post("/webhook/subscribe")
async def subscribe(req: SubscribeRequest):
    sub_id = register_subscriber(req.url, req.secret, req.channels or None)
    return {"subscriber_id": sub_id, "status": "active"}


@router.post("/webhook/unsubscribe")
async def unsubscribe(req: UnsubscribeRequest):
    ok = remove_subscriber(req.subscriber_id)
    if not ok:
        raise HTTPException(404, "Subscriber not found")
    return {"status": "removed"}


@router.get("/webhook/subscribers")
async def list_subscribers():
    return {"subscribers": get_subscribers()}
