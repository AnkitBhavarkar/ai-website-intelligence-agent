"""Pydantic schemas for extracted company intelligence, scraping metadata, and API I/O."""

from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class SourcedValue(BaseModel):
    """A string value backed by one or more source URLs."""

    value: str = Field(..., description="Extracted fact or entity")
    source_urls: List[str] = Field(
        default_factory=list,
        description="URLs where this information was observed",
    )


class ProductService(BaseModel):
    """A product or service offered by the company."""

    name: str = Field(..., description="Product or service name")
    description: Optional[str] = Field(default=None, description="Short description if stated")
    source_urls: List[str] = Field(default_factory=list)


class LeadershipMember(BaseModel):
    """Founder or executive mentioned on the website."""

    name: str = Field(..., description="Full name")
    role: Optional[str] = Field(default=None, description="Title or role if stated")
    linkedin_url: Optional[str] = Field(default=None, description="LinkedIn profile URL if present")
    source_urls: List[str] = Field(default_factory=list)


class PricingInfo(BaseModel):
    """Pricing details observed on the website."""

    has_public_pricing: bool = Field(
        default=False,
        description="True if pricing tiers or figures are publicly listed",
    )
    model_summary: Optional[str] = Field(
        default=None,
        description="Summary of pricing tiers, free plan, enterprise, or usage-based billing",
    )
    tiers: List[str] = Field(default_factory=list, description="Named pricing tiers if listed")
    source_urls: List[str] = Field(default_factory=list)


class TechnologyEvidence(BaseModel):
    """Technology or stack item explicitly supported by website evidence."""

    name: str = Field(..., description="Technology, API, framework, or platform name")
    evidence: str = Field(..., description="Short quote or factual context from the page")
    source_urls: List[str] = Field(default_factory=list)


class LLMCompanyIntelligence(BaseModel):
    """Structured intelligence payload expected from Gemini."""

    company_name: Optional[str] = Field(default=None, description="Official company name")
    company_overview: Optional[str] = Field(
        default=None,
        description="Concise, evidence-backed overview of what the company does",
    )
    overview_sources: List[str] = Field(default_factory=list)
    products_and_services: List[ProductService] = Field(default_factory=list)
    target_audience_icp: List[SourcedValue] = Field(default_factory=list)
    business_model: Optional[SourcedValue] = Field(default=None)
    public_contact_emails: List[SourcedValue] = Field(default_factory=list)
    founders_and_leadership: List[LeadershipMember] = Field(default_factory=list)
    linkedin_urls: List[SourcedValue] = Field(default_factory=list)
    pricing_information: PricingInfo = Field(default_factory=PricingInfo)
    technology_information: List[TechnologyEvidence] = Field(default_factory=list)
    confidence_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="LLM-assessed confidence score between 0 and 1",
    )
    evidence_completeness_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Deterministic evidence/completeness score based on source coverage and validated fields",
    )
    missing_or_uncertain_fields: List[str] = Field(
        default_factory=list,
        description="Fields that could not be verified from the scraped pages",
    )

    @field_validator("confidence_score", "evidence_completeness_score")
    @classmethod
    def clamp_confidence(cls, v: float) -> float:
        return round(max(0.0, min(1.0, float(v))), 3)


class PageScrapeSummary(BaseModel):
    """Metadata about a single scraped page."""

    url: str
    page_type: str = Field(default="other")
    status_code: Optional[int] = None
    title: Optional[str] = None
    chars_extracted: int = 0
    error: Optional[str] = None
    blocked: bool = False


class SavedPageContent(BaseModel):
    """Preserved cleaned page content for retrying AI extraction without re-crawling."""

    url: str
    title: Optional[str] = None
    meta_description: Optional[str] = None
    clean_text: str = ""
    emails: List[str] = Field(default_factory=list)
    linkedin_urls: List[str] = Field(default_factory=list)


class CompanyIntelligenceReport(BaseModel):
    """Full persisted report returned by the API and saved as JSON."""

    report_id: str
    domain: str
    normalized_url: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = Field(default="completed", description="completed, partial, or failed")
    crawler_used: str = Field(
        default="playwright",
        description="Crawler used: apify, playwright, or apify_fallback_playwright",
    )
    pages_scraped: List[PageScrapeSummary] = Field(default_factory=list)
    scraped_pages_content: List[SavedPageContent] = Field(
        default_factory=list,
        description="Preserved cleaned page content for extraction retries",
    )
    warnings: List[str] = Field(default_factory=list)
    intelligence: LLMCompanyIntelligence = Field(default_factory=LLMCompanyIntelligence)
    saved_path: Optional[str] = None


class AnalyzeRequest(BaseModel):
    """API request body for analyzing a company domain."""

    domain: str = Field(..., min_length=3, max_length=255, description="Company domain or URL")
    max_pages: Optional[int] = Field(default=None, ge=1, le=15)
    crawler_mode: Optional[str] = Field(
        default=None,
        description="Optional override: 'hybrid' or 'playwright'",
    )


class ReportListItem(BaseModel):
    """Lightweight summary for listing saved reports."""

    report_id: str
    domain: str
    company_name: Optional[str] = None
    confidence_score: float = 0.0
    status: str = "completed"
    generated_at: datetime
