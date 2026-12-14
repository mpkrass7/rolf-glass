"""Bundle the catalog, its embeddings, and the prompt for the Cloudflare Worker.

The Worker can't call Databricks, so we embed every glass here with
BAAI/bge-base-en-v1.5, the same open model Cloudflare Workers AI serves as
``@cf/baai/bge-base-en-v1.5``. At request time the Worker embeds only the
user's text with that model, so both sides land in the same vector space.

Vectors are int8-quantized (one scale per vector) to keep the bundle small.

Usage: uv run --group export python scripts/export_worker_data.py
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from rolf_glass.catalog import Glass, load_glasses
from rolf_glass.recommender import SYSTEM_PROMPT

MODEL = "BAAI/bge-base-en-v1.5"
OUT = Path(__file__).resolve().parents[1] / "worker" / "src" / "data" / "catalog.json"

# Only what the Worker and UI need (keeps the bundle lean).
KEEP = [
    "key",
    "name",
    "glass_shape",
    "drink_types",
    "capacity_oz",
    "height_in",
    "diameter_in",
    "collection",
    "dishwasher_safe",
    "made_in",
    "decoration",
    "description",
    "image_url",
    "options",
    "min_price_per_piece",
]


def quantize(vectors: np.ndarray) -> tuple[str, list[float]]:
    """Int8-quantize each row with its own scale; return base64 bytes and scales."""
    scales = np.abs(vectors).max(axis=1) / 127.0
    q = np.round(vectors / scales[:, None]).astype(np.int8)
    return base64.b64encode(q.tobytes()).decode(), [float(s) for s in scales]


def public_glasses(glasses: list[Glass]) -> list[Glass]:
    """Drop wholesale listings, which need a Rolf Glass trade login.

    Glasses sold only wholesale are removed, and ``min_price_per_piece`` is
    recomputed from retail sets so the budget filter matches what visitors pay.
    """
    out = []
    for g in glasses:
        retail = [o for o in g.options if o.channel != "wholesale"]
        if retail:
            min_price = min(o.price_per_piece for o in retail)
            out.append(
                g.model_copy(
                    update={"options": retail, "min_price_per_piece": min_price}
                )
            )
    return out


def main() -> None:
    """Embed the public catalog and write ``worker/src/data/catalog.json``."""
    glasses = public_glasses(load_glasses())
    print(f"Embedding {len(glasses)} glasses with {MODEL} ...")
    model = TextEmbedding(MODEL)
    vectors = np.array(
        list(model.embed([g.search_text for g in glasses])), dtype=np.float32
    )
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)

    q_b64, scales = quantize(vectors)
    payload = {
        "embedding_model": "@cf/baai/bge-base-en-v1.5",
        "dim": int(vectors.shape[1]),
        "system_prompt": SYSTEM_PROMPT,
        "glasses": [g.model_dump(include=set(KEEP)) for g in glasses],
        "vectors_int8_b64": q_b64,
        "scales": scales,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
