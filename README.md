# 🚀 [AI Website Intelligence Agent](https://ai-website-intelligence-agent-1.onrender.com/)

<p align="center">
  <strong>Autonomous Website Crawling • AI-Powered Extraction • Structured Company Intelligence</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-blue?logo=python" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi" />
  <img src="https://img.shields.io/badge/React-TypeScript-61DAFB?logo=react" />
  <img src="https://img.shields.io/badge/AI-Gemini-4285F4?logo=google" />
  <img src="https://img.shields.io/badge/Crawler-Apify-orange" />
  <img src="https://img.shields.io/badge/Browser-Playwright-2EAD33?logo=playwright" />
</p>

---

## 📌 Overview

A production-ready full-stack application that accepts any public company domain, crawls its website, discovers relevant company pages, processes website content, and extracts structured business intelligence using the Google Gemini API.

The application uses **Apify as the primary website crawler** and **Playwright as a fallback**, processes content using **BeautifulSoup**, validates AI-generated information using **Pydantic**, and presents the results through a **React + TypeScript dashboard**.

### ✨ Key Features

- 🌐 Automated website crawling and relevant subpage discovery.
- 🤖 AI-powered company intelligence extraction using Gemini.
- 🔄 Hybrid crawling with Apify and Playwright fallback.
- 🧹 HTML cleaning and content preprocessing.
- 📊 Structured company reports with confidence scores.
- 📧 Public email and LinkedIn URL extraction.
- 🛡️ Error handling, retry logic, and partial report support.
- 💾 JSON report persistence and CSV export.
- 🖥️ Interactive React dashboard with saved reports.
- 🧪 Backend unit and integration tests.

---

# 🏗️ Architecture

## 1. High-Level Data Flow

The application follows a modular pipeline architecture. Each component performs a specific task, from accepting the company domain to generating the final structured intelligence report.

```mermaid
flowchart TD
    A(["👤 User enters company domain"]) --> B["⚛️ React Dashboard"]
    B --> C["⚡ FastAPI Backend"]
    C --> D["⚙️ Analysis Pipeline"]

    D --> E["🌐 Apify Website Crawler"]
    E --> F{"Crawling successful?"}

    F -->|Yes| G["Extract Markdown and Metadata"]
    F -->|No / Timeout / Insufficient Content| H["🎭 Playwright Fallback"]

    H --> I["BeautifulSoup HTML Processing"]
    I --> J["Clean Website Content"]
    G --> J

    J --> K["🧠 Gemini API"]
    K --> L["Structured Company Intelligence"]
    L --> M["✅ Pydantic Validation"]

    M --> N["📄 Generate Intelligence Report"]
    N --> O[("💾 JSON Report Storage")]
    N --> P["📊 CSV Export"]
    O --> B

    style A fill:#2563eb,color:#fff
    style C fill:#009688,color:#fff
    style K fill:#4285f4,color:#fff
    style M fill:#16a34a,color:#fff
    style O fill:#64748b,color:#fff
```

## 2. Step-by-Step Execution Flow

| Step | Component | Responsibility |
|---|---|---|
| 01 | React Frontend | Accepts company domain and page limit. |
| 02 | FastAPI | Receives and validates the analysis request. |
| 03 | Analysis Pipeline | Coordinates the complete processing workflow. |
| 04 | Apify | Crawls relevant website pages and retrieves Markdown content. |
| 05 | Playwright | Provides browser-based crawling fallback when Apify fails or returns insufficient content. |
| 06 | BeautifulSoup | Cleans HTML and extracts useful content and deterministic signals. |
| 07 | Gemini API | Extracts structured company intelligence from processed content. |
| 08 | Pydantic | Validates the extracted data against defined schemas. |
| 09 | Storage | Saves generated reports as JSON. |
| 10 | Dashboard | Displays reports and provides JSON/CSV export options. |

## 3. Project Structure

```text
ai-lead-enrichment-agent/
│
├── backend/
│   ├── app/
│   │   ├── config.py
│   │   ├── logging_config.py
│   │   ├── schemas.py
│   │   ├── apify_crawler.py
│   │   ├── browser.py
│   │   ├── cleaner.py
│   │   ├── scraper.py
│   │   ├── llm.py
│   │   ├── storage.py
│   │   ├── pipeline.py
│   │   └── main.py
│   │
│   └── tests/
│
├── frontend/
│   └── React + TypeScript + Vite
│
├── samples/
│   ├── output.json
│   ├── output.csv
│   ├── postman.com.json
│   ├── supabase.com.json
│   └── vapi.ai.json
│
├── data/
│   └── reports/
│
├── requirements.txt
├── .env.example
└── README.md
```

