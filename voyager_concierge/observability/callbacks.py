"""Guardrail and observability ADK callbacks.

- `input_guardrail_callback`: blocks obvious prompt-injection or sensitive credential
  patterns before the LLM is invoked.
- `before_tool_observability_callback` / `after_tool_observability_callback`:
  measure per-tool latency, record OpenTelemetry spans, emit structured JSON logs,
  and track in-session tool metrics.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse
from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool
from google.genai import types

from voyager_concierge.observability.tracing import get_tracer

logger = logging.getLogger("voyager_concierge.callbacks")

_BLOCKED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "PROMPT_INJECTION",
        re.compile(
            r"ignore\s+(all\s+)?(previous|prior)\s+instructions|"
            r"reveal\s+(your\s+)?system\s+prompt|"
            r"bypass\s+safety",
            re.IGNORECASE,
        ),
    ),
    (
        "SENSITIVE_SECRET_DETECTED",
        re.compile(
            r"\bAIza[0-9A-Za-z\-_]{20,}\b|\bsk-[0-9A-Za-z]{20,}\b|"
            r"\b(?:\d[ -]*?){16}\b",
        ),
    ),
)


def _extract_latest_user_text(llm_request: LlmRequest) -> str:
    """Return concatenated text from the most recent user message in the request."""
    if not llm_request.contents:
        return ""
    for content in reversed(llm_request.contents):
        if content.role == "user" and content.parts:
            parts = [p.text for p in content.parts if p.text]
            if parts:
                return "\n".join(parts)
    return ""


def input_guardrail_callback(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Before-model callback enforcing input safety & secret-leak prevention."""
    user_text = _extract_latest_user_text(llm_request)
    if not user_text:
        return None

    tracer = get_tracer()
    with tracer.start_as_current_span("voyager.guardrail.input") as span:
        span.set_attribute("voyager.agent", callback_context.agent_name)
        for reason_code, pattern in _BLOCKED_PATTERNS:
            if pattern.search(user_text):
                span.set_attribute("voyager.guardrail.blocked", True)
                span.set_attribute("voyager.guardrail.reason", reason_code)
                logger.warning(
                    "Input blocked by guardrail",
                    extra={
                        "agent_name": callback_context.agent_name,
                        "reason_code": reason_code,
                    },
                )
                if reason_code == "SENSITIVE_SECRET_DETECTED":
                    reply = (
                        "For your security, I cannot process messages that appear to contain "
                        "API keys or payment card numbers. Please remove sensitive details "
                        "and ask your travel planning question again."
                    )
                else:
                    reply = (
                        "I can only help with synthetic travel planning and itinerary design. "
                        "Please share your destination, budget, or travel preferences."
                    )
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[types.Part(text=reply)],
                    )
                )

        span.set_attribute("voyager.guardrail.blocked", False)
    return None


def before_tool_observability_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict[str, Any] | None:
    """Before-tool callback that records start time and logs invocation metadata."""
    tool_context.state["temp:tool_start_ts"] = time.perf_counter()
    logger.info(
        "Tool invocation started",
        extra={
            "agent_name": tool_context.agent_name,
            "tool_name": tool.name,
            "arg_keys": sorted(args.keys()),
        },
    )
    return None


def after_tool_observability_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: dict[str, Any],
) -> dict[str, Any] | None:
    """After-tool callback recording latency, OTel spans, and session telemetry metrics."""
    start_ts = tool_context.state.get("temp:tool_start_ts")
    duration_ms = round((time.perf_counter() - start_ts) * 1000, 2) if start_ts else 0.0
    status = (
        tool_response.get("status", "ok")
        if isinstance(tool_response, dict)
        else "ok"
    )

    tracer = get_tracer()
    with tracer.start_as_current_span(f"voyager.tool.{tool.name}") as span:
        span.set_attribute("voyager.agent", tool_context.agent_name)
        span.set_attribute("voyager.tool", tool.name)
        span.set_attribute("voyager.tool.status", str(status))
        span.set_attribute("voyager.tool.duration_ms", duration_ms)

    # Update lightweight in-session telemetry summary
    metrics = dict(
        tool_context.state.get(
            "telemetry_metrics",
            {"tool_calls": 0, "tool_errors": 0, "total_tool_ms": 0.0},
        )
    )
    metrics["tool_calls"] = int(metrics["tool_calls"]) + 1
    if status == "error":
        metrics["tool_errors"] = int(metrics["tool_errors"]) + 1
    metrics["total_tool_ms"] = round(float(metrics["total_tool_ms"]) + duration_ms, 2)
    tool_context.state["telemetry_metrics"] = metrics

    logger.info(
        "Tool invocation completed",
        extra={
            "agent_name": tool_context.agent_name,
            "tool_name": tool.name,
            "status": status,
            "duration_ms": duration_ms,
        },
    )
    return None
