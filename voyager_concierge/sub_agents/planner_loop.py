"""Iterative Draft -> Critique refinement loop using ADK `LoopAgent`.

The `itinerary_drafter` composes a day-by-day trip plan and invokes the deterministic
`calculate_trip_budget` tool. The `budget_critic` checks the budget breakdown and user
preferences; if everything passes, it calls `exit_loop` (setting `escalate=True`) to
stop the loop early. Otherwise, it writes actionable feedback into session state for
the next iteration.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent

from voyager_concierge.config import get_settings
from voyager_concierge.observability import (
    after_tool_observability_callback,
    before_tool_observability_callback,
)
from voyager_concierge.routing import strategic_model_router_callback
from voyager_concierge.tools import calculate_trip_budget, exit_loop

_settings = get_settings()

itinerary_drafter = LlmAgent(
    name="itinerary_drafter",
    model=_settings.reasoning_model,
    description=(
        "Drafts or revises a day-by-day travel itinerary and computes exact costs using "
        "`calculate_trip_budget`."
    ),
    instruction="""
You are the Itinerary Drafter for Voyager Concierge.

Inputs from session state:
- Transport & Stay Research:
{transport_and_stay_research?}

- Activities & Weather Research:
{activities_and_weather_research?}

- Saved User Preferences:
{user:preferences?}

- Previous Critic Feedback (if this is a revision cycle):
{critic_feedback?}

Your task:
1. Select one specific flight, one hotel, and a balanced set of activities strictly from
   the research above.
2. If Previous Critic Feedback is present, address EVERY issue it raised (e.g., switch to
   a cheaper flight/hotel, adjust daily food allowance, or swap activities to match dietary
   or weather constraints).
3. ALWAYS call `calculate_trip_budget` with exact numeric values (use a realistic daily food
   estimate, e.g. 35-55 EUR/day, and the user's target budget — default 1200 EUR if none was
   specified). Never calculate totals manually without calling the tool.
4. Produce a clear, structured Markdown itinerary containing:
   - Selected Flight & Hotel (with IDs and prices)
   - Day-by-Day Schedule (matching weather/packing advice)
   - Exact Budget Breakdown from `calculate_trip_budget`
""".strip(),
    tools=[calculate_trip_budget],
    before_model_callback=strategic_model_router_callback,
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    output_key="current_itinerary",
)

budget_critic = LlmAgent(
    name="budget_critic",
    model=_settings.reasoning_model,
    description=(
        "Validates that the drafted itinerary fits within budget and respects user "
        "preferences; calls `exit_loop` when approved."
    ),
    instruction="""
You are the Budget & Preference Critic for Voyager Concierge.

Inspect the latest draft and deterministic budget stored in session state:
- Draft Itinerary:
{current_itinerary?}

- Deterministic Budget Breakdown:
{budget_breakdown?}

- Saved User Preferences:
{user:preferences?}

Validation checklist:
1. Is `within_budget` equal to True in the budget breakdown?
2. Are all selected flights, hotels, and activities grounded in the research data?
3. Are stated user preferences (e.g. dietary, hotel style, direct flights) honored, or
   clearly explained if a trade-off was required to stay within budget?

Decision:
- If ALL checks pass: call `exit_loop` with a concise approval reason, and output a brief
  confirmation note.
- If ANY check fails (for example, `within_budget` is False): DO NOT call `exit_loop`.
  Instead, write clear, specific revision instructions (e.g. exact amount to cut and which
  cheaper flight/hotel/activity to switch to) so `itinerary_drafter` can fix it on the
  next iteration.
""".strip(),
    tools=[exit_loop],
    before_model_callback=strategic_model_router_callback,
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    output_key="critic_feedback",
)

itinerary_refinement_loop = LoopAgent(
    name="itinerary_refinement_loop",
    description=(
        "Iteratively drafts and critiques the trip itinerary until budget and preference "
        "constraints are satisfied or max_iterations is reached."
    ),
    sub_agents=[itinerary_drafter, budget_critic],
    max_iterations=_settings.max_loop_iterations,
)
