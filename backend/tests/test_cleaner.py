"""Unit tests for the HTML cleaner module."""

from backend.app.cleaner import clean_html


SAMPLE_HTML = """
<!DOCTYPE html>
<html>
<head>
  <title>Acme AI - Developer Platform</title>
  <meta name="description" content="Build faster with Acme AI.">
  <style>body { color: #333; }</style>
  <script>console.log("should be removed");</script>
</head>
<body>
  <header>
    <nav>
      <a href="/about">About Us</a>
      <a href="/pricing">Pricing</a>
      <a href="/products">Products</a>
    </nav>
  </header>
  <main>
    <h1>Welcome to Acme AI</h1>
    <p>We help engineering teams automate QA workflows.</p>
    <svg><path d="M0 0h10v10z"/></svg>
    <p>Reach us at support@acme.ai for enterprise demos.</p>
  </main>
  <footer>
    <a href="mailto:hello@acme.ai">Email</a>
    <a href="https://www.linkedin.com/company/acme-ai/?trk=footer">LinkedIn</a>
    <a href="#top">Back to top</a>
  </footer>
</body>
</html>
"""


def test_clean_html_strips_noise_and_extracts_signals():
    cleaned = clean_html(SAMPLE_HTML, "https://acme.ai")

    assert cleaned.title == "Acme AI - Developer Platform"
    assert cleaned.meta_description == "Build faster with Acme AI."
    assert "should be removed" not in cleaned.clean_text
    assert "color: #333" not in cleaned.clean_text
    assert "About Us" not in cleaned.clean_text  # stripped with nav/header
    assert "Welcome to Acme AI" in cleaned.clean_text
    assert "automate QA workflows" in cleaned.clean_text

    # Links, emails, and LinkedIn URLs extracted before stripping nav/footer
    link_urls = {l.url for l in cleaned.links}
    assert "https://acme.ai/about" in link_urls
    assert "https://acme.ai/pricing" in link_urls
    assert "https://acme.ai/products" in link_urls

    assert "hello@acme.ai" in cleaned.emails
    assert "support@acme.ai" in cleaned.emails
    assert "https://www.linkedin.com/company/acme-ai" in cleaned.linkedin_urls


def test_clean_html_handles_empty_input():
    cleaned = clean_html("", "https://acme.ai")
    assert cleaned.clean_text == ""
    assert cleaned.links == []
    assert cleaned.emails == []


def test_clean_html_preserves_pricing_beyond_old_truncation_boundary():
    filler = "\n".join([f"<p>General marketing paragraph number {i} with extra details.</p>" for i in range(400)])
    html = f"""
    <html><body>
      <h1>Acme Pricing</h1>
      {filler}
      <section>
        <h2>Team Tier</h2>
        <p>Team plan starts at $599/month for growing organizations.</p>
        <p>Leadership: Jane Doe, Founder & CEO.</p>
      </section>
    </body></html>
    """
    assert len(filler) > 12000
    cleaned = clean_html(html, "https://acme.ai/pricing", max_chars=12000)
    assert len(cleaned.clean_text) <= 12000
    assert "$599/month" in cleaned.clean_text
    assert "Jane Doe, Founder & CEO" in cleaned.clean_text
