"""Active PII Redaction & Scrubbing Pipeline (Google Cloud DLP + Local Fallback).

Provides defense-in-depth PII sanitization BEFORE data enters LLM prompts,
structured JSON logs, persistent SQLite/PostgreSQL session tables, or long-term
memory stores:

1. **Google Cloud Sensitive Data Protection (DLP)**:
   When `ENABLE_CLOUD_DLP=true` and `GOOGLE_CLOUD_PROJECT` is configured, text is
   de-identified via `google.cloud.dlp_v2.DlpServiceClient.deidentify_content`
   using `ReplaceWithInfoTypeConfig` (`[EMAIL_ADDRESS]`, `[PHONE_NUMBER]`, etc.).
2. **Always-On Deterministic Local Scrubber**:
   Runs as fast pre/post-pass and offline fallback so emails, phone numbers,
   payment cards, IBANs, passport IDs, and API tokens are always masked into
   `[REDACTED_<TYPE>]` placeholders even without cloud connectivity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from google.cloud import dlp_v2

from voyager_concierge.config import get_settings

_CLOUD_DLP_INFO_TYPES: tuple[str, ...] = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD_NUMBER",
    "IBAN_CODE",
    "PASSPORT",
    "GCP_API_KEY",
)

# Ordered from most specific to general to avoid partial token collisions.
_LOCAL_PII_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "API_KEY",
        "[REDACTED_API_KEY]",
        re.compile(
            r"\b(?:AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z\-_]{20,}|ya29\.[0-9A-Za-z\-_]{20,})\b"
        ),
    ),
    (
        "EMAIL_ADDRESS",
        "[REDACTED_EMAIL]",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "IBAN_CODE",
        "[REDACTED_IBAN]",
        re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"),
    ),
    (
        "CREDIT_CARD_NUMBER",
        "[REDACTED_CREDIT_CARD]",
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    ),
    (
        "PASSPORT",
        "[REDACTED_PASSPORT]",
        re.compile(r"\bpassport(?:\s*(?:no|number|#|:))?\s*[A-Z0-9]{6,12}\b", re.IGNORECASE),
    ),
    (
        "PHONE_NUMBER",
        "[REDACTED_PHONE]",
        re.compile(r"(?<!\w)(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{3,4}\b"),
    ),
)


@dataclass(slots=True)
class RedactionResult:
    """Outcome of scrubbing a text value through the PII pipeline."""

    redacted_text: str
    redacted_count: int = 0
    detected_types: list[str] = field(default_factory=list)
    used_cloud_dlp: bool = False


class PiiRedactionPipeline:
    """Two-stage PII scrubbing pipeline integrating Google Cloud DLP and local rules."""

    def __init__(
        self,
        *,
        enable_cloud_dlp: bool | None = None,
        project_id: str | None = None,
        dlp_client: dlp_v2.DlpServiceClient | None = None,
    ) -> None:
        settings = get_settings()
        self._enable_cloud_dlp = (
            settings.enable_cloud_dlp if enable_cloud_dlp is None else enable_cloud_dlp
        )
        self._project_id = project_id or settings.google_cloud_project
        self._dlp_client = dlp_client

    def _get_dlp_client(self) -> dlp_v2.DlpServiceClient:
        if self._dlp_client is None:
            self._dlp_client = dlp_v2.DlpServiceClient()
        return self._dlp_client

    def _deidentify_via_cloud_dlp(self, text: str) -> tuple[str, bool]:
        """De-identify text via Google Cloud Sensitive Data Protection API."""
        if not (self._enable_cloud_dlp and self._project_id and text.strip()):
            return text, False

        try:
            client = self._get_dlp_client()
            parent = f"projects/{self._project_id}/locations/global"
            inspect_config = {
                "info_types": [{"name": name} for name in _CLOUD_DLP_INFO_TYPES],
                "min_likelihood": dlp_v2.Likelihood.POSSIBLE,
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {},
                            }
                        }
                    ]
                }
            }
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return response.item.value, True
        except Exception:
            # Fail-safe: local deterministic scrubber still sanitizes the payload below.
            return text, False

    def redact_text(self, text: str) -> RedactionResult:
        """Actively scrub PII tokens from `text` and return sanitization metadata."""
        if not text:
            return RedactionResult(redacted_text=text)

        working, used_dlp = self._deidentify_via_cloud_dlp(text)
        detected: list[str] = []
        total_replacements = 0

        if used_dlp and working != text:
            for info_type in _CLOUD_DLP_INFO_TYPES:
                placeholder = f"[{info_type}]"
                if placeholder in working:
                    count = working.count(placeholder)
                    working = working.replace(placeholder, f"[REDACTED_{info_type}]")
                    total_replacements += count
                    detected.append(info_type)

        # Always run deterministic local pass to guarantee coverage of API keys & offline mode.
        for info_type, replacement, pattern in _LOCAL_PII_RULES:
            working, count = pattern.subn(replacement, working)
            if count > 0:
                total_replacements += count
                if info_type not in detected:
                    detected.append(info_type)

        return RedactionResult(
            redacted_text=working,
            redacted_count=total_replacements,
            detected_types=detected,
            used_cloud_dlp=used_dlp,
        )

    def scrub_payload(self, value: Any) -> Any:
        """Recursively scrub strings inside arbitrarily nested dicts, lists, or tuples."""
        if isinstance(value, str):
            return self.redact_text(value).redacted_text
        if isinstance(value, dict):
            return {k: self.scrub_payload(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.scrub_payload(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.scrub_payload(item) for item in value)
        return value


_DEFAULT_PIPELINE: PiiRedactionPipeline | None = None


def get_pii_redactor() -> PiiRedactionPipeline:
    """Return singleton PII scrubbing pipeline."""
    global _DEFAULT_PIPELINE
    if _DEFAULT_PIPELINE is None:
        _DEFAULT_PIPELINE = PiiRedactionPipeline()
    return _DEFAULT_PIPELINE
