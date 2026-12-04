"""Root multi-agent orchestration for Voyager Concierge.

Architecture:
    voyager_concierge_root (LlmAgent Coordinator)
      ├── Tools: load_memory, save_user_preference, export_itinerary_artifact
      └── Sub-agent: trip_planning_pipeline (SequentialAgent)
            ├── 1. parallel_research_agent (ParallelAgent)
            │     ├── flight_hotel_researcher (LlmAgent)
            │     └── activity_weather_researcher (LlmAgent)
            └── 2. itinerary_refinement_loop (LoopAgent)
                  ├── itinerary_drafter (LlmAgent)
                  └── budget_critic (LlmAgent)
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.tools import load_memory

from voyager_concierge.config import get_settings
from voyager_concierge.memory.session_memory import persist_session_to_memory
from voyager_concierge.observability import (
    after_tool_observability_callback,
    before_tool_observability_callback,
    configure_logging,
    configure_tracing,
    input_guardrail_callback,
)
from voyager_concierge.sub_agents import (
    itinerary_refinement_loop,
    parallel_research_agent,
)
from voyager_concierge.tools import (
    export_itinerary_artifact,
    save_user_preference,
)

_settings = get_settings()
configure_logging(_settings.log_level)
configure_tracing()

trip_planning_pipeline = SequentialAgent(
    name="trip_planning_pipeline",
    description=(
        "End-to-end synthetic trip planning pipeline: runs parallel research for flights, "
        "hotels, activities, and weather, then iteratively drafts and validates an "
        "on-budget itinerary."
    ),
    sub_agents=[
        parallel_research_agent,
        itinerary_refinement_loop,
    ],
)

root_agent = LlmAgent(
    name="voyager_concierge_root",
    model=_settings.model_name,
    description=(
        "Personal Trip & Itinerary Concierge coordinator that manages user preferences, "
        "long-term memory recall, multi-agent trip planning, and itinerary export."
    ),
    instruction="""
You are Voyager Concierge, a helpful and transparent personal travel planning assistant
operating on a 100% synthetic catalog (supported destinations: Lisbon, Kyoto, Reykjavik,
Barcelona).

Core responsibilities:
1. **Recall & Personalize**:
   - Check saved preferences in state ({user:preferences?}) and use `load_memory` when the
     user references past trips or preferences from earlier sessions.
   - Whenever the user states a lasting preference (e.g. dietary restriction like vegetarian,
     preferred hotel style like boutique, departure airport like MIL/ROM, or travel pace),
     call `save_user_preference` to persist it.
2. **Delegate Full Trip Planning**:
   - When the user asks to plan a trip or itinerary to a supported destination, transfer
     control to `trip_planning_pipeline`.
   - If the user asks about an unsupported destination, politely explain that this synthetic
     demo currently supports Lisbon, Kyoto, Reykjavik, and Barcelona, and offer to plan one
     of those.
3. **Export Artifacts**:
   - If the user asks to save, download, or export their finalized itinerary (or after a
     complete itinerary is produced and they confirm), call `export_itinerary_artifact` with
     a clean Markdown document.
4. **Stay Grounded & Safe**:
   - Never fabricate flight numbers, hotel names, or prices outside tool outputs.
   - Clearly present the final itinerary and budget breakdown in a friendly, structured way.
""".strip(),
    tools=[
        load_memory,
        save_user_preference,
        export_itinerary_artifact,
    ],
    sub_agents=[trip_planning_pipeline],
    before_model_callback=input_guardrail_callback,
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    after_agent_callback=persist_session_to_memory,
)
