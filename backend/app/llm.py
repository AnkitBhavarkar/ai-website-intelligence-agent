"""Gemini API client for structured, evidence-backed company intelligence extraction."""

import logging
import re
from typing import Dict, List, Optional, Set

import httpx
from google import genai
from google.genai import types
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from backend.app.cleaner import CleanedPage
from backend.app.schemas import LLMCompanyIntelligence, SourcedValue

logger = logging.getLogger(__name__)

MAX_GEMINI_RETRIES = 3
TRANSIENT_STATUS_CODES = (429, 500, 502, 503, 504)
NON_RETRYABLE_STATUS_CODES = (400, 401, 403, 404)
TRANSIENT_KEYWORDS = (
    "503",
    "429",
    "500",
    "502",
    "504",
    "unavailable",
    "resource_exhausted",
    "internal",
    "deadline_exceeded",
    "timed out",
    "timeout",
    "temporarily",
)
NON_RETRYABLE_KEYWORDS = (
    "api_key_invalid",
    "api key not valid",
    "invalid_argument",
    "unauthenticated",
    "permission_denied",
    "not_found",
    "unsupported",
)


class LLMExtractionError(Exception):
    """Raised when Gemini extraction cannot be completed."""


SYSTEM_INSTRUCTION = """You are an AI Website Intelligence Analyst.
Extract structured company intelligence STRICTLY from the provided website pages.

Critical rules:
1. NEVER invent, assume, or recall information from outside the provided page text.
2. If a field is not supported by explicit evidence in the provided text, leave it null or an empty list, and add the field name to `missing_or_uncertain_fields`.
3. Every extracted item MUST cite at least one exact `source_url` from the provided pages where that information appeared.
4. Only include `technology_information` when supported by explicit evidence (e.g., API docs, SDKs, integrations, infrastructure claims, or named tech stack on the site).
5. Set `confidence_score` between 0.0 and 1.0 reflecting how complete and unambiguous the evidence is across the scraped pages.
"""


def build_prompt(domain: str, pages: List[CleanedPage], max_total_chars: int = 48000) -> str:
    """Assemble cleaned page contents into a bounded prompt for Gemini."""
    sections: List[str] = [
        f"Target Company Domain: {domain}",
        "Scraped Website Content (use exact Page URLs as source_urls):\n",
    ]
    used_chars = sum(len(s) for s in sections)

    for idx, page in enumerate(pages, start=1):
        if not page.clean_text:
            continue
        header = (
            f"=== PAGE {idx} ===\n"
            f"URL: {page.url}\n"
            f"Title: {page.title or 'N/A'}\n"
            f"Meta Description: {page.meta_description or 'N/A'}\n"
            f"Extracted Emails: {', '.join(page.emails) if page.emails else 'None'}\n"
            f"Extracted LinkedIn URLs: {', '.join(page.linkedin_urls) if page.linkedin_urls else 'None'}\n"
            f"Content:\n"
        )
        remaining = max_total_chars - used_chars - len(header) - 50
        if remaining <= 200:
            break
        body = page.clean_text[:remaining]
        section = f"{header}{body}\n\n"
        sections.append(section)
        used_chars += len(section)

    return "\n".join(sections)


def merge_deterministic_signals(
    intelligence: LLMCompanyIntelligence, pages: List[CleanedPage]
) -> LLMCompanyIntelligence:
    """Ensure deterministic emails and LinkedIn URLs found by BeautifulSoup are preserved with sources."""
    email_sources: Dict[str, Set[str]] = {}
    for item in intelligence.public_contact_emails:
        email_sources.setdefault(item.value.lower(), set()).update(item.source_urls)
    for page in pages:
        for email in page.emails:
            email_sources.setdefault(email.lower(), set()).add(page.url)

    intelligence.public_contact_emails = [
        SourcedValue(value=email, source_urls=sorted(urls))
        for email, urls in sorted(email_sources.items())
    ]

    li_sources: Dict[str, Set[str]] = {}
    for item in intelligence.linkedin_urls:
        li_sources.setdefault(item.value.rstrip("/"), set()).update(item.source_urls)
    for page in pages:
        for li_url in page.linkedin_urls:
            li_sources.setdefault(li_url.rstrip("/"), set()).add(page.url)

    intelligence.linkedin_urls = [
        SourcedValue(value=url, source_urls=sorted(urls))
        for url, urls in sorted(li_sources.items())
    ]
    intelligence.evidence_completeness_score = compute_evidence_completeness_score(
        intelligence, pages
    )
    return intelligence


