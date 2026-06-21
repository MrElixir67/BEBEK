"""Health check endpoint — DB, Redis, queue, workers."""

from fastapi import APIRouter

from engine.core.queue import check_redis_health, get_queue_stats
from engine.storage.database import check_db_health

router = APIRouter()


@router.get("/health")
async def health():
    db = await check_db_health()
    redis = check_redis_health()
    queue = get_queue_stats()

    all_ok = db.get("connected") and redis.get("connected")

    return {
        "status": "ok" if all_ok else "degraded",
        "version": "0.1.0",
        "name": "BEBEK",
        "database": db,
        "redis": redis,
        "queue": queue,
    }
