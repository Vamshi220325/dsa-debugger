"""Settings, read from environment variables (or a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    # LLM: any OpenAI-compatible endpoint. Defaults point at Gemini.
    llm_base_url: str = os.getenv(
        "LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "gemini-3.5-flash")
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))

    # Code execution: "judge0" (sandboxed, recommended) or "local" (dev only).
    executor: str = os.getenv("EXECUTOR", "local")
    judge0_url: str = os.getenv("JUDGE0_URL", "http://localhost:2358")

    # Agent budgets: hard limits so a run can never loop forever or burn money.
    stress_tests: int = _int("STRESS_TESTS", 300)
    max_oracle_attempts: int = _int("MAX_ORACLE_ATTEMPTS", 3)
    max_generator_attempts: int = _int("MAX_GENERATOR_ATTEMPTS", 3)
    max_fix_attempts: int = _int("MAX_FIX_ATTEMPTS", 2)
    max_diagnose_tool_calls: int = _int("MAX_DIAGNOSE_TOOL_CALLS", 6)

    # Service
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://dsa:dsa@localhost:5432/dsa_debugger"
    )
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    rate_limit_per_hour: int = _int("RATE_LIMIT_PER_HOUR", 20)
    cache_ttl_s: int = _int("CACHE_TTL_S", 7 * 24 * 3600)
    checkpoint_db: str = os.getenv("CHECKPOINT_DB", "checkpoints.sqlite")

    extra: dict = field(default_factory=dict)


settings = Settings()
