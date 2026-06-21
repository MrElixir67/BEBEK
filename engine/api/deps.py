"""API dependencies."""

from engine.storage.database import get_async_session as get_db

__all__ = ["get_db"]
