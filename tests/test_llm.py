from __future__ import annotations

import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from career_agent.llm import LLMClient, LLMConfig


class LlmTests(unittest.TestCase):
    def test_provider_configs_cover_requested_models(self) -> None:
        env = {
            "OPENAI_API_KEY": "openai-key",
            "ANTHROPIC_API_KEY": "anthropic-key",
            "DEEPSEEK_API_KEY": "deepseek-key",
            "DASHSCOPE_API_KEY": "qwen-key",
            "MOONSHOT_API_KEY": "kimi-key",
        }
        with patch.dict(os.environ, env, clear=False):
            providers = {
                "openai": "OPENAI_API_KEY",
                "anthropic": "ANTHROPIC_API_KEY",
                "deepseek": "DEEPSEEK_API_KEY",
                "qwen": "DASHSCOPE_API_KEY",
                "kimi": "MOONSHOT_API_KEY",
            }
            for provider, env_name in providers.items():
                config = LLMConfig.from_values(provider=provider)
                self.assertEqual(config.api_key, env[env_name])
                self.assertTrue(config.base_url)
                self.assertTrue(config.model)

    def test_default_llm_max_tokens_is_sized_for_report_generation(self) -> None:
        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        self.assertGreaterEqual(config.max_tokens, 6000)

    def test_openai_compatible_request_omits_max_tokens_when_unset(self) -> None:
        captured_payload: dict[str, object] = {}

        def fake_urlopen(request, timeout: float):
            del timeout
            captured_payload.update(json.loads(request.data.decode("utf-8")))
            return _FakeResponse({"choices": [{"message": {"content": "ok"}}]})

        config = LLMConfig.from_values(provider="qwen", api_key="test-key")
        config = config.__class__(
            provider=config.provider,
            model=config.model,
            api_key=config.api_key,
            base_url=config.base_url,
            temperature=config.temperature,
            max_tokens=None,
            json_mode=config.json_mode,
            timeout=config.timeout,
        )
        with patch("career_agent.llm.urllib.request.urlopen", side_effect=fake_urlopen):
            result = LLMClient(config).generate("prompt")

        self.assertEqual(result, "ok")
        self.assertNotIn("max_tokens", captured_payload)

    def test_openai_compatible_request_retries_once_on_transient_url_error(self) -> None:
        calls = 0

        def fake_urlopen(request, timeout: float):
            nonlocal calls
            del request, timeout
            calls += 1
            if calls == 1:
                raise urllib.error.URLError("timeout")
            return _FakeResponse({"choices": [{"message": {"content": "ok"}}]})

        config = LLMConfig.from_values(provider="deepseek", api_key="test-key")
        with patch("career_agent.llm.urllib.request.urlopen", side_effect=fake_urlopen):
            result = LLMClient(config).generate("prompt")

        self.assertEqual(result, "ok")
        self.assertEqual(calls, 2)


class _FakeResponse:
    def __init__(self, payload: dict[str, object]):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


if __name__ == "__main__":
    unittest.main()
