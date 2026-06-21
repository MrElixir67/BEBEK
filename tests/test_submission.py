"""Tests for submission store — uses in-memory SQLite (via conftest)."""

import pytest

from engine.api.submission_store import RateLimiter, SubmissionStore
from engine.storage.database import init_db


@pytest.fixture(autouse=True)
async def setup_db():
    await init_db()
    yield


def test_rate_limiter_allows_first_request():
    limiter = RateLimiter(max_requests=10, window_seconds=3600)
    allowed, remaining = limiter.is_allowed("192.168.1.1")
    assert allowed is True
    assert remaining == 10


def test_rate_limiter_tracks_usage():
    limiter = RateLimiter(max_requests=3, window_seconds=3600)
    for _ in range(3):
        limiter.record("192.168.1.1")
    allowed, remaining = limiter.is_allowed("192.168.1.1")
    assert allowed is False
    assert remaining == 0


@pytest.mark.asyncio
async def test_submission_creates_token():
    store = SubmissionStore()
    sub, error = await store.create("https://create-token.site", "192.168.1.1")
    assert sub is not None
    assert len(sub["token"]) == 32
    assert error is None


@pytest.mark.asyncio
async def test_submission_get_by_token():
    store = SubmissionStore()
    sub, _ = await store.create("https://example-token.site", "1.1.1.1")
    found = await store.get(sub["token"])
    assert found is not None
    assert "example-token.site" in found["url"]


@pytest.mark.asyncio
async def test_submission_get_by_url():
    store = SubmissionStore()
    await store.create("https://unique-byurl.site", "1.1.1.1")
    found = await store.get_by_url("https://unique-byurl.site")
    assert found is not None
    assert "unique-byurl.site" in found["url"]


@pytest.mark.asyncio
async def test_submission_stats():
    store = SubmissionStore()
    await store.create("https://stat1.site", "1.1.1.1")
    await store.create("https://stat2.site", "2.2.2.2")
    await store.create("https://stat3.site", "3.3.3.3")
    stats = await store.get_stats()
    assert stats["total"] >= 3