def compute_evidence_completeness_score(
    intelligence: LLMCompanyIntelligence, pages: List[CleanedPage]
) -> float:
    """Compute a deterministic evidence/completeness score in [0.0, 1.0].

    Based on scraped source coverage, populated fields with citations, and field validation.
    """
    non_empty_pages = [p for p in pages if p.clean_text.strip()]
    if not non_empty_pages:
        return 0.0

    score = 0.0
    # 1. Source coverage (up to 0.25 across >= 4 distinct scraped pages)
    score += (min(len(non_empty_pages), 4) / 4.0) * 0.25

    # 2. Identity & overview (0.20)
    if intelligence.company_name:
        score += 0.05
    if intelligence.company_overview and intelligence.overview_sources:
        score += 0.15
    elif intelligence.company_overview:
        score += 0.075

    # 3. Commercial & product evidence (0.25)
    if any(p.source_urls for p in intelligence.products_and_services):
        score += 0.10
    if any(i.source_urls for i in intelligence.target_audience_icp):
        score += 0.05
    if intelligence.business_model and intelligence.business_model.source_urls:
        score += 0.05
    if intelligence.pricing_information.source_urls and (
        intelligence.pricing_information.model_summary or intelligence.pricing_information.tiers
    ):
        score += 0.05

    # 4. Contact & leadership evidence (0.15)
    if any(e.source_urls for e in intelligence.public_contact_emails):
        score += 0.05
    if any(m.source_urls for m in intelligence.founders_and_leadership):
        score += 0.05
    if any(l.source_urls for l in intelligence.linkedin_urls):
        score += 0.05

    # 5. Technical evidence & citation ratio (0.15)
    if any(t.source_urls and t.evidence for t in intelligence.technology_information):
        score += 0.10

    cited_items = (
        sum(1 for p in intelligence.products_and_services if p.source_urls)
        + sum(1 for i in intelligence.target_audience_icp if i.source_urls)
        + sum(1 for e in intelligence.public_contact_emails if e.source_urls)
        + sum(1 for m in intelligence.founders_and_leadership if m.source_urls)
        + sum(1 for t in intelligence.technology_information if t.source_urls)
    )
    total_items = (
        len(intelligence.products_and_services)
        + len(intelligence.target_audience_icp)
        + len(intelligence.public_contact_emails)
        + len(intelligence.founders_and_leadership)
        + len(intelligence.technology_information)
    )
    if total_items > 0:
        score += 0.05 * (cited_items / total_items)

    return round(max(0.0, min(1.0, score)), 3)


