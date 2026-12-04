"""Tests for persistent DatabaseSessionService and context bloat compaction."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.sessions import DatabaseSessionService

from voyager_concierge.agent import app
from voyager_concierge.memory import (
    APP_NAME,
    build_runner,
    build_session_service,
    compact_pipeline_state_callback,
)


@pytest.mark.asyncio
async def test_database_session_service_persists_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "sessions.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    # Instance 1 writes session state & user-scoped preferences
    svc_writer = build_session_service(db_url=db_url)
    assert isinstance(svc_writer, DatabaseSessionService)
    await svc_writer.create_session(
        app_name=APP_NAME,
        user_id="traveler_42",
        session_id="sess_persist_1",
        state={
            "user:preferences": {"dietary": "vegetarian", "hotel_style": "boutique"},
            "budget_breakdown": {"total_eur": 860.0, "within_budget": True},
        },
    )

    # Instance 2 simulates a fresh process restart reading from the same DB
    svc_reader = build_session_service(db_url=db_url)
    restored = await svc_reader.get_session(
        app_name=APP_NAME,
        user_id="traveler_42",
        session_id="sess_persist_1",
    )
    assert restored is not None
    assert restored.state["user:preferences"]["dietary"] == "vegetarian"
    assert restored.state["budget_breakdown"]["total_eur"] == 860.0


def test_app_has_events_compaction_and_context_cache_configured() -> None:
    assert app.events_compaction_config is not None
    assert app.events_compaction_config.compaction_interval == 4
    assert app.events_compaction_config.overlap_size == 1
    assert app.events_compaction_config.token_threshold == 12000
    assert app.events_compaction_config.event_retention_size == 6
    assert app.context_cache_config is not None
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True


def test_compact_pipeline_state_trims_bloat_after_approval() -> None:
    long_blob = "FLIGHT_OPTION " * 120  # > 600 chars
    ctx = SimpleNamespace(
        agent_name="trip_planning_pipeline",
        state={
            "current_itinerary": "# Day 1: Lisbon",
            "itinerary_approved": True,
            "transport_and_stay_research": long_blob,
            "activities_and_weather_research": long_blob,
            "critic_feedback": "Detailed intermediate revision notes...",
        },
    )
    compact_pipeline_state_callback(ctx)  # type: ignore[arg-type]
    assert len(ctx.state["transport_and_stay_research"]) < len(long_blob)
    assert ctx.state["transport_and_stay_research"].endswith("...[compacted]...")
    assert ctx.state["critic_feedback"] == "[compacted: itinerary approved]"


def test_build_runner_defaults_to_persistent_database_session(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'runner.db'}"
    runner = build_runner(db_url=db_url)
    assert isinstance(runner.session_service, DatabaseSessionService)
