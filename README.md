# AI Website Intelligence Agent

A production-ready full-stack application that accepts any public company domain, renders its JavaScript-heavy pages using **Playwright**, discovers relevant company pages (About, Company, Team, Contact, Products, Pricing), cleans the HTML with **BeautifulSoup**, extracts structured, evidence-backed company intelligence with the **Google Gemini API**, validates everything with **Pydantic**, persists reports as JSON, and visualizes them in a **React + TypeScript** dashboard.

---

## Architecture

```
ai-lead-enrichment-agent/
├── backend/
│   ├── app/
│   │   ├── config.py          # Environment-based Pydantic settings
│   │   ├── logging_config.py  # Structured logging
│   │   ├── schemas.py         # Pydantic models for requests, responses & LLM output
│   │   ├── apify_crawler.py   # Apify Website Content Crawler client (primary in hybrid mode)
│   │   ├── browser.py         # Playwright async Chromium client (fallback / Playwright-only mode)
│   │   ├── cleaner.py         # BeautifulSoup HTML cleaner & email/LinkedIn/link extractor
│   │   ├── scraper.py         # Domain normalization & relevant subpage discovery
│   │   ├── llm.py             # Gemini structured-output extractor with tenacity retries
│   │   ├── storage.py         # JSON report persistence & listing
│   │   ├── pipeline.py        # Orchestrates domain -> scrape -> clean -> LLM -> save
│   │   └── main.py            # FastAPI app, CORS, concurrency guard & API routes
│   └── tests/                 # Unit & integration tests (pytest)
├── frontend/                  # React + TypeScript + Vite dashboard (proxies /api -> :8000)
├── samples/                   # Sample JSON intelligence reports (postman.com, supabase.com, vapi.ai)
├── data/reports/              # Runtime JSON report storage
├── requirements.txt
├── .env.example
└── README.md
```

### Security & Engineering Guarantees
- **No frontend secrets:** `GEMINI_API_KEY` is loaded strictly on the backend via environment variables.
- **Evidence-only extraction:** Gemini is constrained by `response_schema=LLMCompanyIntelligence` and instructed never to invent missing fields; every extracted item cites `source_urls`.
- **Resilient error handling:** Handles invalid domains (`422`), page timeouts (fallback to `domcontentloaded`), HTTP 404/5xx errors, bot-protection/CAPTCHA blocks (`blocked=True` without bypassing), and LLM failures (`partial` report fallback with deterministic email/LinkedIn signals).
- **Concurrency & request limits:** Configurable `MAX_PAGES_PER_DOMAIN`, `PAGE_TIMEOUT_MS`, `MAX_CHARS_PER_PAGE`, `MAX_TOTAL_CHARS`, `REQUEST_DELAY_MS`, and `MAX_CONCURRENT_ANALYSES`.

---

## Hybrid Crawling (Apify + Playwright Fallback)

The backend supports two crawler modes controlled by `CRAWLER_MODE` in `.env`:

1. **`hybrid` (default when `APIFY_API_TOKEN` is set):**
   - Uses **Apify Website Content Crawler** (`apify~website-content-crawler`) as the primary crawler to fetch clean Markdown, page URLs, and metadata while respecting `max_pages` (`3`, `6`, or `10`).
   - Apify's optional AI summarization is **disabled** (`saveMarkdown=True`, `saveHtml=False`); all AI extraction is performed by your configured Gemini model.
   - If Apify fails, times out, or returns insufficient content (`< 200` chars), the pipeline logs a warning and **automatically falls back to Playwright + BeautifulSoup**.
2. **`playwright` (Playwright-only mode):**
   - Set `CRAWLER_MODE=playwright` in `.env` (or leave `APIFY_API_TOKEN` empty) to use local Playwright Chromium exclusively without calling Apify.

### Apify Setup & Cost Notes
1. Create an account at [apify.com](https://apify.com) and copy your **API Token** from **Settings → Integrations**.
2. Add to your `.env` (never commit `.env` or expose `APIFY_API_TOKEN` in the frontend):
   ```dotenv
   APIFY_API_TOKEN=your_apify_api_token_here
   CRAWLER_MODE=hybrid
   APIFY_TIMEOUT_SECS=120
   ```
3. **Cost:** Apify provides a monthly free tier (\$5/month in platform credits). `apify~website-content-crawler` bills based on compute units / pages crawled; keeping `max_pages` at `3`–`6` and disabling Apify's optional AI summarization keeps per-domain usage minimal.

---

## Setup & Running Locally

### 1. Backend Setup

```powershell
# Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install Python dependencies
pip install -r requirements.txt

# Install Playwright Chromium browser
playwright install chromium

# Configure environment variables
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY=your_actual_key
```

Run the FastAPI server:

```powershell
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Run backend tests:

```powershell
pytest backend/tests -v
```

### 2. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests to `http://localhost:8000`.

---

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Returns backend health, model name, Gemini connectivity, and Apify status |
| `POST` | `/api/analyze` | Body: `{"domain": "supabase.com", "max_pages": 6}` — runs the full pipeline and returns `CompanyIntelligenceReport` |
| `GET` | `/api/reports` | Lists saved JSON reports sorted newest-first |
| `GET` | `/api/reports/{report_id}` | Fetches a full saved report by ID |
| `GET` | `/api/reports/{report_id}/csv` | Downloads a saved report as CSV |
| `POST` | `/api/reports/{report_id}/retry-extraction` | Retries Gemini extraction using preserved scraped content without re-crawling |

---

## Sample Outputs

Pre-generated genuine sample intelligence reports for `postman.com`, `supabase.com`, and `vapi.ai` are included in `samples/`:
- `samples/output.json` & `samples/output.csv` (combined reports for all 3 domains)
- `samples/postman.com.json` & `samples/postman.com.csv`
- `samples/supabase.com.json` & `samples/supabase.com.csv`
- `samples/vapi.ai.json` & `samples/vapi.ai.csv`
