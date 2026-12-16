"""Domain normalization and relevant page discovery."""

import re
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from backend.app.cleaner import DiscoveredLink

DOMAIN_LABEL_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")

IGNORED_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".zip", ".tar", ".gz", ".xml", ".json", ".css", ".js", ".mp4", ".mp3",
}

IGNORED_PATH_KEYWORDS = {
    "login", "signin", "sign-in", "signup", "sign-up", "register",
    "privacy", "terms", "cookie", "legal", "gdpr", "status", "changelog",
    "blog/", "news/", "press/", "careers/", "jobs/",
}

CATEGORY_PATTERNS: Dict[str, Tuple[int, List[str]]] = {
    "about": (10, ["about", "about-us", "who-we-are", "our-story"]),
    "company": (9, ["company", "mission", "overview"]),
    "pricing": (10, ["pricing", "plans", "billing"]),
    "products": (9, ["products", "product", "platform", "solutions", "features", "services"]),
    "team": (8, ["team", "leadership", "founders", "people", "executives"]),
    "contact": (8, ["contact", "contact-us", "get-in-touch", "reach-us", "sales"]),
}

FALLBACK_PATHS: List[Tuple[str, str]] = [
    ("/about", "about"),
    ("/company", "company"),
    ("/products", "products"),
    ("/pricing", "pricing"),
    ("/team", "team"),
    ("/contact", "contact"),
]


def normalize_domain(raw_input: str) -> Tuple[str, str]:
    """Normalize a user-provided domain or URL into (clean_domain, https_base_url).

    Raises ValueError if the input is not a valid public-looking domain.
    """
    value = (raw_input or "").strip()
    if not value:
        raise ValueError("Domain cannot be empty.")

    if "://" not in value:
        value = f"https://{value}"

    parsed = urlparse(value)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or "." not in host or " " in host:
        raise ValueError(f"Invalid domain: '{raw_input}'")

    labels = host.split(".")
    if len(labels[-1]) < 2 or not all(DOMAIN_LABEL_RE.match(lbl) for lbl in labels):
        raise ValueError(f"Invalid domain format: '{raw_input}'")

    canonical_domain = host[4:] if host.startswith("www.") else host
    base_url = f"https://{host}"
    return canonical_domain, base_url


def _is_same_site(url_host: Optional[str], canonical_domain: str) -> bool:
    if not url_host:
        return False
    h = url_host.lower().rstrip(".")
    return h == canonical_domain or h == f"www.{canonical_domain}"


def classify_page_type(url: str, anchor_text: str = "") -> str:
    """Classify a URL/anchor into a standard intelligence page category."""
    parsed = urlparse(url)
    path = parsed.path.lower().strip("/")
    if not path:
        return "home"

    combined = f"{path} {anchor_text.lower()}"
    for category, (_, keywords) in CATEGORY_PATTERNS.items():
        for kw in keywords:
            if kw in path.split("/") or f"/{kw}" in f"/{path}" or kw in combined:
                return category
    return "other"


def _score_candidate(url: str, anchor_text: str) -> Tuple[int, str]:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if any(path.endswith(ext) for ext in IGNORED_EXTENSIONS):
        return -1, "other"
    if any(bad in path for bad in IGNORED_PATH_KEYWORDS):
        return -1, "other"

    category = classify_page_type(url, anchor_text)
    if category == "home":
        return -1, "home"
    if category == "other":
        return 0, "other"

    base_weight, keywords = CATEGORY_PATTERNS[category]
    depth_penalty = max(0, len([seg for seg in path.split("/") if seg]) - 1) * 2
    exact_bonus = 3 if any(path.strip("/") == kw for kw in keywords) else 0
    return max(1, base_weight + exact_bonus - depth_penalty), category


def discover_relevant_urls(
    canonical_domain: str,
    base_url: str,
    links: List[DiscoveredLink],
    max_pages: int = 6,
) -> List[Tuple[str, str]]:
    """Select the highest-value same-site URLs for company intelligence.

    Returns a list of (url, page_type) excluding the homepage, up to max_pages - 1.
    """
    budget = max(0, max_pages - 1)
    if budget == 0:
        return []

    home_normalized = base_url.rstrip("/")
    scored: List[Tuple[int, str, str]] = []
    seen_urls: Set[str] = {home_normalized, f"{home_normalized}/"}

    for link in links:
        normalized = link.url.rstrip("/")
        if normalized in seen_urls:
            continue
        parsed = urlparse(normalized)
        if not _is_same_site(parsed.hostname, canonical_domain):
            continue
        if parsed.query:
            continue

        score, category = _score_candidate(normalized, link.text)
        if score > 0:
            seen_urls.add(normalized)
            scored.append((score, category, normalized))

    # Sort descending by score, then shorter URL first
    scored.sort(key=lambda item: (-item[0], len(item[2])))

    selected: List[Tuple[str, str]] = []
    used_categories: Set[str] = set()

    # First pass: pick top URL per distinct category for breadth
    for score, category, url in scored:
        if category not in used_categories:
            selected.append((url, category))
            used_categories.add(category)
            if len(selected) >= budget:
                return selected

    # Second pass: fill remaining budget with highest-scoring remaining URLs
    selected_urls = {u for u, _ in selected}
    for score, category, url in scored:
        if url not in selected_urls:
            selected.append((url, category))
            selected_urls.add(url)
            if len(selected) >= budget:
                return selected

    # Fallback: if homepage yielded fewer relevant links than budget, add standard paths
    for path, category in FALLBACK_PATHS:
        if category in used_categories:
            continue
        candidate = f"{home_normalized}{path}"
        if candidate not in selected_urls and candidate not in seen_urls:
            selected.append((candidate, category))
            selected_urls.add(candidate)
            used_categories.add(category)
            if len(selected) >= budget:
                break

    return selected