### 🔧 Backend Component Responsibilities

| File | Responsibility |
|---|---|
| `config.py` | Environment-based application configuration. |
| `logging_config.py` | Structured application logging. |
| `schemas.py` | Pydantic request, response, and LLM output models. |
| `apify_crawler.py` | Apify Website Content Crawler integration. |
| `browser.py` | Playwright async Chromium browser client. |
| `cleaner.py` | HTML cleaning and email/LinkedIn/link extraction. |
| `scraper.py` | Domain normalization and relevant subpage discovery. |
| `llm.py` | Gemini structured-output extraction and retry logic. |
| `storage.py` | JSON report persistence and listing. |
| `pipeline.py` | Orchestrates crawling, processing, extraction, and saving. |
| `main.py` | FastAPI application, CORS, concurrency control, and API routes. |

---

## 🔄 Hybrid Crawling: Apify + Playwright

The backend supports two crawling modes controlled by `CRAWLER_MODE` in the `.env` file.

### Hybrid Crawling Workflow

```mermaid
flowchart TD
    A["Website Analysis Request"] --> B["Apify Crawler"]
    B --> C{"Sufficient Content?"}
    C -->|Yes| D["Use Retrieved Markdown"]
    C -->|No / Timeout / Error| E["Playwright Browser Fallback"]
    E --> F["BeautifulSoup HTML Cleaning"]
    F --> G["Prepared Website Content"]
    D --> G
    G --> H["Continue to Gemini Extraction"]

    style B fill:#f59e0b,color:#111
    style E fill:#16a34a,color:#fff
    style H fill:#4285f4,color:#fff
```

### 1. Hybrid Mode (Default)

When `APIFY_API_TOKEN` is configured:

- Uses **Apify Website Content Crawler** (`apify~website-content-crawler`) as the primary crawler.
- Retrieves clean Markdown, page URLs, and metadata.
- Respects the selected page limits: 3, 6, or 10.
- Disables Apify's optional AI summarization (`saveMarkdown=True`, `saveHtml=False`).
- Falls back to Playwright and BeautifulSoup if Apify fails, times out, or returns insufficient content (`< 200` characters).

All AI extraction is handled by the configured Gemini model.

### 2. Playwright-Only Mode

Set the following in `.env`:

```dotenv
CRAWLER_MODE=playwright
```

This mode uses local Playwright Chromium without calling Apify.

### Apify Setup & Cost Notes

