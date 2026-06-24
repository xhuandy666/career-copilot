"""Taste normalization for project selection."""

from __future__ import annotations

import re
from typing import Any

from career_agent.defaults import DEFAULT_TASTE

TAG_MAP = {
    "python": "python",
    "langgraph": "langgraph",
    "langchain": "langchain",
    "llamaindex": "llamaindex",
    "llama-index": "llamaindex",
    "agent": "agent-engineering",
    "tool": "tool-use",
    "工具": "tool-use",
    "planning": "planning",
    "规划": "planning",
    "memory": "memory",
    "记忆": "memory",
    "rag": "rag",
    "向量": "vector-db",
    "chroma": "vector-db",
    "milvus": "vector-db",
    "面试": "interview-friendly",
    "smoke": "smoke-test",
    "本地": "local-run",
    "docker": "local-docker",
    "工程": "engineering",
    "api": "llm-api",
}

AVOID_MAP = {
    "纯前端": "pure-frontend",
    "frontend only": "pure-frontend",
    "多机": "multi-node",
    "多卡": "multi-gpu",
    "gpu": "gpu-heavy",
    "云": "cloud-heavy",
    "论文": "paper-only",
    "训练": "training-heavy",
}

NEGATIVE_MARKERS = ("不要", "不想", "避免", "不希望", "avoid", "no ")


def normalize_taste(value: object | None) -> dict[str, Any]:
    """Normalize taste text or JSON into prefer/avoid tags."""
    if isinstance(value, dict):
        prefer = _dedupe(value.get("prefer_tags") or [])
        avoid = _dedupe(value.get("avoid_tags") or [])
        return {
            "taste_text": str(value.get("taste_text") or DEFAULT_TASTE),
            "prefer_tags": prefer or _tags_from_text(str(value.get("taste_text") or ""))[0],
            "avoid_tags": avoid or _tags_from_text(str(value.get("taste_text") or ""))[1],
        }
    text = str(value or DEFAULT_TASTE)
    prefer, avoid = _tags_from_text(text)
    return {
        "taste_text": text,
        "prefer_tags": prefer or ["python", "agent-engineering", "langgraph"],
        "avoid_tags": avoid,
    }


def _tags_from_text(text: str) -> tuple[list[str], list[str]]:
    lower = text.lower()
    prefer: list[str] = []
    avoid: list[str] = []
    chunks = re.split(r"[,，;；+、\n]", text)
    for chunk in chunks:
        normalized = chunk.strip().lower()
        if not normalized:
            continue
        is_negative = any(marker in normalized for marker in NEGATIVE_MARKERS)
        target = avoid if is_negative else prefer
        mapping = AVOID_MAP if is_negative else TAG_MAP
        for key, tag in mapping.items():
            if key.lower() in normalized:
                target.append(tag)
    if any(key in lower for key in ("不要", "不想", "避免", "不希望")):
        for key, tag in AVOID_MAP.items():
            if key.lower() in lower:
                avoid.append(tag)
    return _dedupe(prefer), _dedupe(avoid)


def _dedupe(items: list[Any]) -> list[str]:
    seen = set()
    result = []
    for item in items:
        tag = str(item).strip()
        if tag and tag not in seen:
            result.append(tag)
            seen.add(tag)
    return result