def _extract_status_code(exc: BaseException) -> Optional[int]:
    """Best-effort extraction of HTTP status code from a Gemini SDK or HTTP exception."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    match = re.search(r"\b(400|401|403|404|429|500|502|503|504)\b", str(exc))
    return int(match.group(1)) if match else None


def is_transient_gemini_error(exc: BaseException) -> bool:
    """Return True only for temporary Gemini/network errors (503, 429, 500, timeouts).

    Never retries invalid API key, auth, or bad-request errors (400/401/403/404).
    """
    if isinstance(exc, (TimeoutError, ConnectionError, httpx.TimeoutException, httpx.ConnectError)):
        return True

    status_code = _extract_status_code(exc)
    if status_code in NON_RETRYABLE_STATUS_CODES:
        return False
    if status_code in TRANSIENT_STATUS_CODES:
        return True

    lowered = str(exc).lower()
    if any(kw in lowered for kw in NON_RETRYABLE_KEYWORDS):
        return False
    return any(kw in lowered for kw in TRANSIENT_KEYWORDS)


class GeminiExtractor:
    """Wrapper around the Google Gemini API with structured output, timeout, and selective retries."""

    def __init__(
        self,
        api_key: str,
        model: str = "",
        max_total_chars: int = 48000,
        timeout_ms: int = 30000,
        max_retries: int = MAX_GEMINI_RETRIES,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.max_total_chars = max_total_chars
        self.timeout_ms = timeout_ms
        self.max_retries = max_retries
        self._client = (
            genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout_ms),
            )
            if self.api_key
            else None
        )

    def _log_retry(self, retry_state: RetryCallState) -> None:
        exc = retry_state.outcome.exception() if retry_state.outcome else None
        status_code = _extract_status_code(exc) if exc else None
        delay = retry_state.next_action.sleep if retry_state.next_action else 0
        logger.warning(
            "Gemini transient error (model=%s, attempt=%d/%d, status=%s); retrying in %.1fs",
            self.model,
            retry_state.attempt_number,
            self.max_retries + 1,
            status_code or (type(exc).__name__ if exc else "unknown"),
            delay,
        )

    def _generate_once(self, prompt: str) -> str:
        assert self._client is not None
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=LLMCompanyIntelligence,
            ),
        )
        if not response.text:
            raise LLMExtractionError("Gemini returned an empty response.")
        return response.text

    def _call_gemini(self, prompt: str) -> str:
        retrying = Retrying(
            retry=retry_if_exception(is_transient_gemini_error),
            stop=stop_after_attempt(self.max_retries + 1),
            wait=wait_exponential_jitter(initial=1.5, max=15.0, jitter=1.5),
            before_sleep=self._log_retry,
            reraise=True,
        )
        return retrying(self._generate_once, prompt)

    def extract(self, domain: str, pages: List[CleanedPage]) -> LLMCompanyIntelligence:
        """Extract and validate structured company intelligence from cleaned pages."""
        if not self._client:
            raise LLMExtractionError("GEMINI_API_KEY is not configured.")
        if not self.model:
            raise LLMExtractionError("GEMINI_MODEL is not configured.")

        non_empty_pages = [p for p in pages if p.clean_text.strip()]
        if not non_empty_pages:
            raise LLMExtractionError("No readable page content available for LLM extraction.")

        prompt = build_prompt(domain, non_empty_pages, max_total_chars=self.max_total_chars)
        try:
            raw_json = self._call_gemini(prompt)
            parsed = LLMCompanyIntelligence.model_validate_json(raw_json)
            return merge_deterministic_signals(parsed, non_empty_pages)
        except LLMExtractionError:
            raise
        except Exception as exc:
            status_code = _extract_status_code(exc)
            logger.error(
                "Gemini extraction failed (domain=%s, model=%s, status=%s): %s",
                domain,
                self.model,
                status_code or type(exc).__name__,
                type(exc).__name__,
            )
            raise LLMExtractionError(
                f"Gemini extraction failed (model={self.model}, status={status_code or type(exc).__name__})"
            ) from exc


def verify_gemini_connection(
    api_key: str, model: str, timeout_ms: int = 15000
) -> tuple[bool, str | None]:
    """Perform a live check against the Gemini API to verify key and model access.

    Returns (connected, error_message). Never includes the API key in error_message.
    """
    key = (api_key or "").strip()
    model_name = (model or "").strip()
    if not key and not model_name:
        return False, "Both GEMINI_API_KEY and GEMINI_MODEL are not set in .env."
    if not key:
        return False, "GEMINI_API_KEY is not set in .env."
    if not model_name:
        return False, "GEMINI_MODEL is not set in .env."

    try:
        client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        client.models.generate_content(
            model=model_name,
            contents="ping",
            config=types.GenerateContentConfig(max_output_tokens=1),
        )
        return True, None
    except Exception as exc:
        status_code = _extract_status_code(exc)
        msg = str(exc)
        if "API_KEY_INVALID" in msg or "API key not valid" in msg or status_code in (400, 401):
            return False, "Invalid GEMINI_API_KEY (400/401). Update .env with a valid Google AI Studio key."
        if status_code == 404 or "NOT_FOUND" in msg:
            return False, f"Model '{model_name}' not found or not accessible with this API key."
        if status_code in TRANSIENT_STATUS_CODES:
            return (
                False,
                f"Gemini API temporarily unavailable ({status_code}) for model '{model_name}'.",
            )
        return False, f"Gemini connection failed: {type(exc).__name__}"
