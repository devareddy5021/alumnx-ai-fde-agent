"""Application configuration loaded strictly from environment variables."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List

from dotenv import load_dotenv

load_dotenv()


DEFAULT_PRICING: Dict[str, Dict[str, float]] = {
    "gemini-3.1-flash-lite": {"input": 0.25, "output": 1.50},
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
    "gemini-3.5-flash": {"input": 0.50, "output": 3.00},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
    "gemini-embedding-2": {"input": 0.20, "output": 0.0},
    "gemini-embedding-001": {"input": 0.15, "output": 0.0},
    "text-embedding-004": {"input": 0.025, "output": 0.0},
}


def _parse_bool(val: str | None, default: bool = False) -> bool:
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _parse_pricing() -> Dict[str, Dict[str, float]]:
    pricing = {k: dict(v) for k, v in DEFAULT_PRICING.items()}
    raw = os.getenv("MODEL_PRICING_JSON", "").strip()
    if raw:
        try:
            overrides = json.loads(raw)
            if isinstance(overrides, dict):
                for model_id, rates in overrides.items():
                    if isinstance(rates, dict):
                        pricing[model_id] = {
                            "input": float(rates.get("input", 0.0)),
                            "output": float(rates.get("output", 0.0)),
                        }
        except (ValueError, TypeError):
            pass
    return pricing


@dataclass(frozen=True)
class Settings:
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    demo_mode: bool = field(default_factory=lambda: _parse_bool(os.getenv("DEMO_MODE"), False))
    jwt_secret: str = field(
        default_factory=lambda: os.getenv("JWT_SECRET", "dev-only-change-in-production-secret")
    )
    jwt_expire_hours: int = field(default_factory=lambda: int(os.getenv("JWT_EXPIRE_HOURS", "24")))
    cors_origins: List[str] = field(
        default_factory=lambda: [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
            if o.strip()
        ]
    )
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "5")))
    rate_limit_per_minute: int = field(
        default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
    )

    admin_email: str = field(
        default_factory=lambda: os.getenv("ADMIN_EMAIL", "admin@alumnx-demo.local").lower().strip()
    )
    admin_password: str = field(
        default_factory=lambda: os.getenv("ADMIN_PASSWORD", "")
    )

    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL",
            "sqlite:////tmp/alumnx_agent.db" if os.getenv("VERCEL") else "sqlite:///./alumnx_agent.db",
        )
    )

    gemini_api_key: str = field(
        default_factory=lambda: (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("GEMINI_FDE_TALENT_HUNT_KEY", "").strip()
        )
    )
    gemini_base_url: str = field(
        default_factory=lambda: (
            os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
            .strip()
            .rstrip("/")
        )
    )
    gemini_model_id: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL_ID", "gemini-3.1-flash-lite").strip()
    )
    gemini_embed_model_id: str = field(
        default_factory=lambda: os.getenv("GEMINI_EMBED_MODEL_ID", "gemini-embedding-2").strip()
    )
    gemini_embed_dimensions: int = field(
        default_factory=lambda: int(os.getenv("GEMINI_EMBED_DIMENSIONS", "768"))
    )
    gemini_thinking_level: str = field(
        default_factory=lambda: os.getenv("GEMINI_THINKING_LEVEL", "minimal").strip().lower()
    )
    model_pricing: Dict[str, Dict[str, float]] = field(default_factory=_parse_pricing)
    usd_to_inr_rate: float = field(
        default_factory=lambda: float(os.getenv("USD_TO_INR_RATE", "93.66"))
    )

    alumnx_mcp_url: str = field(default_factory=lambda: os.getenv("ALUMNX_MCP_URL", "").strip())
    mcp_timeout_seconds: float = field(
        default_factory=lambda: float(os.getenv("MCP_TIMEOUT_SECONDS", "8"))
    )

    alumnx_kb_doc_url: str = field(
        default_factory=lambda: os.getenv("ALUMNX_KB_DOC_URL", "").strip()
    )
    kb_min_relevance_score: float = field(
        default_factory=lambda: float(os.getenv("KB_MIN_RELEVANCE_SCORE", "0.28"))
    )
    kb_top_k: int = field(default_factory=lambda: int(os.getenv("KB_TOP_K", "5")))
    history_window_turns: int = field(
        default_factory=lambda: int(os.getenv("HISTORY_WINDOW_TURNS", "6"))
    )

    # Optional LangSmith observability (never replaces the llm_calls DB ledger)
    langsmith_tracing: bool = field(
        default_factory=lambda: _parse_bool(os.getenv("LANGSMITH_TRACING"), False)
    )
    langsmith_api_key: str = field(
        default_factory=lambda: os.getenv("LANGSMITH_API_KEY", "").strip()
    )
    langsmith_project: str = field(
        default_factory=lambda: os.getenv("LANGSMITH_PROJECT", "alumnx-ai-fde-agent").strip()
    )
    langsmith_endpoint: str = field(
        default_factory=lambda: os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").strip()
    )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql") or self.database_url.startswith(
            "postgres://"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
