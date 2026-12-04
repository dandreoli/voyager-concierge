"""Session, Artifact, and Long-Term Memory wiring for Voyager Concierge.

Demonstrates ADK Context & Memory best practices:
- `InMemorySessionService` for multi-turn conversation state.
- `InMemoryMemoryService` for cross-session memory recall via `load_memory`.
- `InMemoryArtifactService` for storing exported Markdown itineraries.
- `persist_session_to_memory` after-agent callback to automatically index completed turns.
"""

from __future__ import annotations

import logging
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.artifacts import InMemoryArtifactService
from google.adk.memory import InMemoryMemoryService
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

logger = logging.getLogger("voyager_concierge.memory")

APP_NAME = "voyager_concierge"


async def persist_session_to_memory(
    callback_context: CallbackContext,
) -> types.Content | None:
    """After-agent callback that ingests the current session into ADK MemoryService.

    Gracefully skips if no MemoryService is configured on the active runner.
    """
    try:
        await callback_context.add_session_to_memory()
        logger.info(
            "Session persisted to long-term memory",
            extra={"agent_name": callback_context.agent_name},
        )
    except ValueError:
        # Runner was started without a MemoryService (e.g., minimal test harness).
        logger.debug("MemoryService not configured; skipping session persistence.")
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.warning("Failed to persist session to memory: %s", exc)
    return None


def build_runner(
    agent: BaseAgent,
    app_name: str = APP_NAME,
    session_service: InMemorySessionService | None = None,
    memory_service: InMemoryMemoryService | None = None,
    artifact_service: InMemoryArtifactService | None = None,
) -> Runner:
    """Create a fully wired ADK Runner with Session, Memory, and Artifact services."""
    return Runner(
        agent=agent,
        app_name=app_name,
        session_service=session_service or InMemorySessionService(),
        memory_service=memory_service or InMemoryMemoryService(),
        artifact_service=artifact_service or InMemoryArtifactService(),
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
