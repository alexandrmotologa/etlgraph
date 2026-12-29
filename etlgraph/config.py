"""Runtime configuration and hard safety bounds for etlgraph."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

MAX_UPLOAD_BYTES = 1_048_576  # 1 MB
MAX_ROWS = 500
MAX_COLUMNS = 30
DEFAULT_CONFIDENCE_THRESHOLD = 0.85
MAX_PAGE_LIMIT = 100
DEFAULT_PAGE_LIMIT = 25


def _default_sqlite_path() -> str:
    env_path = os.getenv("ETLGRAPH_SQLITE_PATH", "").strip()
    if env_path:
        return env_path
    if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return str(Path(tempfile.gettempdir()) / "etlgraph.db")
    return str(Path("data") / "etlgraph.db")


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_service_role_key: str
    sqlite_path: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    cors_origins: tuple[str, ...]
    rate_limit_per_min: int
    confidence_threshold: float

    @property
    def uses_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key)


def get_settings() -> Settings:
    raw_origins = os.getenv(
        "ETLGRAPH_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    )
    origins = tuple(item.strip() for item in raw_origins.split(",") if item.strip())

    try:
        rate_limit = max(1, int(os.getenv("ETLGRAPH_RATE_LIMIT_PER_MIN", "60")))
    except ValueError:
        rate_limit = 60

    try:
        threshold = float(
            os.getenv("ETLGRAPH_CONFIDENCE_THRESHOLD", str(DEFAULT_CONFIDENCE_THRESHOLD))
        )
        threshold = min(1.0, max(0.5, threshold))
    except ValueError:
        threshold = DEFAULT_CONFIDENCE_THRESHOLD

    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        sqlite_path=_default_sqlite_path(),
        llm_api_key=os.getenv("ETLGRAPH_LLM_API_KEY", "").strip(),
        llm_base_url=os.getenv("ETLGRAPH_LLM_BASE_URL", "https://api.openai.com/v1")
        .strip()
        .rstrip("/"),
        llm_model=os.getenv("ETLGRAPH_LLM_MODEL", "gpt-4o-mini").strip(),
        cors_origins=origins,
        rate_limit_per_min=rate_limit,
        confidence_threshold=threshold,
    )
