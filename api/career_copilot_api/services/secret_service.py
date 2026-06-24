"""Local provider secret storage for the V0.2 API."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from career_agent.llm import SUPPORTED_PROVIDERS
from career_copilot_api.schemas.secrets import (
    LocalSecretList,
    LocalSecretMutationResult,
    LocalSecretSummary,
)

DEFAULT_SECRET_PATH = Path(".career-agent/web-secrets.json")


class SecretStoreError(ValueError):
    """Raised when a local secret operation is invalid."""


class SecretService:
    """Persist local provider API keys with restrictive file permissions."""

    def __init__(self, path: Path | str = DEFAULT_SECRET_PATH):
        """Create a local secret service backed by one JSON file."""
        self.path = Path(path)

    def list_secrets(self) -> LocalSecretList:
        """Return non-sensitive metadata for locally saved provider secrets."""
        payload = self._read_payload()
        summaries = [
            LocalSecretSummary(
                provider=provider,
                has_secret=bool(record.get("value")),
                updated_at=_text_or_none(record.get("updated_at")),
            )
            for provider, record in sorted(payload.items())
            if isinstance(record, dict) and record.get("value")
        ]
        return LocalSecretList(secrets=summaries, count=len(summaries))

    def get_secret(self, provider: str | None) -> str | None:
        """Return the local secret value for provider, if present."""
        if not provider:
            return None
        normalized = _normalize_provider(provider)
        record = self._read_payload().get(normalized)
        if not isinstance(record, dict):
            return None
        value = record.get("value")
        return value if isinstance(value, str) and value else None

    def upsert_secret(self, provider: str, value: str) -> LocalSecretMutationResult:
        """Save or replace one local provider secret."""
        normalized = _normalize_provider(provider)
        cleaned = value.strip()
        if not cleaned:
            raise SecretStoreError("API key value is required.")
        payload = self._read_payload()
        now = _now()
        payload[normalized] = {"value": cleaned, "updated_at": now}
        self._write_payload(payload)
        return LocalSecretMutationResult(provider=normalized, has_secret=True, updated_at=now)

    def delete_secret(self, provider: str) -> LocalSecretMutationResult:
        """Delete one local provider secret if present."""
        normalized = _normalize_provider(provider)
        payload = self._read_payload()
        deleted = normalized in payload
        payload.pop(normalized, None)
        self._write_payload(payload)
        return LocalSecretMutationResult(provider=normalized, has_secret=False, deleted=deleted)

    def _read_payload(self) -> dict[str, dict[str, str]]:
        if not self.path.exists():
            return {}
        with self.path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict):
            raise SecretStoreError("Local secret store is not a JSON object.")
        normalized: dict[str, dict[str, str]] = {}
        for provider, record in payload.items():
            if not isinstance(provider, str) or not isinstance(record, dict):
                continue
            value = record.get("value")
            updated_at = record.get("updated_at")
            if isinstance(value, str) and value:
                normalized[_normalize_provider(provider)] = {
                    "value": value,
                    "updated_at": _text_or_none(updated_at) or "",
                }
        return normalized

    def _write_payload(self, payload: dict[str, dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        os.chmod(self.path, 0o600)


def _normalize_provider(provider: str) -> str:
    normalized = provider.strip().lower()
    if not re.fullmatch(r"[a-z0-9_][a-z0-9_-]{0,63}", normalized):
        raise SecretStoreError("Provider name is invalid.")
    if normalized not in SUPPORTED_PROVIDERS:
        raise SecretStoreError(f"Provider '{normalized}' is not supported.")
    return normalized


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _now() -> str:
    return datetime.now(UTC).isoformat()
