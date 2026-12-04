"""Stateful planning, memory, artifact, loop-control, and HITL booking tools.

Uses ADK `ToolContext` and `FunctionTool(..., require_confirmation=...)` to:
- Persist deterministic budget calculations into session state.
- Save user preferences under the `user:` state prefix for cross-session recall.
- Export finalized itineraries as Markdown artifacts.
- Enforce explicit Human-in-the-Loop (HITL) approval (`request_confirmation` /
  `require_confirmation`) before committing trip bookings above the safety threshold.
- Signal `LoopAgent` termination via `tool_context.actions.escalate = True`.
"""

from __future__ import annotations

import uuid
from typing import Any

from google.adk.tools import FunctionTool, ToolContext
from google.genai import types

from voyager_concierge.config import get_settings
from voyager_concierge.schemas import BudgetBreakdown


def calculate_trip_budget(
    flight_cost_eur: float,
    hotel_nightly_eur: float,
    nights: int,
    daily_food_eur: float,
    activities_total_eur: float,
    target_budget_eur: float,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Deterministically calculate total trip cost and store it in session state.

    Args:
        flight_cost_eur: Total round-trip flight cost in EUR.
        hotel_nightly_eur: Nightly hotel rate in EUR.
        nights: Number of nights (minimum 1).
        daily_food_eur: Estimated daily food budget in EUR.
        activities_total_eur: Sum of all planned activity prices in EUR.
        target_budget_eur: User's maximum total budget in EUR.
        tool_context: ADK ToolContext (injected automatically by the framework).

    Returns:
        Structured BudgetBreakdown dictionary including whether the plan is within budget.
    """
    if nights < 1:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "nights must be at least 1.",
        }
    if any(
        val < 0
        for val in (
            flight_cost_eur,
            hotel_nightly_eur,
            daily_food_eur,
            activities_total_eur,
            target_budget_eur,
        )
    ):
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "Monetary amounts cannot be negative.",
        }

    hotel_total = round(hotel_nightly_eur * nights, 2)
    food_total = round(daily_food_eur * (nights + 1), 2)
    total = round(flight_cost_eur + hotel_total + food_total + activities_total_eur, 2)
    delta = round(target_budget_eur - total, 2)

    breakdown = BudgetBreakdown(
        flight_eur=round(flight_cost_eur, 2),
        hotel_total_eur=hotel_total,
        food_total_eur=food_total,
        activities_total_eur=round(activities_total_eur, 2),
        total_eur=total,
        target_budget_eur=round(target_budget_eur, 2),
        within_budget=total <= target_budget_eur,
        delta_eur=delta,
    )

    tool_context.state["budget_breakdown"] = breakdown.model_dump()

    return {
        "status": "ok",
        "budget": breakdown.model_dump(),
    }


def save_user_preference(
    category: str,
    value: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Save a travel preference under the user-scoped ADK state (`user:preferences`).

    Args:
        category: Preference category (e.g. 'dietary', 'hotel_style', 'pace', 'origin_city').
        value: Preference value (e.g. 'vegetarian', 'boutique', 'relaxed', 'MIL').
        tool_context: ADK ToolContext (injected automatically by the framework).

    Returns:
        Confirmation dict containing all currently saved user preferences.
    """
    cat = category.strip().lower()
    val = value.strip()
    if not cat or not val:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "Both category and value must be non-empty strings.",
        }

    existing = dict(tool_context.state.get("user:preferences", {}))
    existing[cat] = val
    tool_context.state["user:preferences"] = existing

    return {
        "status": "ok",
        "saved": {cat: val},
        "all_preferences": existing,
    }


