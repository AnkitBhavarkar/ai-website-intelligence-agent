import {
  AlertTriangle,
  Building2,
  Cpu,
  DollarSign,
  Download,
  FileText,
  Linkedin,
  Mail,
  Package,
  RotateCw,
  Target,
  Users,
} from "lucide-react";
import type { CompanyIntelligenceReport } from "../types/report";
import { SourceChips } from "./SourceChips";

interface ReportDashboardProps {
  report: CompanyIntelligenceReport;
  onRetryExtraction?: (reportId: string) => void;
  retrying?: boolean;
}

export function ReportDashboard({
  report,
  onRetryExtraction,
  retrying = false,
}: ReportDashboardProps) {
  const { intelligence } = report;
  const pct = Math.round((intelligence.confidence_score ?? 0) * 100);
  const evidenceScore = intelligence.evidence_completeness_score ?? 0;
  const evidencePct = Math.round(evidenceScore * 100);
  const canRetryExtraction =
    Boolean(onRetryExtraction) &&
    report.status === "partial" &&
    (report.scraped_pages_content?.length ?? 0) > 0;
  const crawlerLabel =
    report.crawler_used === "apify"
      ? "Crawler: Apify"
      : report.crawler_used === "apify_fallback_playwright"
      ? "Crawler: Apify → Playwright Fallback"
      : "Crawler: Playwright";

  const handleDownloadJson = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${report.domain}-intelligence.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Header Summary Card */}
      <div className="card">
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h2 style={{ margin: 0, fontSize: "1.35rem" }}>
                {intelligence.company_name || report.domain}
              </h2>
              <span
                className={`badge ${
                  report.status === "completed"
                    ? "ok"
                    : report.status === "partial"
                    ? "warn"
                    : "danger"
                }`}
              >
                {report.status.toUpperCase()}
              </span>
              <span
                className={`badge ${
                  report.crawler_used === "apify" ? "ok" : "warn"
                }`}
              >
                {crawlerLabel}
              </span>
            </div>
            <div className="muted" style={{ marginTop: 4 }}>
              <a href={report.normalized_url} target="_blank" rel="noopener noreferrer">
                {report.normalized_url}
              </a>{" "}
              • Generated {new Date(report.generated_at).toLocaleString()}
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
            <div>
              <div className="muted" style={{ fontSize: "0.78rem", marginBottom: 4 }}>
                LLM Confidence: <strong>{pct}%</strong> ({intelligence.confidence_score.toFixed(2)})
              </div>
              <div className="confidence-bar">
                <div className="confidence-fill" style={{ width: `${pct}%` }} />
              </div>
            </div>
            <div>
              <div className="muted" style={{ fontSize: "0.78rem", marginBottom: 4 }}>
                Evidence Score: <strong>{evidencePct}%</strong> ({evidenceScore.toFixed(2)})
              </div>
              <div className="confidence-bar">
                <div className="confidence-fill" style={{ width: `${evidencePct}%` }} />
              </div>
            </div>
            {canRetryExtraction && (
              <button
                type="button"
                className="btn-primary"
                disabled={retrying}
                onClick={() => onRetryExtraction?.(report.report_id)}
                style={{ padding: "8px 14px", fontSize: "0.85rem" }}
              >
                <RotateCw size={15} className={retrying ? "spin" : ""} />
                {retrying ? "Retrying AI..." : "Retry Extraction"}
              </button>
            )}
            <button type="button" className="btn-secondary" onClick={handleDownloadJson}>
              <Download size={15} />
              Export JSON
            </button>
            <a
              className="btn-secondary"
              href={`/api/reports/${encodeURIComponent(report.report_id)}/csv`}
              download={`${report.domain}-intelligence.csv`}
              style={{ textDecoration: "none" }}
            >
              <Download size={15} />
              Export CSV
            </a>
          </div>
        </div>

        {report.warnings.length > 0 && (
          <div className="alert alert-warn" style={{ marginTop: 14 }}>
            <strong>Warnings:</strong>
            <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
              {report.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Main Intelligence Grid */}
      <div className="report-grid">
        {/* Overview */}
        <div className="card span-2">
          <h3 className="section-title">
            <Building2 size={17} color="#818cf8" /> Company Overview
          </h3>
          <p style={{ margin: 0 }}>
            {intelligence.company_overview || (
              <span className="muted">Not available from scraped pages.</span>
            )}
          </p>
          <SourceChips urls={intelligence.overview_sources} />
        </div>

        {/* Products & Services */}
        <div className="card">
          <h3 className="section-title">
            <Package size={17} color="#818cf8" /> Products & Services
          </h3>
          {intelligence.products_and_services.length === 0 ? (
            <p className="muted">No products or services extracted.</p>
          ) : (
            intelligence.products_and_services.map((p, idx) => (
              <div className="item-block" key={idx}>
                <strong>{p.name}</strong>
                {p.description && <div className="muted">{p.description}</div>}
                <SourceChips urls={p.source_urls} />
              </div>
            ))
          )}
        </div>

        {/* Target Audience / ICP & Business Model */}
        <div className="card">
          <h3 className="section-title">
            <Target size={17} color="#818cf8" /> Target Audience (ICP) & Business Model
          </h3>
          <div style={{ marginBottom: 14 }}>
            <div className="muted" style={{ marginBottom: 6 }}>
              Business Model
            </div>
            {intelligence.business_model ? (
              <div className="item-block">
                <div>{intelligence.business_model.value}</div>
                <SourceChips urls={intelligence.business_model.source_urls} />
              </div>
            ) : (
              <p className="muted">Not explicitly stated.</p>
            )}
          </div>
          <div>
            <div className="muted" style={{ marginBottom: 6 }}>
              Target Audience / ICP
            </div>
            {intelligence.target_audience_icp.length === 0 ? (
              <p className="muted">Not explicitly stated.</p>
            ) : (
              intelligence.target_audience_icp.map((icp, idx) => (
                <div className="item-block" key={idx}>
                  <div>{icp.value}</div>
                  <SourceChips urls={icp.source_urls} />
                </div>
              ))
            )}
          </div>
        </div>

        {/* Pricing */}
        <div className="card">
          <h3 className="section-title">
            <DollarSign size={17} color="#818cf8" /> Pricing Information
          </h3>
          <div style={{ marginBottom: 8 }}>
            <span
              className={`badge ${
                intelligence.pricing_information.has_public_pricing ? "ok" : "warn"
              }`}
            >
              {intelligence.pricing_information.has_public_pricing
                ? "Public Pricing Listed"
                : "No Public Pricing Found"}
            </span>
          </div>
          {intelligence.pricing_information.model_summary && (
            <p style={{ margin: "8px 0" }}>{intelligence.pricing_information.model_summary}</p>
          )}
          {intelligence.pricing_information.tiers.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
              {intelligence.pricing_information.tiers.map((tier) => (
                <span key={tier} className="badge">
                  {tier}
                </span>
              ))}
            </div>
          )}
          <SourceChips urls={intelligence.pricing_information.source_urls} />
        </div>

        {/* Contact & LinkedIn */}
        <div className="card">
          <h3 className="section-title">
            <Mail size={17} color="#818cf8" /> Contact Emails & LinkedIn
          </h3>
          <div style={{ marginBottom: 12 }}>
            <div className="muted" style={{ marginBottom: 4 }}>
              Public Contact Emails
            </div>
            {intelligence.public_contact_emails.length === 0 ? (
              <span className="muted">None found on scraped pages.</span>
            ) : (
              intelligence.public_contact_emails.map((item, idx) => (
                <div className="item-block" key={idx}>
                  <a href={`mailto:${item.value}`}>{item.value}</a>
                  <SourceChips urls={item.source_urls} />
                </div>
              ))
            )}
          </div>
          <div>
            <div className="muted" style={{ marginBottom: 4 }}>
              LinkedIn URLs
            </div>
            {intelligence.linkedin_urls.length === 0 ? (
              <span className="muted">None found on scraped pages.</span>
            ) : (
              intelligence.linkedin_urls.map((item, idx) => (
                <div className="item-block" key={idx}>
                  <a href={item.value} target="_blank" rel="noopener noreferrer">
                    <Linkedin size={13} style={{ marginRight: 6, verticalAlign: "middle" }} />
                    {item.value}
                  </a>
                  <SourceChips urls={item.source_urls} />
                </div>
              ))
            )}
          </div>
        </div>

        {/* Founders & Leadership */}
        <div className="card">
          <h3 className="section-title">
            <Users size={17} color="#818cf8" /> Founders & Leadership
          </h3>
          {intelligence.founders_and_leadership.length === 0 ? (
            <p className="muted">No founders or leadership members explicitly listed.</p>
          ) : (
            intelligence.founders_and_leadership.map((person, idx) => (
              <div className="item-block" key={idx}>
                <div>
                  <strong>{person.name}</strong>
                  {person.role && <span className="muted"> — {person.role}</span>}
                </div>
                {person.linkedin_url && (
                  <div style={{ marginTop: 4 }}>
                    <a href={person.linkedin_url} target="_blank" rel="noopener noreferrer">
                      LinkedIn Profile
                    </a>
                  </div>
                )}
                <SourceChips urls={person.source_urls} />
              </div>
            ))
          )}
        </div>

        {/* Technology Evidence */}
        <div className="card">
          <h3 className="section-title">
            <Cpu size={17} color="#818cf8" /> Technology Evidence
          </h3>
          {intelligence.technology_information.length === 0 ? (
            <p className="muted">No explicit technology claims found on scraped pages.</p>
          ) : (
            intelligence.technology_information.map((tech, idx) => (
              <div className="item-block" key={idx}>
                <strong>{tech.name}</strong>
                <div className="muted">{tech.evidence}</div>
                <SourceChips urls={tech.source_urls} />
              </div>
            ))
          )}
        </div>

        {/* Missing / Uncertain Fields */}
        {intelligence.missing_or_uncertain_fields.length > 0 && (
          <div className="card span-2">
            <h3 className="section-title">
              <AlertTriangle size={17} color="#f59e0b" /> Missing or Unverified Fields
            </h3>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              {intelligence.missing_or_uncertain_fields.map((field) => (
                <span key={field} className="badge warn">
                  {field}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Scraped Pages Audit */}
        <div className="card span-2">
          <h3 className="section-title">
            <FileText size={17} color="#818cf8" /> Scraped Pages ({report.pages_scraped.length})
          </h3>
          <div style={{ overflowX: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>Page URL</th>
                  <th>Type</th>
                  <th>HTTP</th>
                  <th>Chars</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {report.pages_scraped.map((page, idx) => (
                  <tr key={idx}>
                    <td>
                      <a href={page.url} target="_blank" rel="noopener noreferrer">
                        {page.url}
                      </a>
                    </td>
                    <td>{page.page_type}</td>
                    <td>{page.status_code ?? "—"}</td>
                    <td>{page.chars_extracted.toLocaleString()}</td>
                    <td>
                      {page.blocked ? (
                        <span className="badge danger">Blocked</span>
                      ) : page.error ? (
                        <span className="badge warn">{page.error}</span>
                      ) : (
                        <span className="badge ok">OK</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
