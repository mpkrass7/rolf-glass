"""FastAPI backend for the glass recommender.

Run locally with: ``uv run uvicorn rolf_glass.api:app --reload``
Serves the built React app from ``web/dist`` when it exists.
"""

from __future__ import annotations

import logging
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from rolf_glass.recommender import (
    Filters,
    Recommender,
    RecommendResponse,
    default_recommender,
)

logging.basicConfig(level=logging.INFO)
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
DRINK_ORDER = [
    "beer",
    "wine",
    "whiskey",
    "cocktail",
    "champagne",
    "shots & cordials",
    "water & soft drinks",
    "serveware & decor",
]

state: dict[str, Recommender] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Load the catalog and vector index once at startup."""
    state["rec"] = await run_in_threadpool(default_recommender)
    yield


app = FastAPI(title="Rolf Glass Recommender", lifespan=lifespan)
# Permissive CORS so the widget can be embedded on another site later.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.get("/api/options")
def options() -> dict:
    """Form options: drink types with counts, and the price range per glass."""
    glasses = state["rec"].glasses
    counts = Counter(d for g in glasses for d in g.drink_types)
    prices = [g.min_price_per_piece for g in glasses]
    return {
        "drink_types": [
            {"value": d, "count": counts[d]} for d in DRINK_ORDER if counts[d]
        ],
        "price_min": min(prices),
        "price_max": max(prices),
        "glass_count": len(glasses),
    }


@app.post("/api/recommend")
async def recommend(filters: Filters) -> RecommendResponse:
    """Return a top pick and runner-ups for the submitted form."""
    return await run_in_threadpool(state["rec"].recommend, filters)


if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
