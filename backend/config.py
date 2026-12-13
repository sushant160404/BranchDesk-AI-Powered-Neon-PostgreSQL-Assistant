"""Central configuration. All secrets come from environment variables (.env)."""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    neon_api_key: str = Field(default="", alias="NEON_API_KEY")
    neon_org_id: str = Field(default="", alias="NEON_ORG_ID")
    neon_mcp_url: str = Field(default="https://mcp.neon.tech/mcp", alias="NEON_MCP_URL")
    frontend_url: str = Field(default="http://localhost:3000", alias="FRONTEND_URL")

    neon_api_base: str = "https://console.neon.tech/api/v2"
    http_timeout_seconds: float = 20.0
    agent_timeout_seconds: float = 120.0

    @property
    def cors_origins(self) -> list[str]:
        origins = {self.frontend_url.rstrip("/")}
        origins.add("http://localhost:3000")
        origins.add("http://127.0.0.1:3000")
        return sorted(o for o in origins if o)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def configure_logging() -> None:
    """Basic logging. Secrets are never logged anywhere in the codebase."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs full URLs at INFO; keep it quiet so query strings never leak.
    logging.getLogger("httpx").setLevel(logging.WARNING)
