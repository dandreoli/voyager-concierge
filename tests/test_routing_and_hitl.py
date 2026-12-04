"""Tests for Strategic Multi-Tier Model Routing and Human-in-the-Loop (HITL) hooks."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from google.adk.models import LlmRequest
from google.genai import types

from voyager_concierge.config import get_settings
from voyager_concierge.routing import (
    ModelTier,
    select_model_for_turn,
    strategic_model_router_callback,
)
from voyager_concierge.sub_agents import (
    activity_weather_researcher,
    budget_critic,
    flight_hotel_researcher,
    itinerary_drafter,
)
from voyager_concierge.tools import (
    commit_trip_booking,
    commit_trip_booking_tool,
    requires_booking_confirmation,
)


def _make_request(text: str) -> LlmRequest:
    return LlmRequest(
        contents=[types.Content(role="user", parts=[types.Part(text=text)])],
    )


def test_distinct_static_models_across_agent_roles() -> None:
    settings = get_settings()
    assert flight_hotel_researcher.model == settings.fast_model
    assert activity_weather_researcher.model == settings.fast_model
    assert itinerary_drafter.model == settings.reasoning_model
    assert budget_critic.model == settings.reasoning_model
    assert flight_hotel_researcher.model != itinerary_drafter.model


def test_dynamic_model_routing_across_complexity_tiers() -> None:
    settings = get_settings()

    # Simple preference turn -> FAST tier
    d_fast = select_model_for_turn(
        "voyager_concierge_root",
        "Remember that I am vegetarian.",
        {},
    )
    assert d_fast.tier == ModelTier.FAST
    assert d_fast.model_id == settings.fast_model

    # Standard trip planning -> COORDINATOR tier
    d_coord = select_model_for_turn(
        "voyager_concierge_root",
        "Plan a 3-night spring trip to Lisbon with a 950 EUR budget.",
        {},
    )
    assert d_coord.tier == ModelTier.COORDINATOR
    assert d_coord.model_id == settings.coordinator_model

    # High-complexity trade-off query -> REASONING tier
    d_reason = select_model_for_turn(
        "voyager_concierge_root",
        "Compare Lisbon vs Kyoto and optimize strict budget trade-offs for a family of 4.",
        {},
    )
    assert d_reason.tier == ModelTier.REASONING
    assert d_reason.model_id == settings.reasoning_model


def test_strategic_model_router_callback_mutates_llm_request_and_logs_state() -> None:
    settings = get_settings()
    ctx = SimpleNamespace(agent_name="voyager_concierge_root", state={})
    req = _make_request("Hi! What destinations do you support?")

    result = strategic_model_router_callback(ctx, req)  # type: ignore[arg-type]
    assert result is None
    assert req.model == settings.fast_model
    assert len(ctx.state["model_routing_decisions"]) == 1
    assert ctx.state["model_routing_decisions"][0]["tier"] == "fast"


def test_hitl_booking_pauses_then_handles_approval_and_rejection() -> None:
    assert commit_trip_booking_tool is not None
    assert requires_booking_confirmation("lisbon", "VY-LIS-101", "HT-LIS-01", 860.0) is True
    assert requires_booking_confirmation("lisbon", "VY-LIS-102", "HT-LIS-02", 250.0) is False

    # 1. Above threshold with no confirmation yet -> pauses via request_confirmation
    pending_ctx = SimpleNamespace(
        state={},
        tool_confirmation=None,
        request_confirmation=MagicMock(),
    )
    pending_res = commit_trip_booking(
        destination="lisbon",
        flight_id="VY-LIS-101",
        hotel_id="HT-LIS-01",
        total_eur=860.0,
        tool_context=pending_ctx,  # type: ignore[arg-type]
    )
    assert pending_res["status"] == "pending_human_approval"
    pending_ctx.request_confirmation.assert_called_once()
    assert pending_ctx.state["pending_hitl_booking"]["total_eur"] == 860.0

    # 2. Human rejects confirmation -> cancelled safely
    rejected_ctx = SimpleNamespace(
        state={"pending_hitl_booking": {"total_eur": 860.0}},
        tool_confirmation=SimpleNamespace(confirmed=False, payload=None),
        request_confirmation=MagicMock(),
    )
    rejected_res = commit_trip_booking(
        destination="lisbon",
        flight_id="VY-LIS-101",
        hotel_id="HT-LIS-01",
        total_eur=860.0,
        tool_context=rejected_ctx,  # type: ignore[arg-type]
    )
    assert rejected_res["status"] == "rejected_by_human"
    assert "confirmed_booking" not in rejected_ctx.state

    # 3. Human approves confirmation -> booked with human_verified=True
    approved_ctx = SimpleNamespace(
        state={},
        tool_confirmation=SimpleNamespace(confirmed=True, payload=None),
        request_confirmation=MagicMock(),
    )
    approved_res = commit_trip_booking(
        destination="lisbon",
        flight_id="VY-LIS-101",
        hotel_id="HT-LIS-01",
        total_eur=860.0,
        tool_context=approved_ctx,  # type: ignore[arg-type]
    )
    assert approved_res["status"] == "booked"
    assert approved_res["booking"]["human_verified"] is True
    assert approved_ctx.state["confirmed_booking"]["booking_reference"].startswith("SYN-")
