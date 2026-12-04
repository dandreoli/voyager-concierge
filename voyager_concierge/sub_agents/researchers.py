"""Parallel research sub-agents for flights/hotels and activities/weather.

Demonstrates ADK `ParallelAgent` fan-out: both specialists execute concurrently
and store their grounded tool results into separate session state keys via `output_key`.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent

from voyager_concierge.config import get_settings
from voyager_concierge.observability import (
    after_tool_observability_callback,
    before_tool_observability_callback,
)
from voyager_concierge.routing import strategic_model_router_callback
from voyager_concierge.tools import (
    get_weather_forecast,
    search_activities,
    search_flights,
    search_hotels,
)

_settings = get_settings()

flight_hotel_researcher = LlmAgent(
    name="flight_hotel_researcher",
    model=_settings.fast_model,
    description=(
        "Researches synthetic flight and hotel options for the requested destination, "
        "origin, number of nights, style preference, and budget."
    ),
    instruction="""
You are the Flight & Hotel Research Specialist for Voyager Concierge.

Your task:
1. Extract the destination, departure origin (default 'MIL' if unspecified), number of nights
   (default 3 if unspecified), hotel style preference, and any price constraints from the
   conversation and saved user preferences: {user:preferences?}.
2. Call BOTH `search_flights` and `search_hotels` using grounded parameters.
3. Return a concise, structured Markdown summary listing the top flight options (with exact
   flight_id and EUR price) and hotel options (with exact hotel_id, nightly rate, and total
   stay EUR cost).

Never invent prices or hotels outside the tool responses. If a destination is unsupported,
clearly report the supported destinations returned by the tool.
""".strip(),
    tools=[search_flights, search_hotels],
    before_model_callback=strategic_model_router_callback,
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    output_key="transport_and_stay_research",
)

activity_weather_researcher = LlmAgent(
    name="activity_weather_researcher",
    model=_settings.fast_model,
    description=(
        "Researches synthetic local activities, dining experiences, and seasonal weather "
        "forecasts with packing tips."
    ),
    instruction="""
You are the Local Activities & Weather Research Specialist for Voyager Concierge.

Your task:
1. Extract the destination, travel season (default 'spring' if unspecified), user interests,
   and dietary preferences from the conversation and saved user preferences: {user:preferences?}.
2. Call BOTH `search_activities` and `get_weather_forecast`.
3. Return a concise, structured Markdown summary of recommended activities (with exact
   activity_id, category, duration, tags, and EUR price) plus weather highlights and packing tips.

Never invent activities or prices outside the tool responses.
""".strip(),
    tools=[search_activities, get_weather_forecast],
    before_model_callback=strategic_model_router_callback,
    before_tool_callback=before_tool_observability_callback,
    after_tool_callback=after_tool_observability_callback,
    output_key="activities_and_weather_research",
)

parallel_research_agent = ParallelAgent(
    name="parallel_research_agent",
    description=(
        "Runs flight/hotel research and local activities/weather research concurrently "
        "to minimize latency."
    ),
    sub_agents=[flight_hotel_researcher, activity_weather_researcher],
)
