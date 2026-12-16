import type {
  CompanyIntelligenceReport,
  HealthStatus,
  ReportListItem,
} from "../types/report";

const API_BASE = "/api";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) {
        detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // ignore JSON parse errors on error bodies
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch(`${API_BASE}/health`);
  return handleResponse<HealthStatus>(res);
}

export async function analyzeDomain(
  domain: string,
  maxPages = 6
): Promise<CompanyIntelligenceReport> {
  const res = await fetch(`${API_BASE}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ domain, max_pages: maxPages }),
  });
  return handleResponse<CompanyIntelligenceReport>(res);
}

export async function listReports(): Promise<ReportListItem[]> {
  const res = await fetch(`${API_BASE}/reports`);
  return handleResponse<ReportListItem[]>(res);
}

export async function fetchReport(reportId: string): Promise<CompanyIntelligenceReport> {
  const res = await fetch(`${API_BASE}/reports/${encodeURIComponent(reportId)}`);
  return handleResponse<CompanyIntelligenceReport>(res);
}

export async function retryExtraction(reportId: string): Promise<CompanyIntelligenceReport> {
  const res = await fetch(`${API_BASE}/reports/${encodeURIComponent(reportId)}/retry-extraction`, {
    method: "POST",
  });
  return handleResponse<CompanyIntelligenceReport>(res);
}
