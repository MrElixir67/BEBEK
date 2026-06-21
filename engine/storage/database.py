"""Database session management — async + sync.

Usage:
    from engine.storage.database import async_session, sync_session, init_db, close_db

    async with async_session() as session:
        domain = await session.get(Domain, 1)

    with sync_session() as session:
        domain = session.get(Domain, 1)
"""

import warnings
from collections.abc import AsyncGenerator, Generator

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

from engine.config import Settings
from engine.storage.models import Base

settings = Settings()

warnings.filterwarnings(
    "ignore", message="The garbage collector is trying to clean up non-checked-in connection"
)

_is_sqlite = "sqlite" in settings.database_url

async_engine_kw = {"echo": (settings.env == "development")}
sync_engine_kw = {"echo": (settings.env == "development")}

if not _is_sqlite:
    async_engine_kw.update(pool_pre_ping=True, pool_size=10, max_overflow=20)
    sync_engine_kw.update(pool_pre_ping=True, pool_size=5, max_overflow=10)

async_engine = create_async_engine(settings.database_url, **async_engine_kw)
async_session = async_sessionmaker(
    async_engine, class_=AsyncSession, expire_on_commit=False
)

sync_engine = create_engine(settings.database_url_sync, **sync_engine_kw)
sync_session = sessionmaker(sync_engine, expire_on_commit=False)


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session


def get_sync_session() -> Generator[Session, None, None]:
    with sync_session() as session:
        yield session


async def init_db():
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        def _migrate(sync_conn):
            if _is_sqlite:
                _migrate_sqlite(sync_conn)
            else:
                _migrate_pg(sync_conn)

        await conn.run_sync(_migrate)


def _migrate_sqlite(sync_conn):
    try:
        cols = sync_conn.execute(text("PRAGMA table_info(domains)"))
        col_names = {row[1] for row in cols.fetchall()}
        if "ai_report" not in col_names:
            sync_conn.execute(text("ALTER TABLE domains ADD COLUMN ai_report TEXT"))
        if "forensics" not in col_names:
            sync_conn.execute(text("ALTER TABLE domains ADD COLUMN forensics TEXT"))
    except Exception:
        pass
    try:
        cols = sync_conn.execute(text("PRAGMA table_info(operators)"))
        op_cols = {row[1] for row in cols.fetchall()}
        _add_op_columns(sync_conn, op_cols)
    except Exception:
        pass


def _migrate_pg(sync_conn):
    try:
        cols = sync_conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='domains'"
        ))
        col_names = {row[0] for row in cols.fetchall()}
        if "ai_report" not in col_names:
            sync_conn.execute(text("ALTER TABLE domains ADD COLUMN ai_report TEXT"))
        if "forensics" not in col_names:
            sync_conn.execute(text("ALTER TABLE domains ADD COLUMN forensics TEXT"))
    except Exception:
        pass
    try:
        cols = sync_conn.execute(text(
            "SELECT column_name FROM information_schema.columns WHERE table_name='operators'"
        ))
        op_cols = {row[0] for row in cols.fetchall()}
        _add_op_columns(sync_conn, op_cols)
    except Exception:
        pass


def _add_op_columns(sync_conn, existing_cols):
    for col, dtype in [
        ("shared_banks", "TEXT DEFAULT ''"),
        ("shared_phones", "TEXT DEFAULT ''"),
        ("total_bank_accounts", "INTEGER DEFAULT 0"),
        ("total_phones", "INTEGER DEFAULT 0"),
    ]:
        if col not in existing_cols:
            try:
                sync_conn.execute(text(f"ALTER TABLE operators ADD COLUMN {col} {dtype}"))
            except Exception:
                pass


def init_db_sync(sqlite_path: str | None = None):
    if sqlite_path:
        sync_engine_local = create_engine(f"sqlite:///{sqlite_path}", echo=False)
        Base.metadata.create_all(sync_engine_local)
        _migrate_sync(sync_engine_local)
        sync_engine_local.dispose()
        return
    Base.metadata.create_all(sync_engine)
    _migrate_sync(sync_engine)


def _migrate_sync(engine):
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE domains ADD COLUMN ai_report TEXT"))
            conn.commit()
    except Exception:
        pass
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE domains ADD COLUMN forensics TEXT"))
            conn.commit()
    except Exception:
        pass
    try:
        with engine.connect() as conn:
            conn.execute(
                text("ALTER TABLE operators ADD COLUMN shared_banks TEXT DEFAULT ''")
            )
            conn.execute(
                text("ALTER TABLE operators ADD COLUMN shared_phones TEXT DEFAULT ''")
            )
            conn.execute(
                text("ALTER TABLE operators ADD COLUMN total_bank_accounts INTEGER DEFAULT 0")
            )
            conn.execute(
                text("ALTER TABLE operators ADD COLUMN total_phones INTEGER DEFAULT 0")
            )
            conn.commit()
    except Exception:
        pass


async def check_db_health() -> dict:
    """Check database connection health."""
    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"connected": True, "type": "postgresql" if not _is_sqlite else "sqlite"}
    except Exception:
        try:
            with sync_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return {"connected": True, "type": "sqlite"}
        except Exception as e2:
            return {"connected": False, "error": str(e2)}


async def close_db():
    await async_engine.dispose()
    sync_engine.dispose()
