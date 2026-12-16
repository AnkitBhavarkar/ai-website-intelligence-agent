"""Unit and integration tests for Apify crawler and hybrid Playwright fallback."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.app.apify_crawler import ApifyCrawler, ApifyCrawlError
from backend.app.browser import FetchResult
from backend.app.config import Settings
from backend.app.llm import GeminiExtractor
from backend.app.pipeline import run_intelligence_pipeline
from backend.app.schemas import LLMCompanyIntelligence


def test_apify_actor_input_respects_limit_and_disables_ai_summarization():
    crawler = ApifyCrawler(api_token="apify-test-token")
    payload = crawler._build_actor_input("https://acme.ai", max_pages=6)
    assert payload["maxCrawlPages"] == 6
    assert payload["maxCrawlDepth"] == 1
    assert payload["requestHandlerTimeoutSecs"] == 30
    assert payload["saveMarkdown"] is True
    assert payload["saveHtml"] is False
    # Ensure optional AI summarization is not enabled
    assert "openaiApiKey" not in payload
    assert "htmlTransformer" not in payload


@pytest.mark.asyncio
async def test_apify_crawler_success(monkeypatch):
    sample_items = [
        {
            "url": "https://acme.ai/",
            "markdown": "# Acme AI\nWe build QA automation tools. Contact sales@acme.ai\nhttps://www.linkedin.com/company/acme-ai " + ("x" * 200),
            "metadata": {"title": "Acme AI", "description": "QA automation"},
            "crawl": {"httpStatusCode": 200},
        },
        {
            "url": "https://acme.ai/pricing",
            "markdown": "# Pricing\nFree and Pro $29/mo " + ("y" * 200),
            "metadata": {"title": "Pricing | Acme AI"},
            "crawl": {"httpStatusCode": 200},
        },
        {
            "url": "https://acme.ai/about",
            "markdown": "# About\nFounded in 2024 " + ("z" * 200),
            "metadata": {"title": "About | Acme AI"},
            "crawl": {"httpStatusCode": 200},
        },
    ]

    start_resp = MagicMock(status_code=201)
    start_resp.json.return_value = {
        "data": {"id": "run-123", "defaultDatasetId": "ds-123", "status": "RUNNING"}
    }
    poll_running = MagicMock(status_code=200)
    poll_running.json.return_value = {
        "data": {"id": "run-123", "defaultDatasetId": "ds-123", "status": "RUNNING"}
    }
    poll_done = MagicMock(status_code=200)
    poll_done.json.return_value = {
        "data": {"id": "run-123", "defaultDatasetId": "ds-123", "status": "SUCCEEDED", "statusMessage": "Finished"}
    }
    items_resp = MagicMock(status_code=200)
    items_resp.json.return_value = sample_items

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = start_resp
    mock_client.get.side_effect = [poll_running, poll_done, items_resp]
    monkeypatch.setattr("backend.app.apify_crawler.httpx.AsyncClient", lambda **kw: mock_client)

    crawler = ApifyCrawler(api_token="secret-token", poll_interval_secs=0.0)
    pages, summaries = await crawler.crawl("https://acme.ai", max_pages=3)

    assert len(pages) == 3
    assert len(summaries) == 3
    assert pages[0].title == "Acme AI"
    assert "sales@acme.ai" in pages[0].emails
    assert "https://www.linkedin.com/company/acme-ai" in pages[0].linkedin_urls
    assert summaries[1].page_type == "pricing"


@pytest.mark.asyncio
async def test_apify_crawler_timed_out_run(monkeypatch):
    start_resp = MagicMock(status_code=201)
    start_resp.json.return_value = {
        "data": {"id": "run-timeout", "defaultDatasetId": "ds-1", "status": "RUNNING"}
    }
    poll_timed_out = MagicMock(status_code=200)
    poll_timed_out.json.return_value = {
        "data": {
            "id": "run-timeout",
            "defaultDatasetId": "ds-1",
            "status": "TIMED-OUT",
            "statusMessage": "Crawled 2/76 pages",
        }
    }

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = start_resp
    mock_client.get.return_value = poll_timed_out
    monkeypatch.setattr("backend.app.apify_crawler.httpx.AsyncClient", lambda **kw: mock_client)

    crawler = ApifyCrawler(api_token="secret-token", poll_interval_secs=0.0)
    with pytest.raises(ApifyCrawlError, match="TIMED-OUT"):
        await crawler.crawl("https://supabase.com", max_pages=6)


@pytest.mark.asyncio
async def test_apify_crawler_failed_run(monkeypatch):
    start_resp = MagicMock(status_code=201)
    start_resp.json.return_value = {
        "data": {"id": "run-fail", "defaultDatasetId": "ds-2", "status": "RUNNING"}
    }
    poll_failed = MagicMock(status_code=200)
    poll_failed.json.return_value = {
        "data": {"id": "run-fail", "defaultDatasetId": "ds-2", "status": "FAILED", "statusMessage": "Actor crashed"}
    }

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = start_resp
    mock_client.get.return_value = poll_failed
    monkeypatch.setattr("backend.app.apify_crawler.httpx.AsyncClient", lambda **kw: mock_client)

    crawler = ApifyCrawler(api_token="secret-token", poll_interval_secs=0.0)
    with pytest.raises(ApifyCrawlError, match="FAILED"):
        await crawler.crawl("https://acme.ai", max_pages=3)


@pytest.mark.asyncio
async def test_apify_crawler_http_error_does_not_leak_token(monkeypatch):
    secret = "apify_api_SUPERSECRET123"
    mock_response = MagicMock()
    mock_response.status_code = 401

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.return_value = mock_response
    monkeypatch.setattr("backend.app.apify_crawler.httpx.AsyncClient", lambda **kw: mock_client)

    crawler = ApifyCrawler(api_token=secret)
    with pytest.raises(ApifyCrawlError, match="HTTP 401") as exc_info:
        await crawler.crawl("https://acme.ai", max_pages=3)
    assert secret not in str(exc_info.value)


@pytest.mark.asyncio
async def test_apify_crawler_timeout(monkeypatch):
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post.side_effect = httpx.ReadTimeout("timed out")
    monkeypatch.setattr("backend.app.apify_crawler.httpx.AsyncClient", lambda **kw: mock_client)

    crawler = ApifyCrawler(api_token="secret-token", timeout_secs=10)
    with pytest.raises(ApifyCrawlError, match="timed out"):
        await crawler.crawl("https://acme.ai", max_pages=3)


@pytest.mark.asyncio
async def test_hybrid_pipeline_uses_apify_primary_without_playwright(tmp_path: Path):
    settings = Settings(
        reports_dir=tmp_path,
        gemini_api_key="fake-key",
        gemini_model="gemini-2.5-flash",
        apify_api_token="fake-apify-token",
        crawler_mode="hybrid",
        request_delay_ms=0,
    )

    mock_apify = MagicMock()
    from backend.app.cleaner import CleanedPage
    from backend.app.schemas import PageScrapeSummary

    mock_apify.crawl = AsyncMock(
        return_value=(
            [CleanedPage(url="https://acme.ai", title="Acme", clean_text="Acme builds AI tools " + ("a" * 220))],
            [PageScrapeSummary(url="https://acme.ai", page_type="home", status_code=200, chars_extracted=240)],
        )
    )

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock()

    mock_extractor = GeminiExtractor(api_key="fake-key", model="gemini-2.5-flash")
    mock_extractor.extract = MagicMock(
        return_value=LLMCompanyIntelligence(company_name="Acme AI", confidence_score=0.9)
    )

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=3,
        browser_client=mock_browser,
        llm_extractor=mock_extractor,
        apify_crawler=mock_apify,
    )

    assert report.status == "completed"
    assert report.crawler_used == "apify"
    mock_apify.crawl.assert_awaited_once_with("https://acme.ai", max_pages=3)
    mock_browser.fetch_page.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_pipeline_falls_back_to_playwright_on_apify_failure(tmp_path: Path):
    settings = Settings(
        reports_dir=tmp_path,
        gemini_api_key="fake-key",
        gemini_model="gemini-2.5-flash",
        apify_api_token="fake-apify-token",
        crawler_mode="hybrid",
        request_delay_ms=0,
    )

    mock_apify = MagicMock()
    mock_apify.crawl = AsyncMock(side_effect=ApifyCrawlError("Apify crawl timed out after 60s"))

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        return_value=FetchResult(
            url="https://acme.ai",
            final_url="https://acme.ai",
            status_code=200,
            html="<html><head><title>Acme AI</title></head><body><p>Fallback content</p></body></html>",
        )
    )

    mock_extractor = GeminiExtractor(api_key="fake-key", model="gemini-2.5-flash")
    mock_extractor.extract = MagicMock(
        return_value=LLMCompanyIntelligence(company_name="Acme AI", confidence_score=0.85)
    )

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=1,
        browser_client=mock_browser,
        llm_extractor=mock_extractor,
        apify_crawler=mock_apify,
    )

    assert report.status == "completed"
    assert report.crawler_used == "apify_fallback_playwright"
    assert any("Apify fallback to Playwright" in w for w in report.warnings)
    mock_browser.fetch_page.assert_awaited_once()


@pytest.mark.asyncio
async def test_playwright_only_mode_skips_apify(tmp_path: Path):
    settings = Settings(
        reports_dir=tmp_path,
        gemini_api_key="fake-key",
        gemini_model="gemini-2.5-flash",
        apify_api_token="fake-apify-token",
        crawler_mode="playwright",
        request_delay_ms=0,
    )

    mock_apify = MagicMock()
    mock_apify.crawl = AsyncMock()

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        return_value=FetchResult(
            url="https://acme.ai",
            final_url="https://acme.ai",
            status_code=200,
            html="<html><head><title>Acme AI</title></head><body><p>Playwright only</p></body></html>",
        )
    )

    mock_extractor = GeminiExtractor(api_key="fake-key", model="gemini-2.5-flash")
    mock_extractor.extract = MagicMock(
        return_value=LLMCompanyIntelligence(company_name="Acme AI", confidence_score=0.88)
    )

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=1,
        browser_client=mock_browser,
        llm_extractor=mock_extractor,
        apify_crawler=mock_apify,
    )

    assert report.status == "completed"
    assert report.crawler_used == "playwright"
    mock_apify.crawl.assert_not_called()
    mock_browser.fetch_page.assert_awaited_once()


@pytest.mark.asyncio
async def test_missing_apify_token_uses_playwright_with_warning(tmp_path: Path):
    settings = Settings(
        reports_dir=tmp_path,
        gemini_api_key="fake-key",
        gemini_model="gemini-2.5-flash",
        apify_api_token="",
        crawler_mode="hybrid",
        request_delay_ms=0,
    )

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        return_value=FetchResult(
            url="https://acme.ai",
            final_url="https://acme.ai",
            status_code=200,
            html="<html><head><title>Acme AI</title></head><body><p>Hello world</p></body></html>",
        )
    )

    mock_extractor = GeminiExtractor(api_key="fake-key", model="gemini-2.5-flash")
    mock_extractor.extract = MagicMock(
        return_value=LLMCompanyIntelligence(company_name="Acme AI", confidence_score=0.8)
    )

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=1,
        browser_client=mock_browser,
        llm_extractor=mock_extractor,
    )

    assert report.status == "completed"
    assert report.crawler_used == "playwright"
    assert any("Apify is not configured" in w for w in report.warnings)
