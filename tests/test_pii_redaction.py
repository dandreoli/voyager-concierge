"""Unit tests for the Active PII Redaction Pipeline (Google Cloud DLP + Local Fallback)."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from voyager_concierge.memory.session_memory import persist_session_to_memory
from voyager_concierge.observability.logging_config import JsonLogFormatter
from voyager_concierge.observability.pii_redactor import PiiRedactionPipeline


def test_local_pii_redactor_scrubs_emails_phones_cards_passports_and_keys() -> None:
    pipeline = PiiRedactionPipeline(enable_cloud_dlp=False)
    raw = (
        "Contact marco.rossi@example.org or +39 347 123 4567, "
        "card 4532-1111-2222-3333, passport #AB987654, "
        "token sk-proj1234567890abcdefghijklmnop."
    )
    res = pipeline.redact_text(raw)
    assert res.redacted_count >= 5
    assert "marco.rossi@example.org" not in res.redacted_text
    assert "347 123 4567" not in res.redacted_text
    assert "4532-1111-2222-3333" not in res.redacted_text
    assert "AB987654" not in res.redacted_text
    assert "sk-proj1234567890" not in res.redacted_text
    assert "[REDACTED_EMAIL]" in res.redacted_text
    assert "[REDACTED_PHONE]" in res.redacted_text
    assert "[REDACTED_CREDIT_CARD]" in res.redacted_text
    assert "[REDACTED_PASSPORT]" in res.redacted_text
    assert "[REDACTED_API_KEY]" in res.redacted_text


def test_cloud_dlp_client_integration_deidentifies_info_types() -> None:
    fake_dlp_client = MagicMock()
    fake_dlp_client.deidentify_content.return_value = SimpleNamespace(
        item=SimpleNamespace(
            value="Book hotel for [EMAIL_ADDRESS] and phone [PHONE_NUMBER]."
        )
    )
    pipeline = PiiRedactionPipeline(
        enable_cloud_dlp=True,
        project_id="synthetic-demo-project",
        dlp_client=fake_dlp_client,
    )

    res = pipeline.redact_text("Book hotel for traveler@example.com and phone +1 415 555 0199.")
    fake_dlp_client.deidentify_content.assert_called_once()
    assert res.used_cloud_dlp is True
    assert "[REDACTED_EMAIL_ADDRESS]" in res.redacted_text
    assert "[REDACTED_PHONE_NUMBER]" in res.redacted_text
    assert "EMAIL_ADDRESS" in res.detected_types


def test_json_log_formatter_scrubs_pii_before_serialization() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="voyager_concierge.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="User email is secret.user@domain.com",
        args=(),
        exc_info=None,
    )
    record.customer_phone = "+44 20 7946 0958"
    serialized = formatter.format(record)
    parsed = json.loads(serialized)

    assert "secret.user@domain.com" not in serialized
    assert "7946 0958" not in serialized
    assert parsed["message"] == "User email is [REDACTED_EMAIL]"
    assert parsed["customer_phone"] == "[REDACTED_PHONE]"


@pytest.mark.asyncio
async def test_persist_session_to_memory_scrubs_events_and_state_before_save() -> None:
    part = SimpleNamespace(text="My email is jane@example.com")
    event = SimpleNamespace(content=SimpleNamespace(parts=[part]))
    ctx = SimpleNamespace(
        agent_name="voyager_concierge_root",
        state={"user:preferences": {"contact": "jane@example.com", "dietary": "vegan"}},
        session=SimpleNamespace(events=[event]),
        add_session_to_memory=AsyncMock(),
    )

    await persist_session_to_memory(ctx)  # type: ignore[arg-type]
    assert part.text == "My email is [REDACTED_EMAIL]"
    assert ctx.state["user:preferences"]["contact"] == "[REDACTED_EMAIL]"
    assert ctx.state["user:preferences"]["dietary"] == "vegan"
    ctx.add_session_to_memory.assert_awaited_once()