async def export_itinerary_artifact(
    filename: str,
    markdown_content: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Save the finalized trip itinerary as a Markdown artifact in the ADK session.

    Args:
        filename: Target filename ending in '.md' (e.g. 'lisbon_itinerary.md').
        markdown_content: Complete Markdown text of the itinerary.
        tool_context: ADK ToolContext (injected automatically by the framework).

    Returns:
        Dictionary with artifact filename and saved version number.
    """
    clean_name = filename.strip().replace("/", "_").replace("..", "")
    if not clean_name:
        clean_name = "trip_itinerary.md"
    if not clean_name.endswith(".md"):
        clean_name = f"{clean_name}.md"

    artifact_part = types.Part.from_bytes(
        data=markdown_content.encode("utf-8"),
        mime_type="text/markdown",
    )
    version = await tool_context.save_artifact(filename=clean_name, artifact=artifact_part)
    tool_context.state["exported_itinerary_artifact"] = clean_name

    return {
        "status": "ok",
        "filename": clean_name,
        "version": version,
    }


def requires_booking_confirmation(
    destination: str,
    flight_id: str,
    hotel_id: str,
    total_eur: float,
) -> bool:
    """Predicate used by ADK `FunctionTool(require_confirmation=...)` HITL gate."""
    del destination, flight_id, hotel_id
    return total_eur >= get_settings().hitl_budget_threshold_eur


def commit_trip_booking(
    destination: str,
    flight_id: str,
    hotel_id: str,
    total_eur: float,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Commit a synthetic reservation with an explicit Human-in-the-Loop (HITL) hook.

    Whenever `total_eur` meets or exceeds the configured HITL safety threshold
    (default 500 EUR), execution pauses via `tool_context.request_confirmation(...)`
    until a human explicitly approves or rejects the booking.

    Args:
        destination: Approved destination city name.
        flight_id: Selected catalog flight identifier (e.g. 'VY-LIS-101').
        hotel_id: Selected catalog hotel identifier (e.g. 'HT-LIS-01').
        total_eur: Total approved trip price in EUR.
        tool_context: ADK ToolContext (injected automatically by the framework).

    Returns:
        Booking status dictionary ('pending_human_approval', 'rejected_by_human',
        or 'booked' with synthetic reservation reference).
    """
    if total_eur <= 0:
        return {
            "status": "error",
            "error_code": "INVALID_PARAMETER",
            "message": "total_eur must be a positive amount.",
        }

    threshold = get_settings().hitl_budget_threshold_eur
    confirmation = getattr(tool_context, "tool_confirmation", None)

    if total_eur >= threshold:
        if confirmation is None:
            tool_context.request_confirmation(
                hint=(
                    f"Human approval required before booking {destination.title()} "
                    f"(Flight {flight_id}, Hotel {hotel_id}) for EUR {total_eur:.2f} "
                    f"(threshold: EUR {threshold:.2f})."
                ),
                payload={
                    "destination": destination.lower(),
                    "flight_id": flight_id,
                    "hotel_id": hotel_id,
                    "total_eur": round(total_eur, 2),
                },
            )
            tool_context.state["pending_hitl_booking"] = {
                "destination": destination.lower(),
                "flight_id": flight_id,
                "hotel_id": hotel_id,
                "total_eur": round(total_eur, 2),
            }
            return {
                "status": "pending_human_approval",
                "message": (
                    f"Awaiting explicit human confirmation to commit EUR {total_eur:.2f} "
                    f"booking for {destination.title()}."
                ),
            }

        if not confirmation.confirmed:
            tool_context.state["pending_hitl_booking"] = None
            return {
                "status": "rejected_by_human",
                "message": "Booking cancelled because human reviewer rejected confirmation.",
            }

    booking_ref = f"SYN-{uuid.uuid4().hex[:8].upper()}"
    record = {
        "booking_reference": booking_ref,
        "destination": destination.strip().lower(),
        "flight_id": flight_id,
        "hotel_id": hotel_id,
        "total_eur": round(total_eur, 2),
        "human_verified": total_eur >= threshold,
    }
    tool_context.state["confirmed_booking"] = record
    tool_context.state["pending_hitl_booking"] = None
    return {
        "status": "booked",
        "booking": record,
    }


commit_trip_booking_tool = FunctionTool(
    commit_trip_booking,
    require_confirmation=requires_booking_confirmation,
)


def exit_loop(
    reason: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Signal the Itinerary Planning LoopAgent to terminate once the draft is approved.

    Call this tool ONLY when the itinerary is within budget and satisfies all user
    preferences.

    Args:
        reason: Concise explanation of why the itinerary passed validation.
        tool_context: ADK ToolContext (injected automatically by the framework).

    Returns:
        Confirmation dictionary indicating loop escalation was triggered.
    """
    tool_context.state["itinerary_approved"] = True
    tool_context.state["approval_reason"] = reason
    tool_context.actions.escalate = True
    return {
        "status": "approved",
        "reason": reason,
    }
