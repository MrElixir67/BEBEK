"""Custom event loop factory for Windows — forces ProactorEventLoop.

Uvicorn defaults to SelectorEventLoop when --reload is used on Windows,
but Playwright needs ProactorEventLoop for create_subprocess_exec.
"""

import asyncio
import sys


def proactor_loop_factory(use_subprocess: bool = False) -> asyncio.AbstractEventLoop:
    """Always return ProactorEventLoop on Windows, regardless of use_subprocess."""
    if sys.platform == "win32":
        return asyncio.ProactorEventLoop()
    return asyncio.SelectorEventLoop()
