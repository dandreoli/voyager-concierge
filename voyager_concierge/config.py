"""Typed runtime configuration for Voyager Concierge.

Supports both Google AI Studio (Gemini API via GOOGLE_API_KEY) and
Google Cloud Vertex AI via environment variables, plus persistent
DatabaseSessionService URLs and ADK context compaction thresholds.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Load local .env if present (safe no-op in CI / containers).
load_dotenv()


class VoyagerSettings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM backend configuration
    google_genai_use_vertexai: bool = Field(
        default=False,
        alias="GOOGLE_GENAI_USE_VERTEXAI",
        description="Set True to route requests through Vertex AI instead of AI Studio.",
    )
    google_api_key: str | None = Field(
        default=None,
        alias="GOOGLE_API_KEY",
        description="Gemini API key for Google AI Studio (never hardcoded).",
    )
    google_cloud_project: str | None = Field(
        default=None,
        alias="GOOGLE_CLOUD_PROJECT",
        description="GCP Project ID when using Vertex AI or Cloud DLP.",
    )
    google_cloud_location: str = Field(
        default="us-central1",
        alias="GOOGLE_CLOUD_LOCATION",
        description="GCP region when using Vertex AI.",
    )

    # Strategic Multi-Tier Model Routing (grounded on current Gemini 3.8 / 4 lineup)
    coordinator_model: str = Field(
        default="gemini-4-hydrogen",
        alias="VOYAGER_COORDINATOR_MODEL",
        description="Balanced workhorse model for root orchestration, memory, and HITL.",
    )
    fast_model: str = Field(
        default="gemini-3.8-flash",
        alias="VOYAGER_FAST_MODEL",
        description="Low-latency, cost-efficient model for parallel catalog research.",
    )
    reasoning_model: str = Field(
        default="gemini-4-neon",
        alias="VOYAGER_REASONING_MODEL",
        description="Frontier reasoning model for itinerary synthesis and budget critique.",
    )
    max_loop_iterations: int = Field(
        default=3,
        ge=1,
        le=10,
        alias="VOYAGER_MAX_LOOP_ITERATIONS",
        description="Maximum refinement cycles in the Draft-Critique loop.",
    )
    hitl_budget_threshold_eur: float = Field(
        default=500.0,
        ge=0.0,
        alias="VOYAGER_HITL_THRESHOLD_EUR",
        description="Booking total above which explicit Human-in-the-Loop approval is required.",
    )

    # Persistent Session Storage & Long-Term Memory
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./.adk/voyager_sessions.db",
        alias="SESSION_DB_URL",
        description=(
            "Async SQLAlchemy database URL for DatabaseSessionService "
            "(e.g. sqlite+aiosqlite:///... or postgresql+asyncpg://...)."
        ),
    )
    vertex_agent_engine_id: str | None = Field(
        default=None,
        alias="VERTEX_AGENT_ENGINE_ID",
        description="Optional Vertex AI Agent Engine ID for managed cloud sessions/memory.",
    )

    # History Compaction & Context Bloat Management
    compaction_interval: int = Field(
        default=4,
        gt=0,
        alias="VOYAGER_COMPACTION_INTERVAL",
        description="Number of user invocations before sliding-window event compaction runs.",
    )
    compaction_overlap: int = Field(
        default=1,
        ge=0,
        alias="VOYAGER_COMPACTION_OVERLAP",
        description="Overlap invocations retained across consecutive compactions.",
    )
    compaction_token_threshold: int = Field(
        default=12000,
        gt=0,
        alias="VOYAGER_COMPACTION_TOKEN_THRESHOLD",
        description="Prompt token threshold triggering post-invocation event compaction.",
    )
    compaction_event_retention: int = Field(
        default=6,
        ge=0,
        alias="VOYAGER_COMPACTION_EVENT_RETENTION",
        description="Number of recent raw events kept un-compacted after token compaction.",
    )

    # Observability & PII Protection
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        alias="LOG_LEVEL",
    )
    otel_service_name: str = Field(
        default="voyager-concierge",
        alias="OTEL_SERVICE_NAME",
    )
    otel_tracing_enabled: bool = Field(
        default=True,
        alias="OTEL_TRACING_ENABLED",
    )
    otel_exporter_otlp_endpoint: str | None = Field(
        default=None,
        alias="OTEL_EXPORTER_OTLP_ENDPOINT",
    )
    enable_cloud_dlp: bool = Field(
        default=False,
        alias="ENABLE_CLOUD_DLP",
        description="When True and GOOGLE_CLOUD_PROJECT is set, use Google Cloud DLP API.",
    )


@lru_cache(maxsize=1)
def get_settings() -> VoyagerSettings:
    """Return cached runtime settings."""
    return VoyagerSettings()
