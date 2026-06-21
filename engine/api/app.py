"""FastAPI application for BEBEK public API."""

import asyncio
import logging
import sys
import warnings
from contextlib import asynccontextmanager

# Playwright needs ProactorEventLoopPolicy on Windows for subprocess
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

warnings.filterwarnings("ignore", message="The garbage collector is trying to clean up non-checked-in connection")
warnings.filterwarnings("ignore", category=ResourceWarning, message=".*unclosed.*")

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from engine.api.routes import (
    domain,
    evidence,
    health,
    report,
    status,
    stream,
    submit,
    webhook,
    ui,
)

logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from engine.storage.database import init_db
    try:
        await init_db()
    except Exception:
        pass
    from engine.core.validation.browser import BrowserManager
    browser = BrowserManager()
    try:
        await browser.prewarm()
    except Exception:
        pass
    yield
    await browser.close()


app = FastAPI(lifespan=lifespan,
    title="BEBEK API",
    description="Basmi Ekosistem Bandar Elektronik Kriminal",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(domain.router, prefix="/api/v1")
app.include_router(webhook.router, prefix="/api/v1")
app.include_router(submit.router, prefix="/api/v1")
app.include_router(status.router, prefix="/api/v1")
app.include_router(evidence.router, prefix="/api/v1")
app.include_router(stream.router, prefix="/api/v1")
app.include_router(report.router, prefix="/api/v1")
app.include_router(health.router)
app.include_router(ui.api, prefix="/api/v1")
app.include_router(ui.html)

# Static files for screenshots / evidence
_static_path = Path(__file__).resolve().parent.parent.parent / "data"
_static_path.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_static_path)), name="static")

@app.get("/health_old")
async def health_old():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/health")
