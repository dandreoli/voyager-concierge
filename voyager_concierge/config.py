"""Typed runtime configuration for Voyager Concierge.

Supports both Google AI Studio (Gemini API via GOOGLE_API_KEY) and
Google Cloud Vertex AI via environment variables.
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
        description="GCP Project ID when using Vertex AI.",
    )
    google_cloud_location: str = Field(
        default="us-central1",
        alias="GOOGLE_CLOUD_LOCATION",
        description="GCP region when using Vertex AI.",
    )

    # Agent behavior
    model_name: str = Field(
        default="gemini-2.5-flash",
        alias="VOYAGER_MODEL",
        description="Default Gemini model used by agents.",
    )
    max_loop_iterations: int = Field(
        default=3,
        ge=1,
        le=10,
        alias="VOYAGER_MAX_LOOP_ITERATIONS",
        description="Maximum refinement cycles in the Draft-Critique loop.",
    )

    # Observability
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


@lru_cache(maxsize=1)
def get_settings() -> VoyagerSettings:
    """Return cached runtime settings."""
    return VoyagerSettings()
