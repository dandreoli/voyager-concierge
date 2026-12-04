"""Structural tests verifying the multi-agent hierarchy, wiring, and config."""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent

from voyager_concierge import root_agent
from voyager_concierge.agent import trip_planning_pipeline
from voyager_concierge.memory import APP_NAME, build_runner
from voyager_concierge.sub_agents import (
    activity_weather_researcher,
    budget_critic,
    flight_hotel_researcher,
    itinerary_drafter,
    itinerary_refinement_loop,
    parallel_research_agent,
)


def test_agent_hierarchy_and_patterns() -> None:
    assert isinstance(root_agent, LlmAgent)
    assert root_agent.name == "voyager_concierge_root"
    assert root_agent.before_model_callback is not None
    assert root_agent.after_agent_callback is not None

    assert trip_planning_pipeline in root_agent.sub_agents
    assert isinstance(trip_planning_pipeline, SequentialAgent)
    assert trip_planning_pipeline.sub_agents == [
        parallel_research_agent,
        itinerary_refinement_loop,
    ]

    assert isinstance(parallel_research_agent, ParallelAgent)
    assert parallel_research_agent.sub_agents == [
        flight_hotel_researcher,
        activity_weather_researcher,
    ]

    assert isinstance(itinerary_refinement_loop, LoopAgent)
    assert itinerary_refinement_loop.max_iterations >= 1
    assert itinerary_refinement_loop.sub_agents == [
        itinerary_drafter,
        budget_critic,
    ]


def test_output_keys_for_inter_agent_state_passing() -> None:
    assert flight_hotel_researcher.output_key == "transport_and_stay_research"
    assert activity_weather_researcher.output_key == "activities_and_weather_research"
    assert itinerary_drafter.output_key == "current_itinerary"
    assert budget_critic.output_key == "critic_feedback"


def test_runner_wires_session_memory_and_artifact_services(tmp_path) -> None:
    runner = build_runner(db_url=f"sqlite+aiosqlite:///{tmp_path / 'arch.db'}")
    assert runner.app_name == APP_NAME
    assert runner.session_service is not None
    assert runner.memory_service is not None
    assert runner.artifact_service is not None
