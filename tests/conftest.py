"""Pytest configuration — forces SQLite for all tests."""

import os

os.environ.setdefault("BEBEK_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("BEBEK_DATABASE_URL_SYNC", "sqlite:///:memory:")
