"""FastAPI application for the AI Website Intelligence Agent."""

import asyncio
import hashlib
import logging
import time
from contextlib import asynccontextmanager
from typing import List, Optional, Tuple

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from backend.app.config import Settings, get_settings
from backend.app.llm import verify_gemini_connection
from backend.app.logging_config import setup_logging
from backend.app.pipeline import retry_extraction_from_report, run_intelligence_pipeline
from backend.app.schemas import (
    AnalyzeRequest,
    CompanyIntelligenceReport,
    ReportListItem,
)
from backend.app.scraper import normalize_domain
from backend.app.storage import list_reports, load_report, report_to_csv

logger = logging.getLogger(__name__)

_concurrency_semaphore: asyncio.Semaphore | None = None
_health_cache: Optional[Tuple[str, float, bool, Optional[str]]] = None
_HEALTH_CACHE_TTL_SEC = 30.0


def get_semaphore(settings: Settings) -> asyncio.Semaphore:
    global _concurrency_semaphore
    if _concurrency_semaphore is None:
        _concurrency_semaphore = asyncio.Semaphore(settings.max_concurrent_analyses)
    return _concurrency_semaphore


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    logger.info("AI Website Intelligence Agent backend starting (model=%s)", settings.gemini_model)
    yield
    logger.info("AI Website Intelligence Agent backend shutting down")


app = FastAPI(
    title="AI Website Intelligence Agent",
    description="Automated company intelligence extraction using Playwright, BeautifulSoup, and Gemini.",
    version="1.0.0",
    lifespan=lifespan,
)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health_check(settings: Settings = Depends(get_settings)):
    """Health check endpoint that verifies Gemini connectivity without exposing secrets."""
    global _health_cache
    configured = bool(settings.gemini_api_key.strip())
    model_name = settings.gemini_model.strip()

    cache_key = hashlib.sha256(f"{settings.gemini_api_key}:{model_name}".encode()).hexdigest()
    now = time.monotonic()

    if _health_cache and _health_cache[0] == cache_key and (now - _health_cache[1]) < _HEALTH_CACHE_TTL_SEC:
        connected, error = _health_cache[2], _health_cache[3]
    else:
        connected, error = await asyncio.to_thread(
            verify_gemini_connection, settings.gemini_api_key, model_name
        )
        _health_cache = (cache_key, now, connected, error)

    return {
        "status": "ok",
        "gemini_configured": configured,
        "gemini_connected": connected,
        "gemini_error": error,
        "model": model_name or None,
        "apify_configured": bool(settings.apify_api_token.strip()),
        "crawler_mode": settings.crawler_mode,
    }


@app.post("/api/analyze", response_model=CompanyIntelligenceReport)
async def analyze_domain(
    payload: AnalyzeRequest,
    settings: Settings = Depends(get_settings),
):
    """Scrape a company domain and return a structured intelligence report."""
    try:
        normalize_domain(payload.domain)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    semaphore = get_semaphore(settings)
    if semaphore.locked():
        logger.info("Concurrency limit reached; queueing request for %s", payload.domain)

    async with semaphore:
        try:
            report = await run_intelligence_pipeline(
                raw_domain=payload.domain,
                settings=settings,
                max_pages_override=payload.max_pages,
                crawler_mode_override=payload.crawler_mode,
            )
            return report
        except Exception as exc:
            logger.exception("Unhandled error analyzing %s", payload.domain)
            detail_msg = str(exc).strip() or repr(exc)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Analysis failed unexpectedly: {detail_msg}",
            ) from exc


@app.get("/api/reports", response_model=List[ReportListItem])
async def get_reports(limit: int = 50, settings: Settings = Depends(get_settings)):
    """List previously generated company intelligence reports."""
    return list_reports(settings.reports_dir, limit=min(max(limit, 1), 100))


@app.get("/api/reports/{report_id}", response_model=CompanyIntelligenceReport)
async def get_report_by_id(report_id: str, settings: Settings = Depends(get_settings)):
    """Retrieve a full saved company intelligence report by ID."""
    report = load_report(report_id, settings.reports_dir)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return report


@app.get("/api/reports/{report_id}/csv", response_class=PlainTextResponse)
async def get_report_csv(report_id: str, settings: Settings = Depends(get_settings)):
    """Download a saved company intelligence report as CSV."""
    report = load_report(report_id, settings.reports_dir)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return PlainTextResponse(
        content=report_to_csv(report),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{report.domain}-intelligence.csv"'},
    )


@app.post("/api/reports/{report_id}/retry-extraction", response_model=CompanyIntelligenceReport)
async def retry_report_extraction(report_id: str, settings: Settings = Depends(get_settings)):
    """Retry Gemini extraction for an existing report using its preserved scraped content."""
    try:
        report = await retry_extraction_from_report(report_id, settings)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")
    return report
