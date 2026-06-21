"""Playwright browser manager — singleton, semaphore, cache.

Usage:
    browser = BrowserManager()
    jpeg_bytes = await browser.screenshot("https://example.com")
    await browser.close()
"""

import asyncio
import logging
import sys
from datetime import date

# Windows event loop fix: Playwright needs ProactorEventLoop for subprocess
if sys.platform == "win32":
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except (ValueError, RuntimeError, NotImplementedError):
        pass

logger = logging.getLogger(__name__)

SCREENSHOT_CACHE_TTL_HOURS = 24
MAX_CONCURRENT_PAGES = 2
SCREENSHOT_CONFIG = {
    "viewport": {"width": 1280, "height": 900},
    "full_page": False,
    "type": "jpeg",
    "quality": 75,
}


class BrowserManager:
    """Persistent headless Chromium with concurrent page semaphore."""

    _instance: "BrowserManager | None" = None
    _browser = None
    _playwright_obj = None
    _lock = asyncio.Lock()
    _page_semaphore = asyncio.Semaphore(MAX_CONCURRENT_PAGES)
    _screenshot_cache: dict[str, tuple[date, bytes]] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def _ensure_browser(self):
        """Lazy import playwright, launch browser if needed."""
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        async with self._lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
            from playwright.async_api import async_playwright
            self._playwright_obj = await async_playwright().start()
            self._browser = await self._playwright_obj.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                ],
            )
            logger.info("Playwright browser launched")
            return self._browser

    async def prewarm(self) -> None:
        """Pre-warm browser at server startup — cold start ~3s."""
        try:
            await self._ensure_browser()
            logger.info("Playwright browser pre-warmed")
        except Exception as e:
            logger.warning(f"Playwright pre-warm failed: {e}")

    async def screenshot(self, url: str, timeout: int = 10000) -> bytes | None:
        """Take above-the-fold screenshot, return JPEG bytes.

        Caches based on domain + date (24h TTL).
        Max 3 concurrent pages via semaphore.
        Retries once on timeout with longer timeout.
        """
        today = date.today()
        cached = self._screenshot_cache.get(url)
        if cached and cached[0] == today:
            logger.debug(f"Screenshot cache hit for {url}")
            return cached[1]

        async with self._page_semaphore:
            for attempt in range(2):
                try:
                    browser = await self._ensure_browser()
                    page = await browser.new_page(
                        viewport=SCREENSHOT_CONFIG["viewport"]
                    )
                    try:
                        page_timeout = timeout * (attempt + 1)
                        await page.goto(url, timeout=page_timeout, wait_until="domcontentloaded")
                        await page.wait_for_timeout(500)
                        jpeg_bytes = await page.screenshot(
                            full_page=SCREENSHOT_CONFIG["full_page"],
                            type=SCREENSHOT_CONFIG["type"],
                            quality=SCREENSHOT_CONFIG["quality"],
                        )
                    finally:
                        await page.close()

                    self._screenshot_cache[url] = (today, jpeg_bytes)
                    return jpeg_bytes

                except Exception as e:
                    if attempt == 0:
                        logger.warning(f"Screenshot attempt 1 failed for {url}, retrying: {e}")
                        await asyncio.sleep(2)
                    else:
                        logger.warning(f"Screenshot failed for {url}: {e}")
                        return None
            return None

    async def get_content(self, url: str, timeout: int = 15000) -> str | None:
        """Fetch rendered HTML via Playwright (handles JS-rendered sites).

        Returns page HTML content, or None on failure.
        """
        async with self._page_semaphore:
            try:
                browser = await self._ensure_browser()
                page = await browser.new_page(
                    viewport=SCREENSHOT_CONFIG["viewport"]
                )
                try:
                    await page.goto(url, timeout=timeout, wait_until="domcontentloaded")
                    await page.wait_for_timeout(1500)
                    content = await page.content()
                finally:
                    await page.close()
                return content
            except Exception as e:
                logger.warning(f"Content fetch failed for {url}: {e}")
                return None

    async def close(self):
        """Clean shutdown — close browser and playwright."""
        async with self._lock:
            if self._browser:
                try:
                    await self._browser.close()
                except Exception:
                    pass
                self._browser = None
            if self._playwright_obj:
                try:
                    await self._playwright_obj.stop()
                except Exception:
                    pass
                self._playwright_obj = None
            self._screenshot_cache.clear()
            logger.info("Playwright browser closed")

    async def get_html_forensics(self, url: str) -> str | None:
        """Get rendered HTML specifically for forensics extraction.

        Uses Playwright for JS rendering if available, falls back to httpx.
        """
        try:
            import playwright.async_api
        except ImportError:
            pass
        else:
            try:
                return await self.get_content(url, timeout=15000)
            except Exception:
                pass
        try:
            import httpx
            async with httpx.AsyncClient(verify=False, timeout=10) as client:
                resp = await client.get(url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                }, follow_redirects=True)
                if resp.status_code == 200:
                    return resp.text
        except Exception:
            pass
        return None
