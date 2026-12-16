"""Unit tests for the Gemini LLM extractor (mocked API calls)."""

from unittest.mock import MagicMock

import pytest

from backend.app.cleaner import CleanedPage
from backend.app.llm import (
    GeminiExtractor,
    LLMExtractionError,
    build_prompt,
    compute_evidence_completeness_score,
    is_transient_gemini_error,
    merge_deterministic_signals,
    verify_gemini_connection,
)
from backend.app.schemas import (
    LLMCompanyIntelligence,
    LeadershipMember,
    PricingInfo,
    ProductService,
    SourcedValue,
    TechnologyEvidence,
)


def test_build_prompt_respects_char_budget():
    pages = [
        CleanedPage(url="https://acme.ai", title="Acme", clean_text="A" * 500),
        CleanedPage(url="https://acme.ai/about", title="About", clean_text="B" * 500),
    ]
    prompt = build_prompt("acme.ai", pages, max_total_chars=900)
    assert "https://acme.ai" in prompt
    assert len(prompt) <= 1000


def test_merge_deterministic_signals_adds_missing_emails_and_linkedin():
    intel = LLMCompanyIntelligence(company_name="Acme", confidence_score=0.7)
    pages = [
        CleanedPage(
            url="https://acme.ai/contact",
            clean_text="Contact us",
            emails=["sales@acme.ai"],
            linkedin_urls=["https://www.linkedin.com/company/acme"],
        )
    ]
    merged = merge_deterministic_signals(intel, pages)
    assert [e.value for e in merged.public_contact_emails] == ["sales@acme.ai"]
    assert merged.public_contact_emails[0].source_urls == ["https://acme.ai/contact"]
    assert [l.value for l in merged.linkedin_urls] == ["https://www.linkedin.com/company/acme"]


def test_extractor_requires_api_key():
    extractor = GeminiExtractor(api_key="")
    with pytest.raises(LLMExtractionError, match="GEMINI_API_KEY"):
        extractor.extract("acme.ai", [CleanedPage(url="https://acme.ai", clean_text="Hello")])


def test_extractor_parses_structured_json():
    extractor = GeminiExtractor(api_key="test-key", model="gemini-3.5-flash-lite")
    sample_payload = LLMCompanyIntelligence(
        company_name="Acme AI",
        company_overview="Builds QA automation.",
        overview_sources=["https://acme.ai"],
        confidence_score=0.85,
    ).model_dump_json()

    mock_response = MagicMock()
    mock_response.text = sample_payload
    extractor._client = MagicMock()
    extractor._client.models.generate_content.return_value = mock_response

    result = extractor.extract(
        "acme.ai",
        [CleanedPage(url="https://acme.ai", clean_text="Acme AI builds QA automation.")],
    )
    assert result.company_name == "Acme AI"
    assert result.confidence_score == 0.85


def test_verify_gemini_connection_missing_vars():
    ok, err = verify_gemini_connection("", "")
    assert ok is False
    assert "GEMINI_API_KEY" in (err or "") and "GEMINI_MODEL" in (err or "")

    ok, err = verify_gemini_connection("", "gemini-3.5-flash-lite")
    assert ok is False
    assert "GEMINI_API_KEY" in (err or "")

    ok, err = verify_gemini_connection("some-key", "")
    assert ok is False
    assert "GEMINI_MODEL" in (err or "")


def test_is_transient_gemini_error_classification():
    assert is_transient_gemini_error(RuntimeError("503 UNAVAILABLE")) is True
    assert is_transient_gemini_error(RuntimeError("429 RESOURCE_EXHAUSTED")) is True
    assert is_transient_gemini_error(RuntimeError("500 INTERNAL")) is True
    assert is_transient_gemini_error(TimeoutError("timed out")) is True
    assert is_transient_gemini_error(RuntimeError("400 INVALID_ARGUMENT: API key not valid")) is False
    assert is_transient_gemini_error(RuntimeError("401 UNAUTHENTICATED")) is False
    assert is_transient_gemini_error(RuntimeError("404 NOT_FOUND: unsupported model")) is False


