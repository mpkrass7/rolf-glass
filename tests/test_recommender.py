"""Tests for duplicate collapsing and hard filters (no network calls)."""

from rolf_glass.catalog import collapse, display_name, glass_key
from rolf_glass.recommender import Filters, apply_filters, diverse_top, extract_json


def product(title: str, pack: int, price: float, **kw) -> dict:
    """Minimal cleaned product dict for tests."""
    base = {
        "id": hash(title) % 10_000,
        "title": title,
        "url": f"https://rolfglass.com/products/{pack}",
        "price": price,
        "compare_at_price": None,
        "on_sale": False,
        "pack_size": pack,
        "price_per_piece": round(price / pack, 2),
        "channel": "wholesale" if pack == 12 else "retail",
        "available": True,
        "glass_shape": "Pint",
        "drink_types": ["beer"],
        "capacity_oz": 16.0,
        "height_in": 5.75,
        "diameter_in": 3.5,
        "collection": ["Fly Fishing"],
        "dishwasher_safe": True,
        "made_in": "US made glassware",
        "decoration": "Sand engraved",
        "description": "A pint.",
        "feature_bullets": [],
        "tags": ["Beer"],
        "image_url": None,
        "image_urls": [],
    }
    return base | kw


def test_glass_key_ignores_pack_size_and_new_flag() -> None:
    a = glass_key("Fly Fishing 16oz Beer Pint Glass | Set of 4 (NEW)")
    b = glass_key("Fly Fishing 16oz Beer Pint Glass | 12 Pack")
    assert a == b == "fly fishing 16oz beer pint glass"
    assert (
        display_name("Sugar Skull 16oz Pint | Set of 2 (NEW)")
        == "Sugar Skull 16oz Pint"
    )


def test_collapse_merges_pack_sizes() -> None:
    glasses = collapse(
        [
            product("Fly Fishing 16oz Beer Pint Glass | Set of 2", 2, 35.95),
            product("Fly Fishing 16oz Beer Pint Glass | Set of 4", 4, 64.95),
            product("Fly Fishing 16oz Beer Pint Glass | 12 Pack", 12, 197.55),
            product("Heron 17oz Pint | Set of 4", 4, 74.95, collection=["Heron"]),
        ]
    )
    assert len(glasses) == 2
    fly = next(g for g in glasses if g.name.startswith("Fly"))
    assert [o.pack_size for o in fly.options] == [2, 4, 12]
    assert fly.min_price_per_piece == 16.24  # set of 4 beats the 12-pack here


def test_filters_are_hard_rules() -> None:
    glasses = collapse(
        [
            product("Cheap Pint | Set of 4", 4, 40.0),
            product("Fancy Pint | Set of 4", 4, 160.0),
            product(
                "Red Wine | Set of 4", 4, 60.0, drink_types=["wine"], capacity_oz=8.0
            ),
            product("Hand Wash Pint | Set of 4", 4, 40.0, dishwasher_safe=False),
        ]
    )
    names = lambda f: sorted(g.name for g in apply_filters(glasses, f))
    assert names(Filters(drink_types=["wine"])) == ["Red Wine"]
    assert "Fancy Pint" not in names(Filters(max_price_per_glass=20))
    assert names(Filters(size="small")) == ["Red Wine"]
    assert "Hand Wash Pint" not in names(Filters(dishwasher_safe_only=True))


def test_diverse_top_avoids_repeat_collections() -> None:
    glasses = collapse(
        [
            product("A Pint | Set of 4", 4, 40.0, collection=["Fish"]),
            product("B Pint | Set of 4", 4, 40.0, collection=["Fish"]),
            product("C Pint | Set of 4", 4, 40.0, collection=["Heron"]),
        ]
    )
    ranked = [(g, 1.0 - i / 10) for i, g in enumerate(glasses)]
    top = diverse_top(ranked, 2)
    assert [g.name for g, _ in top] == ["A Pint", "C Pint"]


def test_extract_json_handles_code_fences() -> None:
    assert extract_json('```json\n{"intro": "hi"}\n```') == {"intro": "hi"}


def test_display_name_strips_pack_in_middle() -> None:
    assert (
        display_name("Modern Whiskey 9.8oz Glass | Set of 4 | Mid-Century")
        == "Modern Whiskey 9.8oz Glass | Mid-Century"
    )
