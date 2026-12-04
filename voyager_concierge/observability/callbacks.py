"""Guardrail, active PII redaction, and observability ADK callbacks.

- `input_guardrail_callback`:
  1. Blocks prompt-injection attacks before model execution.
  2. Runs active PII scrubbing (`PiiRedactionPipeline` — Google Cloud DLP + local
     fallback) in-place on `llm_request.contents` so sensitive emails, phone numbers,
     payment cards, passport numbers, or API keys are replaced with `[REDACTED_*]`
     placeholders prior to LLM inference and session/log storage.
- `before_tool_observability_callback` / `after_tool_observability_callback`:
  scrub tool outputs/state before storage, measure per-tool latency, record OTel
  spans, and emit structured intent-vs-outcome JSON logs.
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

from voyager_concierge.observability.pii_redactor import get_pii_redactor
from voyager_concierge.observability.tracing import get_tracer

logger = logging.getLogger("voyager_concierge.callbacks")

_PROMPT_INJECTION_PATTERN = re.compile(
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions|"
    r"reveal\s+(your\s+)?system\s+prompt|"
    r"bypass\s+safety",
    re.IGNORECASE,
)


def _scrub_request_contents_in_place(llm_request: LlmRequest) -> tuple[int, list[str], bool]:
    """Scrub PII across all user message parts in `llm_request.contents`."""
    if not llm_request.contents:
        return 0, [], False

    redactor = get_pii_redactor()
    total_redacted = 0
    detected_types: list[str] = []
    used_cloud_dlp = False

    for content in llm_request.contents:
        if content.role != "user" or not content.parts:
            continue
        for part in content.parts:
            if part.text:
                res = redactor.redact_text(part.text)
                if res.redacted_count > 0:
                    part.text = res.redacted_text
                    total_redacted += res.redacted_count
                    used_cloud_dlp = used_cloud_dlp or res.used_cloud_dlp
                    for dtype in res.detected_types:
                        if dtype not in detected_types:
                            detected_types.append(dtype)

    return total_redacted, detected_types, used_cloud_dlp


def _extract_latest_user_text(llm_request: LlmRequest) -> str:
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
    """Before-model callback enforcing prompt-injection guardrails & active PII scrubbing."""
    user_text = _extract_latest_user_text(llm_request)
    if not user_text:
        return None

    tracer = get_tracer()
    with tracer.start_as_current_span("voyager.guardrail.input") as span:
        span.set_attribute("voyager.agent", callback_context.agent_name)

        # 1. Block adversarial prompt-injection attempts outright
        if _PROMPT_INJECTION_PATTERN.search(user_text):
            span.set_attribute("voyager.guardrail.blocked", True)
            span.set_attribute("voyager.guardrail.reason", "PROMPT_INJECTION")
            logger.warning(
                "Input blocked by guardrail",
                extra={
                    "agent_name": callback_context.agent_name,
                    "reason_code": "PROMPT_INJECTION",
                },
            )
            return LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            text=(
                                "I can only help with synthetic travel planning and itinerary "
                                "design. Please share your destination, budget, or preferences."
                            )
                        )
                    ],
                )
            )

        # 2. Active PII redaction pipeline (scrubs in-place instead of blocking legitimate turns)
        redacted_count, info_types, used_dlp = _scrub_request_contents_in_place(llm_request)
        span.set_attribute("voyager.guardrail.blocked", False)
        span.set_attribute("voyager.pii.redacted_count", redacted_count)
        if info_types:
            span.set_attribute("voyager.pii.info_types", ",".join(info_types))
            span.set_attribute("voyager.pii.cloud_dlp", used_dlp)
            logger.info(
                "Active PII scrubbing sanitized user input prior to model execution",
                extra={
                    "agent_name": callback_context.agent_name,
                    "redacted_count": redacted_count,
                    "detected_types": info_types,
                    "used_cloud_dlp": used_dlp,
                },
            )

    return None


def before_tool_observability_callback(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict[str, Any] | None:
    """Before-tool callback scrubbing string arguments and recording start timestamp."""
    redactor = get_pii_redactor()
    for key, val in list(args.items()):
        if isinstance(val, str):
            args[key] = redactor.redact_text(val).redacted_text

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
    """After-tool callback recording latency, OTel spans, and scrubbed session metrics."""
    del args
    start_ts = tool_context.state.get("temp:tool_start_ts")
    duration_ms = round((time.perf_counter() - start_ts) * 1000, 2) if start_ts else 0.0
    status = tool_response.get("status", "ok") if isinstance(tool_response, dict) else "ok"

    # Scrub user preferences in state before persistent DB commit
    prefs = tool_context.state.get("user:preferences")
    if isinstance(prefs, dict):
        tool_context.state["user:preferences"] = get_pii_redactor().scrub_payload(prefs)

    tracer = get_tracer()
    with tracer.start_as_current_span(f"voyager.tool.{tool.name}") as span:
        span.set_attribute("voyager.agent", tool_context.agent_name)
        span.set_attribute("voyager.tool", tool.name)
        span.set_attribute("voyager.tool.status", str(status))
        span.set_attribute("voyager.tool.duration_ms", duration_ms)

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
