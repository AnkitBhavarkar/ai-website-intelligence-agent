"""Playwright browser automation module with timeouts, retries, and bot-block detection."""

import asyncio
import logging
import sys
import threading
from dataclasses import dataclass
from typing import Any, Coroutine, Optional, TypeVar

from playwright.async_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

T = TypeVar("T")

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

BOT_BLOCK_SIGNATURES = (
    "just a moment...",
    "attention required! | cloudflare",
    "cf-browser-verification",
    "verify you are human",
    "checking your browser before accessing",
    "ddos-guard",
    "perimeterx",
    "access to this page has been denied",
)


@dataclass
class FetchResult:
    """Result of fetching a single URL via Playwright."""

    url: str
    final_url: str
    status_code: Optional[int] = None
    html: str = ""
    error: Optional[str] = None
    blocked: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.html) and not self.blocked and (self.status_code is None or self.status_code < 400)


def detect_bot_blocker(status_code: Optional[int], html: str) -> bool:
    """Detect common WAF / bot-protection / CAPTCHA interstitials without bypassing them."""
    if status_code in (403, 429, 503):
        lowered = html.lower()
        if any(sig in lowered for sig in BOT_BLOCK_SIGNATURES) or "captcha" in lowered:
            return True
        if status_code in (403, 429) and len(html.strip()) < 15000:
            return True

    lowered = html[:8000].lower()
    return any(sig in lowered for sig in BOT_BLOCK_SIGNATURES)


class _ProactorThreadRunner:
    """Runs Playwright coroutines on a Windows ProactorEventLoop thread when the main loop is SelectorEventLoop."""

    def __init__(self) -> None:
        self._loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    async def run(self, coro: Coroutine[Any, Any, T]) -> T:
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return await asyncio.wrap_future(future)

    def stop(self) -> None:
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread.is_alive():
            self._thread.join(timeout=2)


class BrowserClient:
    """Async Playwright Chromium wrapper for rendering JS-heavy company websites."""

    def __init__(self, timeout_ms: int = 20000) -> None:
        self.timeout_ms = timeout_ms
        self._playwright = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._runner: Optional[_ProactorThreadRunner] = None

    async def __aenter__(self) -> "BrowserClient":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    def _needs_proactor_thread(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            loop = asyncio.get_running_loop()
            return isinstance(loop, asyncio.SelectorEventLoop)
        except RuntimeError:
            return False

    async def _start_impl(self) -> None:
        if self._browser is not None:
            return
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        self._context = await self._browser.new_context(
            user_agent=DEFAULT_USER_AGENT,
            viewport={"width": 1280, "height": 800},
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        # Abort heavy media/font requests to keep page rendering fast
        await self._context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ("image", "media", "font")
            else route.continue_(),
        )
        logger.debug("Playwright Chromium browser started.")

    async def start(self) -> None:
        if self._browser is not None:
            return
        if self._needs_proactor_thread() and self._runner is None:
            logger.debug("Windows SelectorEventLoop detected; delegating Playwright to Proactor thread.")
            self._runner = _ProactorThreadRunner()
        if self._runner is not None:
            await self._runner.run(self._start_impl())
        else:
            await self._start_impl()

    async def _close_impl(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
        logger.debug("Playwright Chromium browser closed.")

    async def close(self) -> None:
        if self._runner is not None:
            await self._runner.run(self._close_impl())
            self._runner.stop()
            self._runner = None
        else:
            await self._close_impl()

    async def fetch_page(self, url: str) -> FetchResult:
        """Load a URL, wait for JS rendering, and return HTML or structured error."""
        if self._context is None:
            await self.start()
        if self._runner is not None:
            return await self._runner.run(self._fetch_page_impl(url))
        return await self._fetch_page_impl(url)

    async def _fetch_page_impl(self, url: str) -> FetchResult:
        assert self._context is not None
        page = await self._context.new_page()
        page.set_default_timeout(self.timeout_ms)

        try:
            response = None
            try:
                response = await page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
            except PlaywrightTimeoutError:
                logger.warning("networkidle timed out for %s; falling back to domcontentloaded", url)
                try:
                    response = await page.goto(
                        url, wait_until="domcontentloaded", timeout=self.timeout_ms
                    )
                    await page.wait_for_timeout(1500)
                except PlaywrightTimeoutError:
                    return FetchResult(
                        url=url,
                        final_url=page.url or url,
                        error=f"Timeout after {self.timeout_ms}ms",
                    )

            status_code = response.status if response else None
            final_url = page.url or url
            html = await page.content()

            if detect_bot_blocker(status_code, html):
                logger.warning("Bot protection detected on %s (status=%s)", final_url, status_code)
                return FetchResult(
                    url=url,
                    final_url=final_url,
                    status_code=status_code,
                    html="",
                    blocked=True,
                    error=f"Blocked by bot protection or CAPTCHA (HTTP {status_code or 'unknown'})",
                )

            if status_code is not None and status_code >= 400:
                return FetchResult(
                    url=url,
                    final_url=final_url,
                    status_code=status_code,
                    html="",
                    error=f"HTTP {status_code}",
                )

            return FetchResult(
                url=url,
                final_url=final_url,
                status_code=status_code,
                html=html,
            )
        except PlaywrightError as exc:
            logger.error("Playwright error fetching %s: %s", url, exc)
            return FetchResult(url=url, final_url=url, error=str(exc))
        finally:
            await page.close()
