import { useEffect, useState } from "react";
import { Bot, History } from "lucide-react";
import { analyzeDomain, fetchHealth, fetchReport, listReports, retryExtraction } from "./api/client";
import { DomainForm } from "./components/DomainForm";
import { ReportDashboard } from "./components/ReportDashboard";
import type {
  CompanyIntelligenceReport,
  HealthStatus,
  ReportListItem,
} from "./types/report";

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [activeReport, setActiveReport] = useState<CompanyIntelligenceReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryNotice, setRetryNotice] = useState<string | null>(null);

  const refreshReports = async () => {
    try {
      const items = await listReports();
      setReports(items);
    } catch {
      // backend might not be running yet
    }
  };

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
    refreshReports();
  }, []);

  const handleAnalyze = async (domain: string, maxPages: number) => {
    setLoading(true);
    setError(null);
    setRetryNotice(null);
    try {
      const report = await analyzeDomain(domain, maxPages);
      setActiveReport(report);
      await refreshReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze website.");
    } finally {
      setLoading(false);
    }
  };

  const handleSelectHistory = async (reportId: string) => {
    setError(null);
    setRetryNotice(null);
    try {
      const report = await fetchReport(reportId);
      setActiveReport(report);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load saved report.");
    }
  };

  const handleRetryExtraction = async (reportId: string) => {
    setRetrying(true);
    setError(null);
    setRetryNotice(null);
    try {
      const updated = await retryExtraction(reportId);
      setActiveReport(updated);
      await refreshReports();
      if (updated.status === "completed") {
        setRetryNotice("Gemini extraction succeeded using preserved scraped content (no re-crawl).");
      } else {
        setError(updated.warnings.find((w) => w.startsWith("AI extraction")) || "Retry extraction remained partial.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry extraction.");
    } finally {
      setRetrying(false);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <Bot size={22} />
          </div>
          <div>
            <h1>AI Website Intelligence Agent</h1>
          </div>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {health ? (
            <>
              <span className={`badge ${health.apify_configured ? "ok" : "warn"}`}>
                {health.apify_configured
                  ? "Apify Ready"
                  : health.crawler_mode === "playwright"
                  ? "Playwright Mode"
                  : "Apify Not Configured"}
              </span>
              {health.gemini_connected ? (
                <span className="badge ok">
                  Connected • {health.model}
                </span>
              ) : health.gemini_configured ? (
                <span className="badge danger" title={health.gemini_error || "Gemini connection failed"}>
                  Gemini Error • {health.model || "No model"}
                </span>
              ) : (
                <span className="badge warn">
                  Set GEMINI_API_KEY in .env{health.model ? ` • ${health.model}` : ""}
                </span>
              )}
            </>
          ) : (
            <span className="badge danger">Backend Offline</span>
          )}
        </div>
      </header>

      {health && !health.gemini_connected && health.gemini_error && (
        <div className="alert alert-warn" style={{ marginBottom: 16 }}>
          <strong>Gemini API Not Connected:</strong> {health.gemini_error}
        </div>
      )}

      {health && health.crawler_mode === "hybrid" && !health.apify_configured && (
        <div className="alert alert-warn" style={{ marginBottom: 16 }}>
          <strong>Apify Not Configured:</strong> <code>APIFY_API_TOKEN</code> is not set in{" "}
          <code>.env</code>. Crawling will use Playwright instead of Apify.
        </div>
      )}

      <DomainForm loading={loading} onSubmit={handleAnalyze} />

      {error && <div className="alert alert-error">{error}</div>}
      {retryNotice && (
        <div
          className="alert"
          style={{
            background: "rgba(16, 185, 129, 0.12)",
            border: "1px solid rgba(16, 185, 129, 0.4)",
            color: "#a7f3d0",
          }}
        >
          {retryNotice}
        </div>
      )}

      <div className="layout-grid">
        <aside className="card">
          <h3 className="section-title">
            <History size={16} color="#818cf8" /> Saved Reports
          </h3>
          {reports.length === 0 ? (
            <p className="muted">No reports yet. Enter a domain above to run an analysis.</p>
          ) : (
            <div className="history-list">
              {reports.map((item) => (
                <button
                  key={item.report_id}
                  type="button"
                  className={`history-item ${
                    activeReport?.report_id === item.report_id ? "active" : ""
                  }`}
                  onClick={() => handleSelectHistory(item.report_id)}
                >
                  <strong>{item.company_name || item.domain}</strong>
                  <small>
                    {item.domain} • {Math.round(item.confidence_score * 100)}% • {item.status}
                  </small>
                </button>
              ))}
            </div>
          )}
        </aside>

        <main>
          {activeReport ? (
            <ReportDashboard
              report={activeReport}
              onRetryExtraction={handleRetryExtraction}
              retrying={retrying}
            />
          ) : (
            <div className="card" style={{ textAlign: "center", padding: "48px 24px" }}>
              <h2 style={{ marginTop: 0 }}>Ready to Analyze Any Public Company</h2>
              <p className="muted" style={{ maxWidth: 520, margin: "0 auto" }}>
                Enter a domain like <code>postman.com</code>, <code>supabase.com</code>, or{" "}
                <code>vapi.ai</code> to render JavaScript pages, discover About/Pricing/Team/Contact
                routes, and extract an evidence-backed intelligence report.
              </p>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
