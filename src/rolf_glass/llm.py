"""Thin wrapper around Databricks Foundation Models, called through Unity Gateway.

Auth comes from your Databricks CLI profile (OAuth), so there are no tokens in code.
Override the defaults with env vars:

- ``DATABRICKS_CONFIG_PROFILE`` (default ``stablebox``)
- ``ROLF_CHAT_MODEL`` (default ``system.ai.claude-sonnet-5-5``)
- ``ROLF_EMBED_MODEL`` (default ``system.ai.gte-large-en``)
"""

from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
from databricks.sdk import WorkspaceClient
from databricks_openai import DatabricksOpenAI

PROFILE = os.getenv("DATABRICKS_CONFIG_PROFILE", "stablebox")
CHAT_MODEL = os.getenv("ROLF_CHAT_MODEL", "system.ai.claude-sonnet-5-5")
EMBED_MODEL = os.getenv("ROLF_EMBED_MODEL", "system.ai.gte-large-en")
EMBED_BATCH = 64


@lru_cache(maxsize=1)
def get_client() -> DatabricksOpenAI:
    """Return a cached OpenAI-compatible client pointed at the workspace's Unity Gateway."""
    ws = WorkspaceClient(profile=PROFILE)
    return DatabricksOpenAI(workspace_client=ws, use_ai_gateway_native_api=True)


def embed(texts: list[str]) -> np.ndarray:
    """Embed texts in batches and return an L2-normalized ``(n, dim)`` float32 array."""
    client = get_client()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        batch = texts[i : i + EMBED_BATCH]
        resp = client.embeddings.create(model=EMBED_MODEL, input=batch)
        vectors.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
    arr = np.asarray(vectors, dtype=np.float32)
    return arr / np.linalg.norm(arr, axis=1, keepdims=True)


def chat_json(system: str, user: str, max_tokens: int = 1500) -> str:
    """Send one system + user message and return the raw text reply."""
    resp = get_client().chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        max_tokens=max_tokens,
    )
    return content_text(resp.choices[0].message.content)


def content_text(content: str | list | None) -> str:
    """Flatten a chat reply to plain text.

    Claude through Unity Gateway can return a list of content blocks (e.g. a
    reasoning block plus a text block) instead of a plain string. Keep only text.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        block = block if isinstance(block, dict) else getattr(block, "__dict__", {})
        if block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)
