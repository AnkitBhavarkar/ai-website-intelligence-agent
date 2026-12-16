"""Apify Website Content Crawler integration using asynchronous actor runs, polling, and dataset retrieval."""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from backend.app.cleaner import EMAIL_REGEX, LINKEDIN_REGEX, CleanedPage, smart_truncate_text
from backend.app.schemas import PageScrapeSummary
from backend.app.scraper import classify_page_type

logger = logging.getLogger(__name__)

APIFY_API_BASE = "https://api.apify.com/v2"
MIN_SUFFICIENT_TOTAL_CHARS = 200
POLL_INTERVAL_SECS = 2.0
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"}


class ApifyCrawlError(Exception):
    """Raised when the Apify Website Content Crawler fails, times out, or returns insufficient data."""


class ApifyCrawler:
    """Async client for Apify Website Content Crawler (apify~website-content-crawler)."""

    def __init__(
        self,
        api_token: str,
        actor_id: str = "apify~website-content-crawler",
        timeout_secs: int = 120,
        max_chars_per_page: int = 20000,
        poll_interval_secs: float = POLL_INTERVAL_SECS,
    ) -> None:
        self.api_token = (api_token or "").strip()
        self.actor_id = actor_id.strip() or "apify~website-content-crawler"
        self.timeout_secs = timeout_secs
        self.max_chars_per_page = max_chars_per_page
        self.poll_interval_secs = poll_interval_secs

    def _build_actor_input(self, base_url: str, max_pages: int) -> Dict[str, Any]:
        """Build actor input respecting max_pages and keeping AI summarization disabled."""
        return {
            "startUrls": [{"url": base_url}],
            "maxCrawlPages": max_pages,
            "maxCrawlDepth": 1,
            "crawlerType": "playwright:adaptive",
            "maxConcurrency": 4,
            "requestHandlerTimeoutSecs": 30,
            "saveMarkdown": True,
            "saveHtml": False,
            "removeCookieWarnings": True,
            "useSitemaps": False,
            "excludeUrlGlobs": [
                {"glob": "**/blog/**"},
                {"glob": "**/docs/**"},
                {"glob": "**/privacy*"},
                {"glob": "**/terms*"},
                {"glob": "**/legal/**"},
                {"glob": "**/careers/**"},
                {"glob": "**/*.pdf"},
            ],
        }

    def _parse_dataset_items(
        self, items: List[Dict[str, Any]], max_pages: int
    ) -> Tuple[List[CleanedPage], List[PageScrapeSummary]]:
        """Convert Apify dataset items into CleanedPage and PageScrapeSummary lists."""
        cleaned_pages: List[CleanedPage] = []
        summaries: List[PageScrapeSummary] = []

        for item in items[:max_pages]:
            url = str(item.get("url") or "").strip()
            if not url:
                continue

            metadata = item.get("metadata") or {}
            crawl_info = item.get("crawl") or {}
            title = metadata.get("title") or None
            meta_desc = metadata.get("description") or None
            status_code = crawl_info.get("httpStatusCode")

            raw_text = str(item.get("markdown") or item.get("text") or "").strip()
            if self.max_chars_per_page > 0 and len(raw_text) > self.max_chars_per_page:
                raw_text = smart_truncate_text(raw_text, self.max_chars_per_page)

            emails = sorted(
                {
                    m.lower()
                    for m in EMAIL_REGEX.findall(raw_text)
                    if not m.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif"))
                }
            )
            linkedin_urls = sorted({m.rstrip("/") for m in LINKEDIN_REGEX.findall(raw_text)})
            page_type = classify_page_type(url, title or "")

            cleaned_pages.append(
                CleanedPage(
                    url=url,
                    title=title,
                    meta_description=meta_desc,
                    clean_text=raw_text,
                    emails=emails,
                    linkedin_urls=linkedin_urls,
                )
            )
            summaries.append(
                PageScrapeSummary(
                    url=url,
                    page_type=page_type,
                    status_code=status_code if isinstance(status_code, int) else 200,
                    title=title,
                    chars_extracted=len(raw_text),
                )
            )

        return cleaned_pages, summaries

    def _raise_for_http_error(self, response: httpx.Response, base_url: str, stage: str) -> None:
        err_detail = ""
        try:
            err_json = response.json().get("error", {})
            err_type = err_json.get("type") or ""
            err_msg = err_json.get("message") or ""
            err_detail = f" ({err_type}: {err_msg})".strip() if (err_type or err_msg) else ""
        except Exception:
            err_detail = ""
        logger.warning(
            "Apify API returned HTTP %d during %s for %s%s (token_len=%d, prefix_ok=%s)",
            response.status_code,
            stage,
            base_url,
            err_detail,
            len(self.api_token),
            self.api_token.startswith("apify_api_"),
        )
        raise ApifyCrawlError(f"Apify API error (HTTP {response.status_code}){err_detail}")

    async def crawl(
        self, base_url: str, max_pages: int = 6
    ) -> Tuple[List[CleanedPage], List[PageScrapeSummary]]:
        """Start an async Apify actor run, poll until completion, and retrieve dataset items."""
        if not self.api_token:
            raise ApifyCrawlError("APIFY_API_TOKEN is not configured.")

        start_endpoint = f"{APIFY_API_BASE}/acts/{self.actor_id}/runs"
        payload = self._build_actor_input(base_url, max_pages)
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }
        start_params = {"timeout": str(self.timeout_secs)}

        logger.info(
            "Starting async Apify run (actor=%s, url=%s, max_pages=%d, timeout=%ds)",
            self.actor_id,
            base_url,
            max_pages,
            self.timeout_secs,
        )

        started_at = time.monotonic()

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                # 1. Start actor run asynchronously
                start_resp = await client.post(
                    start_endpoint,
                    params=start_params,
                    json=payload,
                    headers=headers,
                )
                if start_resp.status_code >= 400:
                    self._raise_for_http_error(start_resp, base_url, stage="start_run")

                run_data = start_resp.json().get("data") or {}
                run_id = run_data.get("id")
                dataset_id = run_data.get("defaultDatasetId")
                if not run_id or not dataset_id:
                    raise ApifyCrawlError("Apify did not return a valid run ID or dataset ID.")

                logger.info("Apify run started (run_id=%s, url=%s)", run_id, base_url)

                # 2. Poll run status until terminal state or local deadline
                deadline = started_at + float(self.timeout_secs + 15)
                status = str(run_data.get("status") or "RUNNING")
                status_msg = str(run_data.get("statusMessage") or "")

                while status not in TERMINAL_STATUSES:
                    if time.monotonic() >= deadline:
                        elapsed = round(time.monotonic() - started_at, 1)
                        logger.warning(
                            "Apify polling deadline exceeded (run_id=%s, status=%s, duration=%.1fs)",
                            run_id,
                            status,
                            elapsed,
                        )
                        raise ApifyCrawlError(
                            f"Apify run {run_id} timed out after {elapsed}s (last status: {status})"
                        )

                    await asyncio.sleep(self.poll_interval_secs)
                    poll_resp = await client.get(
                        f"{APIFY_API_BASE}/actor-runs/{run_id}",
                        headers={"Authorization": f"Bearer {self.api_token}"},
                    )
                    if poll_resp.status_code >= 400:
                        self._raise_for_http_error(poll_resp, base_url, stage="poll_run")

                    poll_data = poll_resp.json().get("data") or {}
                    status = str(poll_data.get("status") or status)
                    status_msg = str(poll_data.get("statusMessage") or "")
                    dataset_id = poll_data.get("defaultDatasetId") or dataset_id

                elapsed = round(time.monotonic() - started_at, 1)
                logger.info(
                    "Apify run finished (run_id=%s, status=%s, duration=%.1fs, detail=%s)",
                    run_id,
                    status,
                    elapsed,
                    status_msg or "N/A",
                )

                if status != "SUCCEEDED":
                    raise ApifyCrawlError(
                        f"Apify run {run_id} ended with status {status} after {elapsed}s"
                        + (f": {status_msg}" if status_msg else "")
                    )

                # 3. Retrieve dataset items
                items_resp = await client.get(
                    f"{APIFY_API_BASE}/datasets/{dataset_id}/items",
                    params={"clean": "true", "limit": str(max_pages)},
                    headers={"Authorization": f"Bearer {self.api_token}"},
                )
                if items_resp.status_code >= 400:
                    self._raise_for_http_error(items_resp, base_url, stage="fetch_dataset")

                data = items_resp.json()
        except ApifyCrawlError:
            raise
        except httpx.TimeoutException as exc:
            elapsed = round(time.monotonic() - started_at, 1)
            logger.warning("Apify HTTP request timed out for %s after %.1fs", base_url, elapsed)
            raise ApifyCrawlError(f"Apify request timed out after {elapsed}s") from exc
        except httpx.HTTPError as exc:
            logger.warning("Apify network error for %s: %s", base_url, type(exc).__name__)
            raise ApifyCrawlError(f"Apify request failed: {type(exc).__name__}") from exc

        if not isinstance(data, list):
            raise ApifyCrawlError("Apify returned unexpected dataset format.")

        cleaned_pages, summaries = self._parse_dataset_items(data, max_pages=max_pages)
        total_chars = sum(len(p.clean_text) for p in cleaned_pages)
        if not cleaned_pages or total_chars < MIN_SUFFICIENT_TOTAL_CHARS:
            raise ApifyCrawlError(
                f"Insufficient Apify results (pages={len(cleaned_pages)}, chars={total_chars})"
            )

        logger.info(
            "Apify dataset retrieved (run_id=%s, pages=%d, total_chars=%d, duration=%.1fs)",
            run_id,
            len(cleaned_pages),
            total_chars,
            round(time.monotonic() - started_at, 1),
        )
        return cleaned_pages, summaries
