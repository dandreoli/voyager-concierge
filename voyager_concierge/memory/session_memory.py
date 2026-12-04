"""Persistent Session, Context Compaction, Artifact, and Long-Term Memory wiring.

Demonstrates ADK Context & Memory best practices:
- Persistent `DatabaseSessionService` (SQLite/PostgreSQL/Spanner via SQLAlchemy async engine)
  or managed `VertexAiSessionService` in cloud deployments — surviving restarts.
- Automatic conversation history compaction (`EventsCompactionConfig`) + intermediate
  state compaction (`compact_pipeline_state_callback`) to prevent context bloat.
- Long-term episodic memory consolidation via async `persist_session_to_memory` callback
  (`InMemoryMemoryService` locally or `VertexAiMemoryBankService` on GCP).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps.app import App
from google.adk.artifacts import BaseArtifactService, InMemoryArtifactService
from google.adk.memory import (
    BaseMemoryService,
    InMemoryMemoryService,
    VertexAiMemoryBankService,
)
from google.adk.runners import Runner
from google.adk.sessions import (
    BaseSessionService,
    DatabaseSessionService,
    VertexAiSessionService,
)
from google.genai import types

from voyager_concierge.config import get_settings
from voyager_concierge.observability.pii_redactor import get_pii_redactor

logger = logging.getLogger("voyager_concierge.memory")

APP_NAME = "voyager_concierge"
_MAX_COMPACTED_RESEARCH_CHARS = 600


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    """Create parent directory if `db_url` points to a local file-backed SQLite DB."""
    prefixes = ("sqlite+aiosqlite:///", "sqlite:///")
    for prefix in prefixes:
        if db_url.startswith(prefix):
            raw_path = db_url[len(prefix) :].split("?", maxsplit=1)[0]
            if raw_path and raw_path != ":memory:":
                Path(raw_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
            break


def build_session_service(db_url: str | None = None) -> BaseSessionService:
    """Instantiate a persistent session backend (DatabaseSessionService or Vertex AI)."""
    settings = get_settings()
    if settings.vertex_agent_engine_id and settings.google_cloud_project:
        logger.info(
            "Using managed VertexAiSessionService",
            extra={"agent_engine_id": settings.vertex_agent_engine_id},
        )
        return VertexAiSessionService(
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
            agent_engine_id=settings.vertex_agent_engine_id,
        )

    effective_url = db_url or settings.session_db_url
    _ensure_sqlite_parent_dir(effective_url)
    logger.info("Using persistent DatabaseSessionService", extra={"db_url": effective_url})
    return DatabaseSessionService(db_url=effective_url)


def build_memory_service() -> BaseMemoryService:
    """Instantiate long-term episodic memory (Vertex AI Memory Bank or local index)."""
    settings = get_settings()
    if settings.vertex_agent_engine_id and settings.google_cloud_project:
        return VertexAiMemoryBankService(
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
            agent_engine_id=settings.vertex_agent_engine_id,
        )
    return InMemoryMemoryService()


def compact_pipeline_state_callback(
    callback_context: CallbackContext,
) -> types.Content | None:
    """After-agent callback that compacts verbose intermediate research state.

    Once `trip_planning_pipeline` finishes and an itinerary draft exists, raw research
    dumps and intermediate critic notes are truncated/cleared so follow-up turns do not
    suffer from state-template context bloat.
    """
    state = callback_context.state
    if not state.get("current_itinerary"):
        return None

    compacted_keys: list[str] = []
    for key in ("transport_and_stay_research", "activities_and_weather_research"):
        val = state.get(key)
        if isinstance(val, str) and len(val) > _MAX_COMPACTED_RESEARCH_CHARS:
            state[key] = val[:_MAX_COMPACTED_RESEARCH_CHARS] + "\n...[compacted]..."
            compacted_keys.append(key)

    if state.get("itinerary_approved") and state.get("critic_feedback"):
        state["critic_feedback"] = "[compacted: itinerary approved]"
        compacted_keys.append("critic_feedback")

    if compacted_keys:
        logger.info(
            "Compacted intermediate session state keys",
            extra={"agent_name": callback_context.agent_name, "compacted_keys": compacted_keys},
        )
    return None


async def persist_session_to_memory(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Async after-agent callback scrubbing PII before consolidating into MemoryService."""
    redactor = get_pii_redactor()
    state = getattr(callback_context, "state", None)
    if state is not None:
        for key in ("user:preferences", "current_itinerary"):
            val = state.get(key)
            if val is not None:
                state[key] = redactor.scrub_payload(val)

    session = getattr(callback_context, "session", None)
    events = getattr(session, "events", None) if session is not None else None
    if events:
        for ev in events:
            if getattr(ev, "content", None) and getattr(ev.content, "parts", None):
                for part in ev.content.parts:
                    if getattr(part, "text", None):
                        part.text = redactor.redact_text(part.text).redacted_text

    try:
        await callback_context.add_session_to_memory()
        logger.info(
            "Session scrubbed and persisted to long-term memory",
            extra={"agent_name": callback_context.agent_name},
        )
    except ValueError:
        logger.debug("MemoryService not configured; skipping session persistence.")
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning("Failed to persist session to memory: %s", exc)
    return None


def build_runner(
    agent_or_app: BaseAgent | App | None = None,
    app_name: str = APP_NAME,
    db_url: str | None = None,
    session_service: BaseSessionService | None = None,
    memory_service: BaseMemoryService | None = None,
    artifact_service: BaseArtifactService | None = None,
) -> Runner:
    """Create a production-wired ADK Runner with persistent DB sessions & compaction."""
    resolved_session_service = session_service or build_session_service(db_url=db_url)
    resolved_memory_service = memory_service or build_memory_service()
    resolved_artifact_service = artifact_service or InMemoryArtifactService()

    if agent_or_app is None:
        from voyager_concierge.agent import app as default_app

        agent_or_app = default_app

    if isinstance(agent_or_app, App):
        return Runner(
            app=agent_or_app,
            session_service=resolved_session_service,
            memory_service=resolved_memory_service,
            artifact_service=resolved_artifact_service,
        )

    return Runner(
        agent=agent_or_app,
        app_name=app_name,
        session_service=resolved_session_service,
        memory_service=resolved_memory_service,
        artifact_service=resolved_artifact_service,
    )


async def run_concierge_turn(
    runner: Runner,
    user_id: str,
    session_id: str,
    message: str,
) -> dict[str, Any]:
    """Send a single user message through the Runner and return the final text + state."""
    existing = await runner.session_service.get_session(
        app_name=runner.app_name,
        user_id=user_id,
        session_id=session_id,
    )
    if existing is None:
        await runner.session_service.create_session(
            app_name=runner.app_name,
            user_id=user_id,
            session_id=session_id,
        )

    user_content = types.Content(role="user", parts=[types.Part(text=message)])
    final_text = ""

    async for event in runner.run_async(
        user_id=user_id,
        session_id=session_id,
        new_message=user_content,
    ):
        if event.is_final_response() and event.content and event.content.parts:
            text_parts = [p.text for p in event.content.parts if p.text]
            if text_parts:
                final_text = "\n".join(text_parts)

    updated_session = await runner.session_service.get_session(
        app_name=runner.app_name,
        user_id=user_id,
        session_id=session_id,
    )
    return {
        "response": final_text,
        "state": dict(updated_session.state) if updated_session else {},
    }
