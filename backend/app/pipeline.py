"""End-to-end website intelligence pipeline orchestration."""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from backend.app.apify_crawler import ApifyCrawler, ApifyCrawlError
from backend.app.browser import BrowserClient, FetchResult
from backend.app.cleaner import CleanedPage, clean_html
from backend.app.config import Settings
from backend.app.llm import GeminiExtractor, LLMExtractionError, merge_deterministic_signals
from backend.app.schemas import (
    CompanyIntelligenceReport,
    LLMCompanyIntelligence,
    PageScrapeSummary,
    SavedPageContent,
)
from backend.app.scraper import discover_relevant_urls, normalize_domain
from backend.app.storage import load_report, save_report

logger = logging.getLogger(__name__)


async def run_intelligence_pipeline(
    raw_domain: str,
    settings: Settings,
    max_pages_override: Optional[int] = None,
    browser_client: Optional[BrowserClient] = None,
    llm_extractor: Optional[GeminiExtractor] = None,
    apify_crawler: Optional[ApifyCrawler] = None,
    crawler_mode_override: Optional[str] = None,
) -> CompanyIntelligenceReport:
    """Execute the full domain -> (Apify primary / Playwright fallback) -> Gemini -> JSON pipeline."""
    canonical_domain, base_url = normalize_domain(raw_domain)
    max_pages = max_pages_override or settings.max_pages_per_domain
    report_id = f"{canonical_domain.replace('.', '-')}-{uuid.uuid4().hex[:8]}"

    warnings: List[str] = []
    page_summaries: List[PageScrapeSummary] = []
    cleaned_pages: List[CleanedPage] = []

    mode = (crawler_mode_override or settings.crawler_mode or "hybrid").strip().lower()
    has_apify = apify_crawler is not None or bool(settings.apify_api_token.strip())
    crawler_used = "playwright"
    run_playwright = True

    if mode == "hybrid" and has_apify:
        logger.info(
            "Crawler selected: Apify primary (domain=%s, max_pages=%d)",
            canonical_domain,
            max_pages,
        )
        crawler = apify_crawler or ApifyCrawler(
            api_token=settings.apify_api_token,
            actor_id=settings.apify_actor_id,
            timeout_secs=settings.apify_timeout_secs,
            max_chars_per_page=settings.max_chars_per_page,
        )
        try:
            cleaned_pages, page_summaries = await crawler.crawl(base_url, max_pages=max_pages)
            crawler_used = "apify"
            run_playwright = False
        except ApifyCrawlError as exc:
            logger.warning(
                "Apify crawler failed/insufficient for %s (%s); falling back to Playwright",
                canonical_domain,
                exc,
            )
            warnings.append(f"Apify fallback to Playwright: {exc}")
            crawler_used = "apify_fallback_playwright"
    else:
        logger.info(
            "Crawler selected: Playwright-only (domain=%s, mode=%s, apify_configured=%s)",
            canonical_domain,
            mode,
            has_apify,
        )
        if mode == "hybrid" and not has_apify:
            warnings.append(
                "Apify is not configured (APIFY_API_TOKEN missing); using Playwright crawler."
            )

    if run_playwright:
        owns_browser = browser_client is None
        client = browser_client or BrowserClient(timeout_ms=settings.page_timeout_ms)

        try:
            if owns_browser:
                await client.start()

            # 1. Fetch homepage
            home_fetch: FetchResult = await client.fetch_page(base_url)
            if not home_fetch.ok:
                if home_fetch.blocked:
                    warnings.append(f"Homepage blocked: {home_fetch.error}")
                else:
                    warnings.append(f"Homepage fetch issue: {home_fetch.error or 'No HTML returned'}")

                page_summaries.append(
                    PageScrapeSummary(
                        url=home_fetch.final_url,
                        page_type="home",
                        status_code=home_fetch.status_code,
                        error=home_fetch.error,
                        blocked=home_fetch.blocked,
                    )
                )
                report = CompanyIntelligenceReport(
                    report_id=report_id,
                    domain=canonical_domain,
                    normalized_url=base_url,
                    generated_at=datetime.now(timezone.utc),
                    status="failed",
                    crawler_used=crawler_used,
                    pages_scraped=page_summaries,
                    warnings=warnings,
                    intelligence=LLMCompanyIntelligence(
                        confidence_score=0.0,
                        missing_or_uncertain_fields=["all (homepage could not be scraped)"],
                    ),
                )
                save_report(report, settings.reports_dir)
                return report

            home_cleaned = clean_html(
                home_fetch.html,
                home_fetch.final_url,
                max_chars=settings.max_chars_per_page,
            )
            cleaned_pages.append(home_cleaned)
            page_summaries.append(
                PageScrapeSummary(
                    url=home_fetch.final_url,
                    page_type="home",
                    status_code=home_fetch.status_code,
                    title=home_cleaned.title,
                    chars_extracted=len(home_cleaned.clean_text),
                )
            )

            # 2. Discover and fetch relevant subpages
            targets = discover_relevant_urls(
                canonical_domain=canonical_domain,
                base_url=base_url,
                links=home_cleaned.links,
                max_pages=max_pages,
            )

            for target_url, page_type in targets:
                if settings.request_delay_ms > 0:
                    await asyncio.sleep(settings.request_delay_ms / 1000.0)

                res = await client.fetch_page(target_url)
                if not res.ok:
                    msg = f"Skipped {target_url}: {res.error or 'Unavailable'}"
                    logger.info(msg)
                    if res.blocked:
                        warnings.append(msg)
                    page_summaries.append(
                        PageScrapeSummary(
                            url=res.final_url,
                            page_type=page_type,
                            status_code=res.status_code,
                            error=res.error,
                            blocked=res.blocked,
                        )
                    )
                    continue

                cleaned = clean_html(
                    res.html,
                    res.final_url,
                    max_chars=settings.max_chars_per_page,
                )
                cleaned_pages.append(cleaned)
                page_summaries.append(
                    PageScrapeSummary(
                        url=res.final_url,
                        page_type=page_type,
                        status_code=res.status_code,
                        title=cleaned.title,
                        chars_extracted=len(cleaned.clean_text),
                    )
                )
        finally:
            if owns_browser:
                await client.close()

    # 3. Run Gemini extraction (run sync SDK call in threadpool)
    extractor = llm_extractor or GeminiExtractor(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        max_total_chars=settings.max_total_chars,
        timeout_ms=settings.gemini_timeout_ms,
    )

    status = "completed"
    try:
        intelligence = await asyncio.to_thread(extractor.extract, canonical_domain, cleaned_pages)
    except LLMExtractionError as exc:
        logger.warning("LLM extraction fallback for %s: %s", canonical_domain, exc)
        warnings.append(f"AI extraction unavailable: {exc}")
        status = "partial"
        intelligence = merge_deterministic_signals(
            LLMCompanyIntelligence(
                company_name=cleaned_pages[0].title if cleaned_pages else None,
                confidence_score=0.1,
                missing_or_uncertain_fields=["AI extraction failed; only deterministic signals captured"],
            ),
            cleaned_pages,
        )

    saved_content = [
        SavedPageContent(
            url=p.url,
            title=p.title,
            meta_description=p.meta_description,
            clean_text=p.clean_text,
            emails=p.emails,
            linkedin_urls=p.linkedin_urls,
        )
        for p in cleaned_pages
    ]

    report = CompanyIntelligenceReport(
        report_id=report_id,
        domain=canonical_domain,
        normalized_url=base_url,
        generated_at=datetime.now(timezone.utc),
        status=status,
        crawler_used=crawler_used,
        pages_scraped=page_summaries,
        scraped_pages_content=saved_content,
        warnings=warnings,
        intelligence=intelligence,
    )
    save_report(report, settings.reports_dir)
    return report