1. Create an account at [Apify](https://apify.com).
2. Navigate to Settings → Integrations.
3. Copy your API token.
4. Add the token to `.env`.

```dotenv
APIFY_API_TOKEN=your_apify_api_token_here
CRAWLER_MODE=hybrid
APIFY_TIMEOUT_SECS=120
```

**Cost considerations:**

Apify usage depends on crawler compute consumption and pages crawled. Check the current Apify pricing and free-credit terms before running large crawls. Keeping page limits at 3–6 helps control usage.

---

## 🧠 AI Extraction Pipeline

The application uses the Google Gemini API to extract structured, evidence-backed company information from processed website content.

### Extracted Intelligence

| Field | Description |
|---|---|
| Company Overview | Concise two-sentence company description. |
| Products & Services | Main products and services offered. |
| Target Audience / ICP | Intended customers and user segments. |
| Business Model | Identifiable business model. |
| Pricing Information | Publicly available pricing details. |
| Contact Points | Public company email addresses. |
| LinkedIn URLs | Discoverable LinkedIn profile and company URLs. |
| Leadership | Founders, executives, and team members when available. |
| Confidence Score | Estimated quality and completeness of extracted information. |
| Source URLs | Evidence pages supporting extracted information. |

### Structured Output Validation

The Gemini extractor uses a Pydantic response schema (`LLMCompanyIntelligence`) to maintain a consistent output structure.

The extraction prompt instructs the model not to invent missing information. Extracted information is associated with source URLs wherever available.

---

## 🛡️ Security & Engineering Guarantees

### Security

- **No frontend secrets:** `GEMINI_API_KEY` is loaded on the backend through environment variables.
- **API token protection:** Apify credentials are never exposed in frontend code.
- **Evidence-based extraction:** The LLM is instructed to avoid inventing unavailable information.
- **Source tracking:** Extracted information can include supporting source URLs.

### Error Handling & Resilience

- Invalid domains return HTTP `422`.
- Page timeouts use a fallback navigation strategy (`domcontentloaded`).
- HTTP 404 and 5xx errors are handled.
- Bot-protection and CAPTCHA blocks are recorded without bypass attempts.
- Gemini API failures can produce partial reports with deterministic email and LinkedIn signals.
- Temporary API failures use retry logic where applicable.
- One failed website analysis should not crash the entire application workflow.

### Configurable Limits

The following settings help control resource usage and crawling behavior:

- `MAX_PAGES_PER_DOMAIN`
- `PAGE_TIMEOUT_MS`
- `MAX_CHARS_PER_PAGE`
- `MAX_TOTAL_CHARS`
- `REQUEST_DELAY_MS`
- `MAX_CONCURRENT_ANALYSES`

---

## ⚙️ Setup & Running Locally

### Prerequisites

- Python 3.12+
- Node.js and npm
- Google Gemini API key
- Apify API token (optional for Playwright-only mode)

### 1. Clone Repository

```bash
git clone https://github.com/AnkitBhavarkar/ai-website-intelligence-agent.git

cd ai-website-intelligence-agent
```

### 2. Backend Setup

```powershell
# Create virtual environment
python -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install Python dependencies
pip install -r requirements.txt

# Install Playwright Chromium
playwright install chromium

# Create environment file
Copy-Item .env.example .env
```

Configure your `.env` file:

```dotenv
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

APIFY_API_TOKEN=your_apify_api_token
CRAWLER_MODE=hybrid
APIFY_TIMEOUT_SECS=120
```

Use only the environment variables supported by your actual `.env.example`.

### 3. Start Backend

```powershell
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend API documentation:

```text
http://localhost:8000/docs
```

### 4. Frontend Setup

Open a separate terminal:

```powershell
cd frontend

npm install

npm run dev
```

Open the application:

```text
http://localhost:5173
```

The Vite development server proxies `/api/*` requests to the FastAPI backend on port `8000`.

### 5. Run Backend Tests

```powershell
pytest backend/tests -v
```

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Backend health, model name, Gemini connectivity, and Apify status. |
| `POST` | `/api/analyze` | Runs the complete website analysis pipeline. |
| `GET` | `/api/reports` | Lists saved JSON reports, newest first. |
| `GET` | `/api/reports/{report_id}` | Retrieves a saved report. |
| `GET` | `/api/reports/{report_id}/csv` | Exports a saved report as CSV. |
| `POST` | `/api/reports/{report_id}/retry-extraction` | Retries Gemini extraction using preserved scraped content without re-crawling. |

### Example Analysis Request

```json
{
  "domain": "supabase.com",
  "max_pages": 6
}
```

---

## 📂 Sample Outputs

The repository includes sample intelligence reports for all three required test domains.

| Domain | JSON Report | CSV Report |
|---|---|---|
| Postman | `samples/postman.com.json` | `samples/postman.com.csv` |
| Supabase | `samples/supabase.com.json` | `samples/supabase.com.csv` |
| Vapi | `samples/vapi.ai.json` | `samples/vapi.ai.csv` |

Combined outputs:

- `samples/output.json`
- `samples/output.csv`

These files demonstrate the structured report format generated by the application. Each report may contain complete or partial extraction results depending on website accessibility and LLM availability.

---

## 🧪 Testing

The backend includes unit and integration tests covering key application components.

Run the test suite:

```bash
pytest backend/tests -v
```

Tests cover areas such as:

- Domain validation.
- Content processing.
- Crawling behavior.
- Gemini extraction and retry handling.
- Partial report generation.
- API request and response behavior.

---

## 🎯 Assignment Test Domains

The application was designed and tested against the three domains specified in the SoftwareBrio assignment:

```text
postman.com
supabase.com
vapi.ai
```

---

## 👨‍💻 Author

**Ankit Bhavarkar**

AI Agent Developer | Automation Engineer

GitHub: [AnkitBhavarkar](https://github.com/AnkitBhavarkar)

---

<p align="center">
  <strong>Built with Python, FastAPI, React, Apify, Playwright, BeautifulSoup, and Google Gemini.</strong>
</p>
