"""SSE (Server-Sent Events) endpoint for real-time frontend updates."""

import asyncio
import json

from fastapi import APIRouter
from sqlalchemy import func, select

from engine.storage.database import async_session
from engine.storage.models import Domain

router = APIRouter(tags=["stream"])


@router.get("/stream")
async def stream_events():
    """SSE endpoint — pushes stats + recent domains every 3 seconds."""

    async def event_generator():
        while True:
            async with async_session() as session:
                total = await session.scalar(select(func.count(Domain.id)))
                gambling = await session.scalar(
                    select(func.count(Domain.id)).where(Domain.status == "gambling")
                )
                not_gambling = await session.scalar(
                    select(func.count(Domain.id)).where(Domain.status == "not_gambling")
                )
                pending = (total or 0) - (gambling or 0) - (not_gambling or 0)

                # Recent 5 domains
                rows = (await session.execute(
                    select(Domain).order_by(Domain.processed_at.desc().nullslast()).limit(5)
                )).scalars().all()

                recent = [{
                    "id": d.id,
                    "url": d.url,
                    "status": d.status,
                    "confidence_score": d.confidence_score,
                } for d in rows]

                data = json.dumps({
                    "stats": {
                        "total": total or 0,
                        "gambling": gambling or 0,
                        "not_gambling": not_gambling or 0,
                        "pending": pending if pending > 0 else 0,
                    },
                    "recent": recent,
                }, default=str)
                yield f"data: {data}\n\n"
            await asyncio.sleep(3)

    from fastapi.responses import StreamingResponse
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