async def retry_extraction_from_report(
    report_id: str,
    settings: Settings,
    llm_extractor: Optional[GeminiExtractor] = None,
) -> Optional[CompanyIntelligenceReport]:
    """Retry Gemini extraction using a saved report's preserved scraped content without re-crawling."""
    report = load_report(report_id, settings.reports_dir)
    if report is None:
        return None
    if not report.scraped_pages_content:
        raise ValueError(
            f"Report '{report_id}' has no preserved scraped content to retry extraction."
        )

    cleaned_pages = [
        CleanedPage(
            url=p.url,
            title=p.title,
            meta_description=p.meta_description,
            clean_text=p.clean_text,
            emails=p.emails,
            linkedin_urls=p.linkedin_urls,
        )
        for p in report.scraped_pages_content
    ]

    extractor = llm_extractor or GeminiExtractor(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        max_total_chars=settings.max_total_chars,
        timeout_ms=settings.gemini_timeout_ms,
    )

    non_ai_warnings = [w for w in report.warnings if not w.startswith("AI extraction unavailable:")]
    try:
        intelligence = await asyncio.to_thread(extractor.extract, report.domain, cleaned_pages)
        report.status = "completed"
        report.intelligence = intelligence
        report.warnings = non_ai_warnings
    except LLMExtractionError as exc:
        logger.warning("Retry LLM extraction failed for %s: %s", report.domain, exc)
        report.status = "partial"
        report.warnings = non_ai_warnings + [f"AI extraction unavailable: {exc}"]

    report.generated_at = datetime.now(timezone.utc)
    save_report(report, settings.reports_dir)
    return report
