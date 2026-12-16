"""Unit tests for browser bot-block detection and FetchResult helpers."""

from backend.app.browser import FetchResult, detect_bot_blocker


def test_detect_bot_blocker_cloudflare():
    html = "<html><title>Just a moment...</title><body>Checking your browser before accessing</body></html>"
    assert detect_bot_blocker(403, html) is True
    assert detect_bot_blocker(200, html) is True


def test_detect_bot_blocker_normal_page():
    html = "<html><title>Supabase | The Open Source Firebase Alternative</title><body><p>Hello</p></body></html>"
    assert detect_bot_blocker(200, html) is False


def test_fetch_result_ok():
    ok_res = FetchResult(url="https://a.com", final_url="https://a.com", status_code=200, html="<html></html>")
    assert ok_res.ok is True

    err_res = FetchResult(url="https://a.com/404", final_url="https://a.com/404", status_code=404, error="HTTP 404")
    assert err_res.ok is False

    blocked_res = FetchResult(url="https://a.com", final_url="https://a.com", status_code=403, blocked=True)
    assert blocked_res.ok is False


def test_browser_client_works_under_selector_event_loop():
    import asyncio
    import sys
    from backend.app.browser import BrowserClient

    if sys.platform != "win32":
        return

    async def run():
        async with BrowserClient(timeout_ms=10000) as client:
            res = await client.fetch_page("data:text/html,<h1>SelectorLoopOK</h1>")
            assert "SelectorLoopOK" in res.html

    loop = asyncio.SelectorEventLoop()
    try:
        loop.run_until_complete(run())
    finally:
        loop.close()
