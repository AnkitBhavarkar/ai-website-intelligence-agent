"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

# Load .env from the absolute project root path so CWD never breaks env resolution
load_dotenv(dotenv_path=ENV_FILE, override=True)


class Settings(BaseSettings):
    """Centralized settings for the AI Website Intelligence Agent."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Gemini
    gemini_api_key: str = Field(default="", description="Google Gemini API key")
    gemini_model: str = Field(default="", description="Gemini model name from GEMINI_MODEL")
    gemini_timeout_ms: int = Field(default=30000, ge=5000, le=120000, description="Gemini HTTP timeout in ms")

    # Apify Hybrid Crawler
    apify_api_token: str = Field(default="", description="Apify API token (server-side only)")
    apify_actor_id: str = Field(default="apify~website-content-crawler")
    apify_timeout_secs: int = Field(default=120, ge=10, le=300)
    crawler_mode: str = Field(
        default="hybrid",
        description="hybrid (Apify primary + Playwright fallback) or playwright (Playwright-only)",
    )

    # Server
    host: str = Field(default="0.0.0.0")
    port: int = Field(default=8000)
    log_level: str = Field(default="INFO")
    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")

    # Scraping & limits
    max_pages_per_domain: int = Field(default=6, ge=1, le=15)
    page_timeout_ms: int = Field(default=20000, ge=3000, le=60000)
    max_chars_per_page: int = Field(default=20000, ge=1000, le=50000)
    max_total_chars: int = Field(default=64000, ge=5000, le=150000)
    request_delay_ms: int = Field(default=500, ge=0, le=10000)
    max_concurrent_analyses: int = Field(default=3, ge=1, le=10)

    # Storage
    reports_dir: Path = Field(default=Path("data/reports"))

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
