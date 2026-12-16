"""HTML cleaning and structured signal extraction using BeautifulSoup."""

import re
from dataclasses import dataclass, field
from typing import List, Optional, Set
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
LINKEDIN_REGEX = re.compile(
    r"https?://(?:www\.)?linkedin\.com/(?:company|in|school)/[a-zA-Z0-9\-_%]+/?",
    re.IGNORECASE,
)

# Tags removed before extracting visible body text
NOISE_TAGS = [
    "script",
    "style",
    "svg",
    "noscript",
    "iframe",
    "canvas",
    "template",
    "nav",
    "header",
    "footer",
    "aside",
]


@dataclass
class DiscoveredLink:
    """An anchor link found on a page."""

    url: str
    text: str


@dataclass
class CleanedPage:
    """Cleaned text and extracted metadata/links from a single HTML page."""

    url: str
    title: Optional[str] = None
    meta_description: Optional[str] = None
    clean_text: str = ""
    links: List[DiscoveredLink] = field(default_factory=list)
    emails: List[str] = field(default_factory=list)
    linkedin_urls: List[str] = field(default_factory=list)


HIGH_SIGNAL_KEYWORDS = (
    "$", "€", "£", "/mo", "/month", "/yr", "/year", "pricing", "plan", "tier", "enterprise",
    "founder", "co-founder", "ceo", "cto", "coo", "cfo", "chief", "president", "leadership",
    "contact", "email", "support", "sales",
    "product", "platform", "feature", "integration", "api", "sdk", "database", "postgres",
)


def _normalize_whitespace(text: str) -> str:
    """Collapse excessive whitespace while preserving readable line breaks."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    non_empty = [line for line in lines if line]
    return "\n".join(non_empty)


def smart_truncate_text(text: str, max_chars: int) -> str:
    """Bound text to max_chars while preserving head context and high-signal lines beyond the cutoff."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text

    lines = text.splitlines()
    head_budget = int(max_chars * 0.55)
    signal_budget = max_chars - head_budget - 40
    if signal_budget <= 100:
        return text[:max_chars].rstrip() + "\n...[truncated]"

    head_lines: List[str] = []
    head_len = 0
    split_idx = 0
    for idx, line in enumerate(lines):
        added = len(line) + 1
        if head_len + added > head_budget and head_lines:
            break
        head_lines.append(line)
        head_len += added
        split_idx = idx + 1

    # Scan remaining lines for high-signal pricing, leadership, contact, and product details
    signal_lines: List[str] = []
    signal_len = 0
    for line in lines[split_idx:]:
        lowered = line.lower()
        if any(kw in lowered for kw in HIGH_SIGNAL_KEYWORDS):
            added = len(line) + 1
            if signal_len + added > signal_budget:
                break
            signal_lines.append(line)
            signal_len += added

    if signal_lines:
        combined = "\n".join(head_lines) + "\n...[key sections preserved]...\n" + "\n".join(signal_lines)
    else:
        combined = "\n".join(head_lines) + "\n...[truncated]"

    if len(combined) > max_chars:
        return combined[:max_chars].rstrip()
    return combined


def clean_html(html: str, base_url: str, max_chars: int = 12000) -> CleanedPage:
    """Parse HTML, extract links/emails/LinkedIn URLs, strip noise, and return clean text."""
    if not html or not html.strip():
        return CleanedPage(url=base_url)

    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    title: Optional[str] = None
    if soup.title and soup.title.string:
        title = soup.title.string.strip() or None

    meta_description: Optional[str] = None
    meta_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if meta_tag and meta_tag.get("content"):
        meta_description = str(meta_tag["content"]).strip() or None

    # Extract links, mailto emails, and LinkedIn URLs BEFORE removing nav/header/footer
    links: List[DiscoveredLink] = []
    seen_links: Set[str] = set()
    emails: Set[str] = set()
    linkedin_urls: Set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue

        if href.lower().startswith("mailto:"):
            raw_email = href[7:].split("?")[0].strip()
            if EMAIL_REGEX.fullmatch(raw_email):
                emails.add(raw_email.lower())
            continue

        absolute_url = urljoin(base_url, href)
        parsed = urlparse(absolute_url)
        if parsed.scheme not in ("http", "https"):
            continue

        # Strip fragment for deduplication
        clean_href = parsed._replace(fragment="").geturl()

        if "linkedin.com/" in clean_href.lower():
            match = LINKEDIN_REGEX.search(clean_href)
            if match:
                linkedin_urls.add(match.group(0).rstrip("/"))

        if clean_href not in seen_links:
            seen_links.add(clean_href)
            anchor_text = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True))
            links.append(DiscoveredLink(url=clean_href, text=anchor_text[:120]))

    # Remove noise tags
    for tag in soup.find_all(NOISE_TAGS):
        tag.decompose()

    raw_text = soup.get_text(separator="\n")
    clean_text = _normalize_whitespace(raw_text)

    # Also scan visible text for emails and LinkedIn URLs
    for email_match in EMAIL_REGEX.findall(clean_text):
        lowered = email_match.lower()
        # Filter out common asset false positives
        if not lowered.endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
            emails.add(lowered)

    for li_match in LINKEDIN_REGEX.findall(clean_text):
        linkedin_urls.add(li_match.rstrip("/"))

    if max_chars > 0 and len(clean_text) > max_chars:
        clean_text = smart_truncate_text(clean_text, max_chars)

    return CleanedPage(
        url=base_url,
        title=title,
        meta_description=meta_description,
        clean_text=clean_text,
        links=links,
        emails=sorted(emails),
        linkedin_urls=sorted(linkedin_urls),
    )
