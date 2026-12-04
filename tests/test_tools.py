"""Unit tests for synthetic travel and stateful planning tools."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from voyager_concierge.tools import (
    calculate_trip_budget,
    exit_loop,
    export_itinerary_artifact,
    get_weather_forecast,
    save_user_preference,
    search_activities,
    search_flights,
    search_hotels,
)


def _make_fake_tool_context() -> SimpleNamespace:
    return SimpleNamespace(
        agent_name="test_agent",
        state={},
        actions=SimpleNamespace(escalate=False),
        save_artifact=AsyncMock(return_value=1),
    )


def test_search_flights_returns_sorted_options() -> None:
    result = search_flights(destination="Lisbon", origin="MIL")
    assert result["status"] == "ok"
    assert result["count"] == 2
    prices = [f["price_eur"] for f in result["flights"]]
    assert prices == sorted(prices)


def test_search_flights_direct_only_and_price_cap() -> None:
    result = search_flights(destination="lisbon", origin="MIL", direct_only=True, max_price_eur=200)
    assert result["status"] == "ok"
    assert result["count"] == 1
    assert result["flights"][0]["stops"] == 0


def test_search_flights_unsupported_destination_returns_structured_error() -> None:
    result = search_flights(destination="Atlantis")
    assert result["status"] == "error"
    assert result["error_code"] == "UNSUPPORTED_DESTINATION"
    assert "lisbon" in result["supported_destinations"]


def test_search_hotels_computes_total_stay() -> None:
    result = search_hotels(destination="kyoto", nights=4, style="boutique")
    assert result["status"] == "ok"
    assert result["count"] == 1
    hotel = result["hotels"][0]
    assert hotel["total_stay_eur"] == hotel["nightly_rate_eur"] * 4


def test_search_hotels_invalid_nights_returns_error() -> None:
    result = search_hotels(destination="lisbon", nights=0)
    assert result["status"] == "error"
    assert result["error_code"] == "INVALID_PARAMETER"


def test_search_activities_ranks_dietary_preference_first() -> None:
    result = search_activities(
        destination="lisbon",
        interests=["food"],
        dietary_preference="vegetarian",
    )
    assert result["status"] == "ok"
    assert result["count"] >= 1
    assert "vegetarian" in result["activities"][0]["tags"]


def test_get_weather_forecast_valid_and_invalid_season() -> None:
    ok = get_weather_forecast(destination="reykjavik", season="winter")
    assert ok["status"] == "ok"
    assert ok["weather"]["avg_low_c"] < 0

    err = get_weather_forecast(destination="reykjavik", season="monsoon")
    assert err["status"] == "error"
    assert err["error_code"] == "INVALID_SEASON"


def test_calculate_trip_budget_persists_state_and_detects_overbudget() -> None:
    ctx = _make_fake_tool_context()
    under = calculate_trip_budget(
        flight_cost_eur=165.0,
        hotel_nightly_eur=135.0,
        nights=3,
        daily_food_eur=40.0,
        activities_total_eur=90.0,
        target_budget_eur=1000.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert under["status"] == "ok"
    assert under["budget"]["within_budget"] is True
    assert under["budget"]["total_eur"] == 165.0 + 405.0 + 160.0 + 90.0
    assert ctx.state["budget_breakdown"]["total_eur"] == 820.0

    over = calculate_trip_budget(
        flight_cost_eur=890.0,
        hotel_nightly_eur=185.0,
        nights=4,
        daily_food_eur=50.0,
        activities_total_eur=100.0,
        target_budget_eur=1000.0,
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert over["budget"]["within_budget"] is False
    assert over["budget"]["delta_eur"] < 0


def test_save_user_preference_uses_user_scope() -> None:
    ctx = _make_fake_tool_context()
    res1 = save_user_preference("dietary", "vegetarian", ctx)  # type: ignore[arg-type]
    res2 = save_user_preference("hotel_style", "boutique", ctx)  # type: ignore[arg-type]

    assert res1["status"] == "ok"
    assert res2["all_preferences"] == {"dietary": "vegetarian", "hotel_style": "boutique"}
    assert ctx.state["user:preferences"] == {"dietary": "vegetarian", "hotel_style": "boutique"}


def test_exit_loop_sets_escalate_flag() -> None:
    ctx = _make_fake_tool_context()
    res = exit_loop("Within budget and matches preferences", ctx)  # type: ignore[arg-type]
    assert res["status"] == "approved"
    assert ctx.actions.escalate is True
    assert ctx.state["itinerary_approved"] is True


@pytest.mark.asyncio
async def test_export_itinerary_artifact_saves_markdown() -> None:
    ctx = _make_fake_tool_context()
    res = await export_itinerary_artifact(
        filename="lisbon_plan",
        markdown_content="# Lisbon 3-Day Plan\n- Day 1: Alfama",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert res["status"] == "ok"
    assert res["filename"] == "lisbon_plan.md"
    assert res["version"] == 1
    ctx.save_artifact.assert_awaited_once()
