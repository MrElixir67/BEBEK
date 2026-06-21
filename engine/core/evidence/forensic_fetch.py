"""Dedicated page fetcher for forensics extraction.

Uses a fresh Playwright context per URL to get JS-rendered HTML.
Falls back to httpx if Playwright is unavailable.

This is SEPARATE from the pipeline's BrowserManager singleton
to avoid event loop conflicts in CLI mode.
"""

import asyncio
import logging

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"


async def fetch_rendered_html(url: str, timeout: int = 15) -> str | None:
    """Fetch JS-rendered HTML using a dedicated Playwright context.

    Opens and closes browser per call — safe for CLI usage
    where event loop may differ from BrowserManager singleton.

    Falls back to httpx if Playwright not installed.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        return await _fetch_httpx(url, timeout)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
            )
            context = await browser.new_context(
                user_agent=USER_AGENT,
                viewport={"width": 1280, "height": 900},
            )
            page = await context.new_page()
            try:
                await page.goto(url, timeout=timeout * 1000, wait_until="networkidle")
                await page.wait_for_timeout(2000)
                content = await page.content()
                return content
            except Exception as e:
                logger.warning(f"Playwright content fetch failed for {url}: {e}")
                return await _fetch_httpx(url, timeout)
            finally:
                await page.close()
                await browser.close()
    except Exception as e:
        logger.warning(f"Playwright launch failed for {url}: {e}")
        return await _fetch_httpx(url, timeout)


async def _fetch_httpx(url: str, timeout: int = 8) -> str | None:
    """Fallback: simple httpx GET (no JS rendering)."""
    try:
        import httpx
        async with httpx.AsyncClient(verify=False, timeout=timeout) as client:
            resp = await client.get(url, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
            if resp.status_code == 200:
                return resp.text
    except Exception as e:
        logger.warning(f"httpx fallback failed for {url}: {e}")
    return None


def fetch_rendered_html_sync(url: str, timeout: int = 30) -> str | None:
    """Sync wrapper for CLI usage (no running event loop)."""
    return asyncio.run(fetch_rendered_html(url, timeout))
