"""Unit tests for Pydantic schemas."""

import pytest
from pydantic import ValidationError

from backend.app.schemas import (
    AnalyzeRequest,
    CompanyIntelligenceReport,
    LLMCompanyIntelligence,
    PricingInfo,
    ProductService,
    SourcedValue,
)


def test_confidence_score_bounds():
    valid = LLMCompanyIntelligence(confidence_score=0.8456)
    assert valid.confidence_score == 0.846

    with pytest.raises(ValidationError):
        LLMCompanyIntelligence(confidence_score=1.5)

    with pytest.raises(ValidationError):
        LLMCompanyIntelligence(confidence_score=-0.1)


def test_full_report_serialization():
    intel = LLMCompanyIntelligence(
        company_name="Acme Corp",
        company_overview="Acme builds developer tools.",
        overview_sources=["https://acme.example/about"],
        products_and_services=[
            ProductService(
                name="Acme CLI",
                description="Command line tool",
                source_urls=["https://acme.example/products"],
            )
        ],
        public_contact_emails=[
            SourcedValue(value="hello@acme.example", source_urls=["https://acme.example/contact"])
        ],
        pricing_information=PricingInfo(
            has_public_pricing=True,
            model_summary="Free and Pro tiers",
            tiers=["Free", "Pro"],
            source_urls=["https://acme.example/pricing"],
        ),
        confidence_score=0.9,
    )
    report = CompanyIntelligenceReport(
        report_id="acme-123",
        domain="acme.example",
        normalized_url="https://acme.example",
        intelligence=intel,
    )
    json_str = report.model_dump_json()
    restored = CompanyIntelligenceReport.model_validate_json(json_str)
    assert restored.domain == "acme.example"
    assert restored.intelligence.company_name == "Acme Corp"
    assert restored.intelligence.pricing_information.tiers == ["Free", "Pro"]


def test_analyze_request_validation():
    req = AnalyzeRequest(domain="supabase.com", max_pages=5)
    assert req.domain == "supabase.com"
    assert req.max_pages == 5

    with pytest.raises(ValidationError):
        AnalyzeRequest(domain="ab")
