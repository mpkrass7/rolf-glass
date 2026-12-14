"""Unit tests for the Rolf Glass scraper's parsing helpers."""

import pytest

from rolf_glass.scrape import (
    clean_product,
    infer_drinks,
    infer_shape,
    parse_body,
    parse_bullets,
    parse_inches,
    parse_pack_size,
)

SAMPLE_BODY = (
    "<p>The Starfish collection brings the shore into your every day.</p>\n"
    "<p>• Dishwasher safe<br>• Domestic glass<br>• Diamond-wheel engraved in the USA"
    '<br>• 18oz<br>• H: 8 7/8" <br>• D: 3 1/2"</p>'
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [('8 7/8"', 8.875), ('3 1/2"', 3.5), ("5.75", 5.75), ('3/4"', 0.75), ("n/a", None)],
)
def test_parse_inches(text: str, expected: float | None) -> None:
    assert parse_inches(text) == expected


def test_parse_body_splits_prose_and_bullets() -> None:
    desc, bullets = parse_body(SAMPLE_BODY)
    assert desc.startswith("The Starfish collection")
    assert bullets[0] == "Dishwasher safe"
    assert "18oz" in bullets


def test_parse_bullets_extracts_specs() -> None:
    _, bullets = parse_body(SAMPLE_BODY)
    specs = parse_bullets(bullets)
    assert specs["capacity_oz"] == 18.0
    assert specs["height_in"] == 8.875
    assert specs["diameter_in"] == 3.5
    assert specs["dishwasher_safe"] is True
    assert specs["made_in"] == "Domestic glass"
    assert specs["decoration"] == "Diamond-wheel engraved in the USA"


def test_hand_wash_only_is_not_dishwasher_safe() -> None:
    specs = parse_bullets(["Hand-wash only"])
    assert specs["dishwasher_safe"] is False
    assert specs["hand_wash_recommended"] is True


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Starfish 18oz All Purpose Wine | 12 Pack", 12),
        ("Heron 16oz Footed Iced Tea Glass | Set of 4", 4),
        ("Bourbon Street Cocktail Mixing Glass | MP 4", 4),
        ("Bourbon Street Cocktail Mixing Glass", 1),
    ],
)
def test_parse_pack_size(title: str, expected: int) -> None:
    assert parse_pack_size(title, []) == expected


def test_infer_shape_prefers_tag_then_title() -> None:
    assert infer_shape("Anything", ["Glass Shape_Pint"]) == ("Pint", "tag")
    assert infer_shape("Diamond 5oz Nic & Nora Cocktail Glass", []) == (
        "Nic & Nora",
        "title",
    )
    assert infer_shape("Mystery Object", []) == (None, "none")


def test_infer_drinks_combines_shape_and_keywords() -> None:
    assert infer_drinks("Double Old Fashioned", "Rocks Glass", []) == [
        "cocktail",
        "whiskey",
    ]
    assert infer_drinks(None, "Weird thing", []) == ["other"]


def test_clean_product_end_to_end() -> None:
    raw = {
        "id": 1,
        "handle": "starfish-18oz",
        "title": "Starfish 18oz All Purpose Wine | 12 Pack",
        "body_html": SAMPLE_BODY,
        "tags": [
            "Glass Shape_All Purpose Wine",
            "Capacity_15oz to 19oz",
            "Collection_Starfish",
            "Collection_Sale",
            "wholesale-only",
            "smart-pack",
            "Wine Glasses",
        ],
        "variants": [
            {"price": "197.55", "compare_at_price": None, "available": True, "sku": "X"}
        ],
        "images": [{"src": "https://cdn/img.jpg"}],
    }
    p = clean_product(raw)
    assert p.pack_size == 12
    assert p.price_per_piece == 16.46
    assert p.channel == "wholesale"
    assert p.collection == ["Starfish"]
    assert p.drink_types == ["wine"]
    assert p.tags == ["Wine Glasses"]
    assert p.url == "https://rolfglass.com/products/starfish-18oz"
