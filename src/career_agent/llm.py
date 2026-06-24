"""Provider-agnostic LLM configuration and lightweight adapters."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from career_agent.defaults import DEFAULT_LLM_PROVIDER, DEFAULT_MODEL

OPENAI_COMPATIBLE_PROVIDERS = {
    "openai",
    "deepseek",
    "qwen",
    "kimi",
    "openrouter",
    "lmstudio",
    "ollama",
    "custom_openai_compatible",
}

SUPPORTED_PROVIDERS = OPENAI_COMPATIBLE_PROVIDERS | {"anthropic"}

DEFAULT_MAX_TOKENS = 6500

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "kimi": "https://api.moonshot.cn/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "ollama": "http://localhost:11434/v1",
    "lmstudio": "http://localhost:1234/v1",
}

DEFAULT_MODELS = {
    "openai": DEFAULT_MODEL,
    "anthropic": "claude-3-5-sonnet-latest",
    "deepseek": "deepseek-chat",
    "qwen": "qwen-plus",
    "kimi": "moonshot-v1-8k",
    "openrouter": "openai/gpt-4.1-mini",
    "ollama": "llama3.2",
    "lmstudio": "local-model",
    "custom_openai_compatible": "custom-model",
}

API_KEY_ENV = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "qwen": "DASHSCOPE_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "custom_openai_compatible": "CUSTOM_LLM_API_KEY",
}

BASE_URL_ENV = {
    "openai": "OPENAI_BASE_URL",
    "anthropic": "ANTHROPIC_BASE_URL",
    "deepseek": "DEEPSEEK_BASE_URL",
    "qwen": "DASHSCOPE_BASE_URL",
    "kimi": "MOONSHOT_BASE_URL",
    "openrouter": "OPENROUTER_BASE_URL",
    "ollama": "OLLAMA_BASE_URL",
    "lmstudio": "LMSTUDIO_BASE_URL",
    "custom_openai_compatible": "CUSTOM_LLM_BASE_URL",
}


class LLMUnavailable(RuntimeError):
    """Raised when a configured LLM cannot be reached."""


def normalize_provider(provider: str | None) -> str:
    """Return a normalized provider name."""
    normalized = (provider or DEFAULT_LLM_PROVIDER).strip().lower().replace("-", "_")
    aliases = {
        "gpt": "openai",
        "claude": "anthropic",
        "moonshot": "kimi",
        "dashscope": "qwen",
        "custom": "custom_openai_compatible",
    }
    normalized = aliases.get(normalized, normalized)
    if normalized not in SUPPORTED_PROVIDERS:
        supported = ", ".join(sorted(SUPPORTED_PROVIDERS))
        raise ValueError(f"Unsupported LLM provider '{provider}'. Supported: {supported}")
    return normalized


@dataclass(frozen=True)
class LLMConfig:
    """Configuration for all supported LLM providers."""

    provider: str = DEFAULT_LLM_PROVIDER
    model: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    temperature: float = 0.2
    max_tokens: int | None = DEFAULT_MAX_TOKENS
    use_tool_calling: bool = False
    json_mode: bool = True
    timeout: float = 45.0
    fallback_provider: str | None = None

    @classmethod
    def from_values(
        cls,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        use_tool_calling: bool | None = None,
        json_mode: bool | None = None,
        timeout: float | None = None,
        fallback_provider: str | None = None,
    ) -> LLMConfig:
        """Build config from explicit values and environment variables."""
        normalized = normalize_provider(provider or os.getenv("LLM_PROVIDER"))
        env_key = API_KEY_ENV.get(normalized)
        env_url = BASE_URL_ENV.get(normalized)
        resolved_base_url = (
            base_url
            or (os.getenv(env_url) if env_url else None)
            or DEFAULT_BASE_URLS.get(normalized)
        )
        resolved_api_key = api_key or (os.getenv(env_key) if env_key else None)
        return cls(
            provider=normalized,
            model=model or os.getenv("MODEL") or DEFAULT_MODELS[normalized],
            api_key=resolved_api_key,
            base_url=resolved_base_url,
            temperature=temperature if temperature is not None else 0.2,
            max_tokens=max_tokens if max_tokens is not None else DEFAULT_MAX_TOKENS,
            use_tool_calling=bool(use_tool_calling),
            json_mode=True if json_mode is None else bool(json_mode),
            timeout=timeout if timeout is not None else 45.0,
            fallback_provider=fallback_provider,
        )

    @property
    def is_remote_api(self) -> bool:
        """Return whether this provider usually requires an API key."""
        return self.provider not in {"ollama", "lmstudio"}

    @property
    def is_configured(self) -> bool:
        """Return whether this config has enough information for a live call."""
        return not self.is_remote_api or bool(self.api_key)


class LLMClient:
    """Small stdlib-only client for live LLM calls."""

    def __init__(self, config: LLMConfig):
        """Create an LLM client from resolved configuration."""
        self.config = config

    def generate(self, prompt: str, system: str | None = None) -> str:
        """Generate text with the configured provider."""
        if not self.config.is_configured:
            raise LLMUnavailable(
                f"{self.config.provider} is not configured; missing API key or local server."
            )
        if self.config.provider == "anthropic":
            return self._call_anthropic(prompt, system)
        return self._call_openai_compatible(prompt, system)

    def _call_openai_compatible(self, prompt: str, system: str | None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature,
        }
        if self.config.max_tokens is not None:
            payload["max_tokens"] = self.config.max_tokens
        if self.config.json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        if not self.config.base_url:
            raise LLMUnavailable(f"{self.config.provider} base_url is not configured.")
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        data = self._request_json(url, payload, headers)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailable(f"Unexpected response from {self.config.provider}") from exc

    def _call_anthropic(self, prompt: str, system: str | None) -> str:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.config.temperature,
        }
        if self.config.max_tokens is not None:
            payload["max_tokens"] = self.config.max_tokens
        if system:
            payload["system"] = system
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.config.api_key or "",
            "anthropic-version": "2023-06-01",
        }
        if not self.config.base_url:
            raise LLMUnavailable("anthropic base_url is not configured.")
        url = f"{self.config.base_url.rstrip('/')}/messages"
        data = self._request_json(url, payload, headers)
        try:
            return "".join(part.get("text", "") for part in data.get("content", []))
        except AttributeError as exc:
            raise LLMUnavailable("Unexpected response from anthropic") from exc

    def _request_json(
        self, url: str, payload: dict[str, Any], headers: dict[str, str]
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        last_error: Exception | None = None
        for _attempt in range(2):
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self.config.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                continue
            except json.JSONDecodeError as exc:
                raise LLMUnavailable(
                    f"LLM request failed for {self.config.provider}: {exc}"
                ) from exc
        raise LLMUnavailable(
            f"LLM request failed for {self.config.provider}: {last_error}"
        ) from last_error


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        return json.loads(text[start : end + 1])
