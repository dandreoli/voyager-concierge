"""Strategic Multi-Tier Model Routing for Voyager Concierge.

Combines static role-based model assignment with dynamic runtime complexity routing
via ADK `before_model_callback`, grounded on the current Gemini 3.8 / Gemini 4 lineup:

- FAST tier (`gemini-3.8-flash`): deterministic tool lookup, preference extraction,
  greetings, and catalog queries where low latency and token efficiency dominate.
- COORDINATOR tier (`gemini-4-hydrogen`): multi-turn orchestration, memory recall,
  and Human-in-the-Loop (HITL) booking workflows.
- REASONING tier (`gemini-4-neon`): multi-constraint itinerary synthesis, budget
  trade-off optimization, and iterative critique.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from pydantic import BaseModel

from voyager_concierge.config import get_settings
from voyager_concierge.observability.tracing import get_tracer

logger = logging.getLogger("voyager_concierge.routing")

_SIMPLE_TURN_PATTERN = re.compile(
    r"^\s*(hi|hello|hey|thanks|thank you|remember that|my preference|what destinations|"
    r"which cities|save my)\b",
    re.IGNORECASE,
)

_HIGH_COMPLEXITY_PATTERN = re.compile(
    r"\b(compare|trade-?off|strict budget|optimize|recalculate|alternative|multi-?constraint|"
    r"allerg|wheelchair|family of)\b",
    re.IGNORECASE,
)


class ModelTier(StrEnum):
    """Logical capability tiers used across the multi-agent graph."""

    FAST = "fast"
    COORDINATOR = "coordinator"
    REASONING = "reasoning"


class ModelRoutingDecision(BaseModel):
    """Auditable record of a model routing decision."""

    agent_name: str
    tier: ModelTier
    model_id: str
    reason: str


def _latest_user_message(llm_request: LlmRequest) -> str:
    if not llm_request.contents:
        return ""
    for content in reversed(llm_request.contents):
        if content.role == "user" and content.parts:
            texts = [p.text for p in content.parts if p.text]
            if texts:
                return "\n".join(texts)
    return ""


def select_model_for_turn(
    agent_name: str,
    user_text: str,
    state: Mapping[str, Any],
) -> ModelRoutingDecision:
    """Select the optimal Gemini model tier based on agent role, state, and complexity."""
    settings = get_settings()

    # 1. Parallel catalog researchers always use the low-latency Fast tier
    if agent_name in ("flight_hotel_researcher", "activity_weather_researcher"):
        return ModelRoutingDecision(
            agent_name=agent_name,
            tier=ModelTier.FAST,
            model_id=settings.fast_model,
            reason="Parallel catalog lookup routed to low-latency Flash tier.",
        )

    # 2. Synthesis & critique specialists use the Frontier Reasoning tier
    if agent_name in ("itinerary_drafter", "budget_critic"):
        in_revision = bool(state.get("critic_feedback"))
        return ModelRoutingDecision(
            agent_name=agent_name,
            tier=ModelTier.REASONING,
            model_id=settings.reasoning_model,
            reason=(
                "Revision loop constraint resolution on Frontier Reasoning tier."
                if in_revision
                else "Multi-constraint itinerary synthesis/validation on Frontier Reasoning tier."
            ),
        )

    # 3. Dynamic complexity routing for the Root Coordinator
    if _HIGH_COMPLEXITY_PATTERN.search(user_text):
        return ModelRoutingDecision(
            agent_name=agent_name,
            tier=ModelTier.REASONING,
            model_id=settings.reasoning_model,
            reason="High-complexity trade-off query escalated to Frontier Reasoning tier.",
        )

    if user_text and len(user_text) < 140 and _SIMPLE_TURN_PATTERN.search(user_text):
        return ModelRoutingDecision(
            agent_name=agent_name,
            tier=ModelTier.FAST,
            model_id=settings.fast_model,
            reason="Lightweight conversational/preference turn routed to Fast tier.",
        )

    return ModelRoutingDecision(
        agent_name=agent_name,
        tier=ModelTier.COORDINATOR,
        model_id=settings.coordinator_model,
        reason="Standard orchestration & delegation routed to Coordinator workhorse tier.",
    )


def strategic_model_router_callback(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """ADK `before_model_callback` dynamically assigning `llm_request.model` per turn."""
    user_text = _latest_user_message(llm_request)
    decision = select_model_for_turn(
        agent_name=callback_context.agent_name,
        user_text=user_text,
        state=callback_context.state,
    )

    llm_request.model = decision.model_id

    tracer = get_tracer()
    with tracer.start_as_current_span("voyager.routing.model_select") as span:
        span.set_attribute("voyager.agent", decision.agent_name)
        span.set_attribute("voyager.routing.tier", str(decision.tier))
        span.set_attribute("voyager.routing.model", decision.model_id)
        span.set_attribute("voyager.routing.reason", decision.reason)

    history = list(callback_context.state.get("model_routing_decisions", []))
    history.append(decision.model_dump())
    # Keep bounded to last 10 decisions to avoid state bloat
    callback_context.state["model_routing_decisions"] = history[-10:]

    logger.info(
        "Strategic model route selected",
        extra={
            "agent_name": decision.agent_name,
            "tier": str(decision.tier),
            "selected_model": decision.model_id,
            "reason": decision.reason,
        },
    )
    return None
