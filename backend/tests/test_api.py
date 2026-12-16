"""Integration tests for FastAPI endpoints and pipeline error handling."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.browser import FetchResult
from backend.app.config import Settings, get_settings
from backend.app.llm import GeminiExtractor
from backend.app.main import app
from backend.app.pipeline import run_intelligence_pipeline
from backend.app.schemas import LLMCompanyIntelligence


def test_health_endpoint(monkeypatch):
    test_settings = Settings(gemini_api_key="fake-key", gemini_model="gemini-3.5-flash-lite")
    app.dependency_overrides[get_settings] = lambda: test_settings
    monkeypatch.setattr("backend.app.main._health_cache", None)
    monkeypatch.setattr(
        "backend.app.main.verify_gemini_connection",
        lambda key, model: (False, "Invalid GEMINI_API_KEY (400 INVALID_ARGUMENT)."),
    )
    try:
        client = TestClient(app)
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["gemini_configured"] is True
        assert body["gemini_connected"] is False
        assert body["model"] == "gemini-3.5-flash-lite"
        assert "apify_configured" in body
        assert "crawler_mode" in body
        assert "Invalid GEMINI_API_KEY" in body["gemini_error"]
        assert "gemini_api_key" not in body
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint_connected(monkeypatch):
    test_settings = Settings(gemini_api_key="fake-valid-key", gemini_model="gemini-3.5-flash-lite")
    app.dependency_overrides[get_settings] = lambda: test_settings
    monkeypatch.setattr("backend.app.main._health_cache", None)
    monkeypatch.setattr(
        "backend.app.main.verify_gemini_connection",
        lambda key, model: (True, None),
    )
    try:
        client = TestClient(app)
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.json()
        assert body["gemini_connected"] is True
        assert body["gemini_error"] is None
        assert body["model"] == "gemini-3.5-flash-lite"
    finally:
        app.dependency_overrides.clear()


def test_analyze_rejects_invalid_domain():
    client = TestClient(app)
    res = client.post("/api/analyze", json={"domain": "not a valid domain"})
    assert res.status_code == 422


def test_reports_list_and_404(tmp_path: Path):
    test_settings = Settings(reports_dir=tmp_path)
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        client = TestClient(app)
        res = client.get("/api/reports")
        assert res.status_code == 200
        assert res.json() == []

        res_404 = client.get("/api/reports/nonexistent-id")
        assert res_404.status_code == 404
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_pipeline_end_to_end_with_mocks(tmp_path: Path):
    settings = Settings(reports_dir=tmp_path, gemini_api_key="fake-key", request_delay_ms=0)

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        side_effect=[
            FetchResult(
                url="https://acme.ai",
                final_url="https://acme.ai",
                status_code=200,
                html=(
                    "<html><head><title>Acme AI</title></head>"
                    "<body><nav><a href='/pricing'>Pricing</a></nav>"
                    "<main><h1>Acme AI</h1><p>Developer QA platform.</p>"
                    "<a href='mailto:hi@acme.ai'>Email</a></main></body></html>"
                ),
            ),
            FetchResult(
                url="https://acme.ai/pricing",
                final_url="https://acme.ai/pricing",
                status_code=200,
                html="<html><body><h1>Pricing</h1><p>Free and Pro $29/mo</p></body></html>",
            ),
        ]
    )

    mock_extractor = GeminiExtractor(api_key="fake-key")
    mock_extractor.extract = MagicMock(
        return_value=LLMCompanyIntelligence(
            company_name="Acme AI",
            company_overview="Developer QA platform.",
            overview_sources=["https://acme.ai"],
            confidence_score=0.92,
        )
    )

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=2,
        browser_client=mock_browser,
        llm_extractor=mock_extractor,
    )

    assert report.status == "completed"
    assert report.domain == "acme.ai"
    assert report.intelligence.company_name == "Acme AI"
    assert len(report.pages_scraped) == 2
    assert report.saved_path is not None
    assert Path(report.saved_path).exists()


def test_csv_export_endpoint(tmp_path: Path):
    from backend.app.schemas import CompanyIntelligenceReport
    from backend.app.storage import save_report

    test_settings = Settings(reports_dir=tmp_path)
    report = CompanyIntelligenceReport(
        report_id="acme-csv-1",
        domain="acme.ai",
        normalized_url="https://acme.ai",
        intelligence=LLMCompanyIntelligence(
            company_name="Acme AI",
            confidence_score=0.8,
        ),
    )
    save_report(report, tmp_path)

    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        client = TestClient(app)
        res = client.get("/api/reports/acme-csv-1/csv")
        assert res.status_code == 200
        assert "text/csv" in res.headers["content-type"]
        assert "acme.ai" in res.text
        assert "Acme AI" in res.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_pipeline_handles_blocked_homepage_gracefully(tmp_path: Path):
    settings = Settings(reports_dir=tmp_path, gemini_api_key="fake-key", request_delay_ms=0)

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        return_value=FetchResult(
            url="https://blocked.example",
            final_url="https://blocked.example",
            status_code=403,
            blocked=True,
            error="Blocked by bot protection or CAPTCHA (HTTP 403)",
        )
    )

    report = await run_intelligence_pipeline(
        raw_domain="blocked.example",
        settings=settings,
        browser_client=mock_browser,
    )

    assert report.status == "failed"
    assert report.pages_scraped[0].blocked is True
    assert report.intelligence.confidence_score == 0.0
    assert Path(report.saved_path).exists()


@pytest.mark.asyncio
async def test_pipeline_returns_partial_report_on_gemini_503(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    settings = Settings(
        reports_dir=tmp_path,
        gemini_api_key="test-key",
        gemini_model="gemini-3.5-flash-lite",
        crawler_mode="playwright",
        request_delay_ms=0,
    )

    mock_browser = MagicMock()
    mock_browser.fetch_page = AsyncMock(
        return_value=FetchResult(
            url="https://acme.ai",
            final_url="https://acme.ai",
            status_code=200,
            html="<html><head><title>Acme AI</title></head><body><a href='mailto:hi@acme.ai'>Email</a><p>QA tools</p></body></html>",
        )
    )

    extractor = GeminiExtractor(api_key="test-key", model="gemini-3.5-flash-lite", max_retries=3)
    extractor._client = MagicMock()
    extractor._client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")

    report = await run_intelligence_pipeline(
        raw_domain="acme.ai",
        settings=settings,
        max_pages_override=1,
        browser_client=mock_browser,
        llm_extractor=extractor,
    )

    assert report.status == "partial"
    assert report.intelligence.company_name == "Acme AI"
    assert [e.value for e in report.intelligence.public_contact_emails] == ["hi@acme.ai"]
    assert any("503" in w for w in report.warnings)
    assert len(report.scraped_pages_content) == 1

    # Now retry extraction using preserved scraped content without crawling again
    from backend.app.pipeline import retry_extraction_from_report

    ok_resp = MagicMock()
    ok_resp.text = LLMCompanyIntelligence(
        company_name="Acme AI",
        company_overview="QA tools for engineers.",
        overview_sources=["https://acme.ai"],
        confidence_score=0.9,
    ).model_dump_json()
    extractor._client.models.generate_content.side_effect = [ok_resp]

    retried = await retry_extraction_from_report(report.report_id, settings, llm_extractor=extractor)
    assert retried is not None
    assert retried.status == "completed"
    assert retried.intelligence.company_overview == "QA tools for engineers."
    assert retried.warnings == []
    # Browser was still only called once (during initial scrape, NOT during retry)
    assert mock_browser.fetch_page.await_count == 1


def test_retry_extraction_endpoint_errors(tmp_path: Path):
    from backend.app.schemas import CompanyIntelligenceReport
    from backend.app.storage import save_report

    test_settings = Settings(reports_dir=tmp_path)
    save_report(
        CompanyIntelligenceReport(
            report_id="no-content-1",
            domain="acme.ai",
            normalized_url="https://acme.ai",
        ),
        tmp_path,
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        client = TestClient(app)
        assert client.post("/api/reports/missing-id/retry-extraction").status_code == 404
        assert client.post("/api/reports/no-content-1/retry-extraction").status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_csv_export_endpoint(tmp_path: Path):
    from backend.app.schemas import CompanyIntelligenceReport
    from backend.app.storage import save_report

    test_settings = Settings(reports_dir=tmp_path)
    report = CompanyIntelligenceReport(
        report_id="acme-csv-1",
        domain="acme.ai",
        normalized_url="https://acme.ai",
        intelligence=LLMCompanyIntelligence(
            company_name="Acme AI",
            confidence_score=0.8,
        ),
    )
    save_report(report, tmp_path)

    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        client = TestClient(app)
        res = client.get("/api/reports/acme-csv-1/csv")
        assert res.status_code == 200
        assert "text/csv" in res.headers["content-type"]
        assert "acme.ai" in res.text
        assert "Acme AI" in res.text
    finally:
        app.dependency_overrides.clear()
