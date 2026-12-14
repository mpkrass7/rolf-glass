"""Load scraped products and collapse duplicate listings into unique glasses.

Rolf Glass often sells the same glass as a set of 2, a set of 4, and a wholesale
12-pack. For recommendations we want one card per glass with its buying options.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

_NEW_RE = re.compile(r"\(new\)", re.IGNORECASE)
_PACK_RE = re.compile(
    r"\|\s*(set of\s*\d+|\d+\s*(pk|pack)|mp\s*\d+)\s*$|\b(set of\s*\d+|\d+\s*(pk|pack))\b",
    re.IGNORECASE,
)
# A "| Set of 4" style segment anywhere in the title (usually the end, not always).
_PACK_SUFFIX_RE = re.compile(
    r"\s*\|\s*(set of\s*\d+|\d+\s*(pk|pack)|mp\s*\d+)(?=\s*\||\s*$)", re.IGNORECASE
)


class BuyOption(BaseModel):
    """One way to buy a glass (a specific listing/pack size)."""

    product_id: int
    pack_size: int
    price: float
    price_per_piece: float
    compare_at_price: float | None
    on_sale: bool
    channel: str
    available: bool
    url: str


class Glass(BaseModel):
    """A unique glass design, with every pack size it's sold in."""

    key: str
    name: str
    glass_shape: str | None
    drink_types: list[str]
    capacity_oz: float | None
    height_in: float | None
    diameter_in: float | None
    collection: list[str]
    dishwasher_safe: bool | None
    made_in: str | None
    decoration: str | None
    description: str
    feature_bullets: list[str]
    tags: list[str]
    image_url: str | None
    image_urls: list[str]
    options: list[BuyOption]
    min_price_per_piece: float
    search_text: str


def glass_key(title: str) -> str:
    """Normalize a listing title so all pack sizes of the same glass share a key."""
    t = _NEW_RE.sub("", title)
    t = _PACK_RE.sub("", t)
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def display_name(title: str) -> str:
    """Strip the pack-size suffix and "(NEW)" from a title for display."""
    t = _NEW_RE.sub("", title).strip()
    return _PACK_SUFFIX_RE.sub("", t).strip()


def build_search_text(g: dict) -> str:
    """Assemble the text we embed for a glass."""
    parts = [
        g["name"],
        f"Shape: {g['glass_shape'] or 'unknown'}",
        f"Good for: {', '.join(g['drink_types'])}",
        f"Capacity: {g['capacity_oz']} oz" if g["capacity_oz"] else "",
        f"Collection: {', '.join(g['collection'])}" if g["collection"] else "",
        f"Themes: {', '.join(g['tags'])}" if g["tags"] else "",
        g["decoration"] or "",
        g["made_in"] or "",
        g["description"],
    ]
    return "\n".join(p for p in parts if p)


def collapse(products: list[dict]) -> list[Glass]:
    """Group product listings into unique :class:`Glass` objects.

    Args:
        products: Cleaned product dicts (from ``data/products.json``).

    Returns:
        Glasses sorted by name, each with buy options sorted by pack size.
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for p in products:
        groups[glass_key(p["title"])].append(p)

    glasses: list[Glass] = []
    for key, items in groups.items():
        # The listing with the richest description is the "canonical" one.
        base = max(items, key=lambda p: len(p["description"] or ""))
        options = sorted(
            (
                BuyOption(
                    product_id=p["id"],
                    pack_size=p["pack_size"],
                    price=p["price"],
                    price_per_piece=p["price_per_piece"],
                    compare_at_price=p["compare_at_price"],
                    on_sale=p["on_sale"],
                    channel=p["channel"],
                    available=p["available"],
                    url=p["url"],
                )
                for p in items
            ),
            key=lambda o: (o.pack_size, o.price),
        )
        g = {
            "key": key,
            "name": display_name(base["title"]),
            "glass_shape": base["glass_shape"],
            "drink_types": sorted({d for p in items for d in p["drink_types"]}),
            "capacity_oz": base["capacity_oz"],
            "height_in": base["height_in"],
            "diameter_in": base["diameter_in"],
            "collection": base["collection"],
            "dishwasher_safe": base["dishwasher_safe"],
            "made_in": base["made_in"],
            "decoration": base["decoration"],
            "description": base["description"],
            "feature_bullets": base["feature_bullets"],
            "tags": sorted({t for p in items for t in p["tags"]}),
            "image_url": base["image_url"],
            "image_urls": base["image_urls"],
        }
        glasses.append(
            Glass(
                **g,
                options=options,
                min_price_per_piece=min(o.price_per_piece for o in options),
                search_text=build_search_text(g),
            )
        )
    return sorted(glasses, key=lambda g: g.name)


def load_glasses(path: Path = DATA_DIR / "products.json") -> list[Glass]:
    """Load the scraped catalog from disk and collapse it into unique glasses."""
    return collapse(json.loads(path.read_text()))
