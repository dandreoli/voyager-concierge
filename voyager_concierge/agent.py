"""Root multi-agent orchestration and ADK App configuration for Voyager Concierge.

Architecture:
    app (ADK App: EventsCompactionConfig + ContextCacheConfig + ResumabilityConfig)
      └── voyager_concierge_root (LlmAgent Coordinator — gemini-4-hydrogen)
            ├── Tools: load_memory, save_user_preference, export_itinerary_artifact
            └── Sub-agent: trip_planning_pipeline (SequentialAgent + state compaction)
                  ├── 1. parallel_research_agent (ParallelAgent — gemini-3.8-flash)
                  │     ├── flight_hotel_researcher (LlmAgent)
                  │     └── activity_weather_researcher (LlmAgent)
                  └── 2. itinerary_refinement_loop (LoopAgent — gemini-4-neon)
                        ├── itinerary_drafter (LlmAgent)
                        └── budget_critic (LlmAgent)
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import App, EventsCompactionConfig, ResumabilityConfig
from google.adk.tools import load_memory

from voyager_concierge.config import get_settings
from voyager_concierge.memory.session_memory import (
    APP_NAME,
    compact_pipeline_state_callback,
    persist_session_to_memory,
)
from voyager_concierge.observability import (
    after_tool_observability_callback,
    before_tool_observability_callback,
    configure_logging,
    configure_tracing,
    input_guardrail_callback,
)
from voyager_concierge.routing import strategic_model_router_callback
from voyager_concierge.sub_agents import (
    itinerary_refinement_loop,
    parallel_research_agent,
)
from voyager_concierge.tools import (
    commit_trip_booking_tool,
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
        "on-budget itinerary, compacting raw intermediate research afterwards."
    ),
    sub_agents=[
        parallel_research_agent,
        itinerary_refinement_loop,
    ],
    after_agent_callback=compact_pipeline_state_callback,
)

root_agent = LlmAgent(
    name="voyager_concierge_root",
    model=_settings.coordinator_model,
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
3. **Export & Human-in-the-Loop Booking**:
   - If the user asks to save, download, or export their finalized itinerary, call
     `export_itinerary_artifact` with a clean Markdown document.
   - If the user asks to book/reserve the approved itinerary, call `commit_trip_booking`
     with the selected destination, `flight_id`, `hotel_id`, and `total_eur` — trips at or
     above the safety budget threshold automatically pause for explicit Human-in-the-Loop
     confirmation before finalizing.
4. **Stay Grounded & Safe**:
   - Never fabricate flight numbers, hotel names, or prices outside tool outputs.
   - Clearly present the final itinerary and budget breakdown in a friendly, structured way.
""".strip(),
    tools=[
        load_memory,
        save_user_preference,
        export_itinerary_artifact,
        commit_trip_booking_tool,
    ],
    sub_agents=[trip_planning_pipeline],
    before_model_callback=[
        input_guardrail_callback,
        strategic_model_router_callback,
    ],
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    after_agent_callback=persist_session_to_memory,
)

app = App(
    name=APP_NAME,
    root_agent=root_agent,
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=_settings.compaction_interval,
        overlap_size=_settings.compaction_overlap,
        token_threshold=_settings.compaction_token_threshold,
        event_retention_size=_settings.compaction_event_retention,
    ),
    context_cache_config=ContextCacheConfig(
        cache_intervals=10,
        ttl_seconds=1800,
        min_tokens=2048,
    ),
    resumability_config=ResumabilityConfig(is_resumable=True),
)