def test_retry_on_503_then_succeed(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    extractor = GeminiExtractor(api_key="test-key", model="gemini-3.5-flash-lite", max_retries=3)

    sample_payload = LLMCompanyIntelligence(
        company_name="Acme AI",
        company_overview="Builds QA automation.",
        overview_sources=["https://acme.ai"],
        confidence_score=0.9,
    ).model_dump_json()

    ok_response = MagicMock()
    ok_response.text = sample_payload

    extractor._client = MagicMock()
    extractor._client.models.generate_content.side_effect = [
        RuntimeError("503 UNAVAILABLE"),
        RuntimeError("503 UNAVAILABLE"),
        ok_response,
    ]

    result = extractor.extract(
        "acme.ai",
        [CleanedPage(url="https://acme.ai", clean_text="Acme AI builds QA automation.")],
    )
    assert result.company_name == "Acme AI"
    assert extractor._client.models.generate_content.call_count == 3
    assert extractor._client.models.generate_content.call_args.kwargs["model"] == "gemini-3.5-flash-lite"


def test_no_retry_on_invalid_api_key(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    extractor = GeminiExtractor(api_key="bad-key", model="gemini-3.5-flash-lite", max_retries=3)
    extractor._client = MagicMock()
    extractor._client.models.generate_content.side_effect = RuntimeError(
        "400 INVALID_ARGUMENT: API key not valid."
    )

    with pytest.raises(LLMExtractionError):
        extractor.extract("acme.ai", [CleanedPage(url="https://acme.ai", clean_text="Hello")])

    assert extractor._client.models.generate_content.call_count == 1


def test_exhausts_3_retries_on_persistent_503(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    extractor = GeminiExtractor(api_key="test-key", model="gemini-3.5-flash-lite", max_retries=3)
    extractor._client = MagicMock()
    extractor._client.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")

    with pytest.raises(LLMExtractionError, match="503"):
        extractor.extract("acme.ai", [CleanedPage(url="https://acme.ai", clean_text="Hello")])

    # 1 initial call + 3 retries = 4 attempts
    assert extractor._client.models.generate_content.call_count == 4


def test_compute_evidence_completeness_score():
    empty_score = compute_evidence_completeness_score(LLMCompanyIntelligence(), [])
    assert empty_score == 0.0

    pages = [
        CleanedPage(url="https://acme.ai", clean_text="Home"),
        CleanedPage(url="https://acme.ai/pricing", clean_text="Pricing"),
        CleanedPage(url="https://acme.ai/company", clean_text="Company"),
        CleanedPage(url="https://acme.ai/contact", clean_text="Contact"),
    ]
    rich = LLMCompanyIntelligence(
        company_name="Acme",
        company_overview="QA platform",
        overview_sources=["https://acme.ai"],
        products_and_services=[ProductService(name="Acme Cloud", source_urls=["https://acme.ai"])],
        target_audience_icp=[SourcedValue(value="Developers", source_urls=["https://acme.ai"])],
        business_model=SourcedValue(value="SaaS", source_urls=["https://acme.ai/pricing"]),
        pricing_information=PricingInfo(
            has_public_pricing=True,
            model_summary="Free and Pro",
            tiers=["Free", "Pro"],
            source_urls=["https://acme.ai/pricing"],
        ),
        public_contact_emails=[SourcedValue(value="hi@acme.ai", source_urls=["https://acme.ai/contact"])],
        founders_and_leadership=[LeadershipMember(name="Jane Doe", source_urls=["https://acme.ai/company"])],
        linkedin_urls=[SourcedValue(value="https://linkedin.com/company/acme", source_urls=["https://acme.ai"])],
        technology_information=[
            TechnologyEvidence(name="Postgres", evidence="Powered by Postgres", source_urls=["https://acme.ai"])
        ],
        confidence_score=0.5,
    )
    score = compute_evidence_completeness_score(rich, pages)
    assert score == 1.0
    assert score != rich.confidence_score
