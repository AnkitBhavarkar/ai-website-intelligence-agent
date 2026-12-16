export interface SourcedValue {
  value: string;
  source_urls: string[];
}

export interface ProductService {
  name: string;
  description: string | null;
  source_urls: string[];
}

export interface LeadershipMember {
  name: string;
  role: string | null;
  linkedin_url: string | null;
  source_urls: string[];
}

export interface PricingInfo {
  has_public_pricing: boolean;
  model_summary: string | null;
  tiers: string[];
  source_urls: string[];
}

export interface TechnologyEvidence {
  name: string;
  evidence: string;
  source_urls: string[];
}

export interface LLMCompanyIntelligence {
  company_name: string | null;
  company_overview: string | null;
  overview_sources: string[];
  products_and_services: ProductService[];
  target_audience_icp: SourcedValue[];
  business_model: SourcedValue | null;
  public_contact_emails: SourcedValue[];
  founders_and_leadership: LeadershipMember[];
  linkedin_urls: SourcedValue[];
  pricing_information: PricingInfo;
  technology_information: TechnologyEvidence[];
  confidence_score: number;
  evidence_completeness_score?: number;
  missing_or_uncertain_fields: string[];
}

export interface PageScrapeSummary {
  url: string;
  page_type: string;
  status_code: number | null;
  title: string | null;
  chars_extracted: number;
  error: string | null;
  blocked: boolean;
}

export interface CompanyIntelligenceReport {
  report_id: string;
  domain: string;
  normalized_url: string;
  generated_at: string;
  status: "completed" | "partial" | "failed" | string;
  crawler_used?: string;
  pages_scraped: PageScrapeSummary[];
  scraped_pages_content?: { url: string }[];
  warnings: string[];
  intelligence: LLMCompanyIntelligence;
  saved_path: string | null;
}

export interface ReportListItem {
  report_id: string;
  domain: string;
  company_name: string | null;
  confidence_score: number;
  status: string;
  generated_at: string;
}

export interface HealthStatus {
  status: string;
  gemini_configured: boolean;
  gemini_connected: boolean;
  gemini_error: string | null;
  model: string | null;
  apify_configured: boolean;
  crawler_mode: string;
}
