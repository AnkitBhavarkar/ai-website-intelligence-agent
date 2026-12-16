"""JSON and CSV report persistence and retrieval."""

import csv
import io
import json
import logging
import re
from pathlib import Path
from typing import List, Optional

from backend.app.schemas import CompanyIntelligenceReport, ReportListItem

logger = logging.getLogger(__name__)


def _safe_filename(report_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", report_id)


def save_report(report: CompanyIntelligenceReport, reports_dir: Path) -> Path:
    """Save a CompanyIntelligenceReport as formatted JSON and return the file path."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    file_path = reports_dir / f"{_safe_filename(report.report_id)}.json"
    report.saved_path = str(file_path)
    file_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    logger.info("Saved report %s to %s", report.report_id, file_path)
    return file_path


def load_report(report_id: str, reports_dir: Path) -> Optional[CompanyIntelligenceReport]:
    """Load a saved report by report_id, or return None if not found."""
    file_path = reports_dir / f"{_safe_filename(report_id)}.json"
    if not file_path.exists():
        return None
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return CompanyIntelligenceReport.model_validate(data)
    except Exception as exc:
        logger.error("Failed to load report %s: %s", report_id, exc)
        return None


def list_reports(reports_dir: Path, limit: int = 50) -> List[ReportListItem]:
    """List saved reports sorted newest-first."""
    if not reports_dir.exists():
        return []

    items: List[ReportListItem] = []
    for path in reports_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            report = CompanyIntelligenceReport.model_validate(data)
            items.append(
                ReportListItem(
                    report_id=report.report_id,
                    domain=report.domain,
                    company_name=report.intelligence.company_name,
                    confidence_score=report.intelligence.confidence_score,
                    status=report.status,
                    generated_at=report.generated_at,
                )
            )
        except Exception as exc:
            logger.warning("Skipping unreadable report file %s: %s", path, exc)

    items.sort(key=lambda r: r.generated_at, reverse=True)
    return items[:limit]


def report_to_csv(report: CompanyIntelligenceReport) -> str:
    """Serialize a CompanyIntelligenceReport into a single-row summary CSV string."""
    intel = report.intelligence
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "report_id",
            "domain",
            "normalized_url",
            "status",
            "crawler_used",
            "generated_at",
            "company_name",
            "company_overview",
            "products_and_services",
            "target_audience_icp",
            "business_model",
            "public_contact_emails",
            "founders_and_leadership",
            "linkedin_urls",
            "has_public_pricing",
            "pricing_summary",
            "pricing_tiers",
            "technology_information",
            "confidence_score",
            "evidence_completeness_score",
            "pages_scraped_count",
            "missing_or_uncertain_fields",
        ]
    )
    writer.writerow(
        [
            report.report_id,
            report.domain,
            report.normalized_url,
            report.status,
            report.crawler_used,
            report.generated_at.isoformat(),
            intel.company_name or "",
            intel.company_overview or "",
            "; ".join(p.name for p in intel.products_and_services),
            "; ".join(i.value for i in intel.target_audience_icp),
            intel.business_model.value if intel.business_model else "",
            "; ".join(e.value for e in intel.public_contact_emails),
            "; ".join(
                f"{m.name} ({m.role})" if m.role else m.name
                for m in intel.founders_and_leadership
            ),
            "; ".join(l.value for l in intel.linkedin_urls),
            str(intel.pricing_information.has_public_pricing),
            intel.pricing_information.model_summary or "",
            "; ".join(intel.pricing_information.tiers),
            "; ".join(t.name for t in intel.technology_information),
            f"{intel.confidence_score:.3f}",
            f"{intel.evidence_completeness_score:.3f}",
            str(len(report.pages_scraped)),
            "; ".join(intel.missing_or_uncertain_fields),
        ]
    )
    return buf.getvalue()


def save_report_csv(report: CompanyIntelligenceReport, output_path: Path) -> Path:
    """Write a CompanyIntelligenceReport to a CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_to_csv(report), encoding="utf-8", newline="")
    logger.info("Saved CSV report %s to %s", report.report_id, output_path)
    return output_path
