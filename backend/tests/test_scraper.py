"""Unit tests for domain normalization and relevant page discovery."""

import pytest

from backend.app.cleaner import DiscoveredLink
from backend.app.scraper import classify_page_type, discover_relevant_urls, normalize_domain


def test_normalize_domain_variants():
    assert normalize_domain("postman.com") == ("postman.com", "https://postman.com")
    assert normalize_domain("https://www.supabase.com/pricing") == (
        "supabase.com",
        "https://www.supabase.com",
    )
    assert normalize_domain("  vapi.ai  ") == ("vapi.ai", "https://vapi.ai")


def test_normalize_domain_rejects_invalid():
    for bad in ["", "   ", "localhost", "not a domain", "http://bad_domain"]:
        with pytest.raises(ValueError):
            normalize_domain(bad)


def test_discover_relevant_urls_prioritizes_key_categories():
    links = [
        DiscoveredLink(url="https://acme.ai/blog/2025-update", text="Blog"),
        DiscoveredLink(url="https://acme.ai/about", text="About"),
        DiscoveredLink(url="https://acme.ai/pricing", text="Pricing"),
        DiscoveredLink(url="https://acme.ai/products", text="Products"),
        DiscoveredLink(url="https://acme.ai/team", text="Team"),
        DiscoveredLink(url="https://acme.ai/contact", text="Contact"),
        DiscoveredLink(url="https://external.com/about", text="External"),
        DiscoveredLink(url="https://acme.ai/privacy", text="Privacy"),
    ]

    selected = discover_relevant_urls("acme.ai", "https://acme.ai", links, max_pages=6)
    urls = [u for u, _ in selected]

    assert len(selected) == 5
    assert "https://acme.ai/about" in urls
    assert "https://acme.ai/pricing" in urls
    assert "https://acme.ai/products" in urls
    assert "https://acme.ai/team" in urls
    assert "https://acme.ai/contact" in urls
    assert "https://external.com/about" not in urls
    assert "https://acme.ai/privacy" not in urls


def test_classify_page_type():
    assert classify_page_type("https://acme.ai/") == "home"
    assert classify_page_type("https://acme.ai/pricing") == "pricing"
    assert classify_page_type("https://acme.ai/about-us") == "about"
