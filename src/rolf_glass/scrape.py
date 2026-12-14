"""Scrape the Rolf Glass product catalog into a clean, recommender-friendly dataset.

rolfglass.com runs on Shopify, which exposes a public ``/products.json`` feed.
We page through that feed, then parse each product's HTML description and tags
into structured fields (shape, capacity, drink types, price per glass, etc.).

Run with: ``uv run python -m rolf_glass.scrape``
"""

from __future__ import annotations

import csv
import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

BASE_URL = "https://rolfglass.com"
PAGE_LIMIT = 250  # Shopify's max page size
USER_AGENT = "Mozilla/5.0 (compatible; glass-recommender-hobby-project/0.1)"
DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# Tags that are internal ops/shipping noise rather than product descriptors.
NOISE_TAGS = {
    "rolf glass",
    "smart-pack",
    "upsgroundsaver",
    "uspsgrounddisc",
    "paper catalog",
    "wholesale-only",
    "retail-only",
}

# Shapes for products that lack a "Glass Shape_" tag, inferred from title keywords.
# Order matters: more specific phrases come first.
TITLE_SHAPE_RULES: list[tuple[str, str]] = [
    ("nic & nora", "Nic & Nora"),
    ("glencairn", "Glencairn"),
    ("snifter", "Snifter"),
    ("winetini", "Winetini"),
    ("champagne flute", "Flute"),
    ("iced tea", "Footed Iced Tea"),
    ("martini", "Martini"),
    ("coupe", "Coupe"),
    ("on the rocks", "On the Rocks"),
    ("double old fashioned", "Double Old Fashioned"),
    ("stemless", "Stemless Wine"),
    ("all purpose wine", "All Purpose Wine"),
    ("red wine", "Red Wine"),
    ("white wine", "White Wine"),
    ("pilsner", "Pilsner"),
    ("pint", "Pint"),
    ("mug", "Beer Mug"),
    ("highball", "Cooler Highball"),
    ("cooler", "Cooler Highball"),
    ("tumbler", "Tumbler"),
    ("shot", "Shot"),
    ("decanter", "Decanter"),
    ("pitcher", "Pitcher"),
    ("carafe", "Carafe"),
    ("vase", "Vase"),
    ("all purpose", "All Purpose"),
]

# Drink categories each shape is good for. A shape can map to several drinks.
SHAPE_DRINKS: dict[str, list[str]] = {
    "All Purpose Wine": ["wine"],
    "Balloon Red Wine": ["wine"],
    "Red Wine": ["wine"],
    "White Wine": ["wine"],
    "Stemless Wine": ["wine"],
    "Winetini": ["wine", "cocktail"],
    "Flute": ["champagne"],
    "Stemless Flute": ["champagne"],
    "Coupe": ["champagne", "cocktail"],
    "Martini": ["cocktail"],
    "Nic & Nora": ["cocktail"],
    "Hurricane": ["cocktail"],
    "Squall Hurricane": ["cocktail"],
    "Mixing Glass": ["cocktail"],
    "On the Rocks": ["whiskey", "cocktail"],
    "Double Old Fashioned": ["whiskey", "cocktail"],
    "Whiskey": ["whiskey"],
    "Glencairn": ["whiskey"],
    "Snifter": ["whiskey"],
    "Decanter": ["whiskey", "wine"],
    "Pint": ["beer"],
    "Pilsner": ["beer"],
    "Beer Mug": ["beer"],
    "Cooler Highball": ["cocktail", "water & soft drinks"],
    "Tumbler": ["water & soft drinks"],
    "Room Tumbler": ["water & soft drinks"],
    "Footed Iced Tea": ["water & soft drinks"],
    "All Purpose": ["water & soft drinks", "beer"],
    "Pitcher": ["water & soft drinks"],
    "Carafe": ["water & soft drinks", "wine"],
    "Cordial": ["shots & cordials"],
    "Tequila": ["shots & cordials"],
    "Shot": ["shots & cordials"],
    "Bowl": ["serveware & decor"],
    "Plate": ["serveware & decor"],
    "Jar": ["serveware & decor"],
    "Votive": ["serveware & decor"],
    "Ice Bucket": ["serveware & decor"],
    "Vase": ["serveware & decor"],
}

# Extra tag/title keywords that add a drink category.
KEYWORD_DRINKS: dict[str, str] = {
    "beer": "beer",
    "whiskey": "whiskey",
    "bourbon": "whiskey",
    "scotch": "whiskey",
    "champagne": "champagne",
    "wine glasses": "wine",
    "cocktail": "cocktail",
    "shot glass": "shots & cordials",
}

# Matches "12 Pack", "12pk", "Set of 4", and "MP 4" (master pack of 4).
PACK_RE = re.compile(r"(\d+)\s*(?:pk|pack)\b|(?:set of|\bmp)\s*(\d+)", re.IGNORECASE)
OZ_RE = re.compile(r"(\d+(?:\.\d+)?)\s*oz", re.IGNORECASE)
DIM_RE = re.compile(r"^(H|D|Height|Diameter)\s*:\s*(.+)$", re.IGNORECASE)


@dataclass
class Product:
    """One cleaned Rolf Glass product."""

    id: int
    handle: str
    title: str
    url: str
    price: float
    compare_at_price: float | None
    on_sale: bool
    pack_size: int
    price_per_piece: float
    channel: str  # "retail", "wholesale", or "both"
    available: bool
    sku: str
    glass_shape: str | None
    shape_source: str  # "tag", "title", or "none"
    drink_types: list[str]
    capacity_bucket: str | None
    capacity_oz: float | None
    height_in: float | None
    diameter_in: float | None
    collection: list[str]
    dishwasher_safe: bool | None
    hand_wash_recommended: bool
    made_in: str | None
    decoration: str | None
    description: str
    feature_bullets: list[str]
    tags: list[str]
    image_url: str | None
    image_urls: list[str] = field(default_factory=list)


def fetch_all_products(client: httpx.Client, delay_s: float = 1.0) -> list[dict]:
    """Page through Shopify's ``/products.json`` until an empty page comes back.

    Args:
        client: An httpx client.
        delay_s: Seconds to sleep between pages so we stay polite.

    Returns:
        A list of raw Shopify product dicts.
    """
    products: list[dict] = []
    page = 1
    while True:
        resp = client.get(
            f"{BASE_URL}/products.json", params={"limit": PAGE_LIMIT, "page": page}
        )
        resp.raise_for_status()
        batch = resp.json()["products"]
        if not batch:
            break
        products.extend(batch)
        print(f"  page {page}: {len(batch)} products")
        page += 1
        time.sleep(delay_s)
    return products


def parse_inches(text: str) -> float | None:
    """Turn a dimension like ``8 7/8"`` or ``3.5 in`` into a float number of inches."""
    cleaned = text.replace('"', " ").replace("”", " ").replace("in", " ").strip()
    # Check bare fractions ("3/4") first, else the whole-number branch grabs the "3".
    match = re.match(r"(\d+/\d+)|(\d+(?:\.\d+)?)(?:\s+(\d+/\d+))?", cleaned)
    if not match:
        return None
    only_frac, whole, frac = match.groups()
    if only_frac:
        return float(Fraction(only_frac))
    value = float(whole)
    if frac:
        value += float(Fraction(frac))
    return round(value, 3)


def parse_body(body_html: str) -> tuple[str, list[str]]:
    """Split a product's HTML body into prose description and bullet features.

    Args:
        body_html: Raw HTML from Shopify.

    Returns:
        ``(description, bullets)`` where description is plain-text paragraphs and
        bullets are the "• ..." spec lines.
    """
    soup = BeautifulSoup(body_html or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    paragraphs: list[str] = []
    bullets: list[str] = []
    blocks = soup.find_all(["p", "li"]) or [soup]
    for block in blocks:
        text = block.get_text()
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("•") or block.name == "li":
                bullets.append(line.lstrip("•").strip())
            else:
                paragraphs.append(line)
    description = "\n\n".join(paragraphs)
    return description, [b for b in bullets if b]


def parse_bullets(bullets: list[str]) -> dict:
    """Extract structured specs (oz, dimensions, care, origin, decoration) from bullets."""
    out: dict = {
        "capacity_oz": None,
        "height_in": None,
        "diameter_in": None,
        "dishwasher_safe": None,
        "hand_wash_recommended": False,
        "made_in": None,
        "decoration": None,
    }
    for b in bullets:
        low = b.lower()
        if dim := DIM_RE.match(b):
            key = "height_in" if dim.group(1).lower().startswith("h") else "diameter_in"
            out[key] = parse_inches(dim.group(2))
        elif "dishwasher" in low:
            out["dishwasher_safe"] = True
            if "hand" in low:
                out["hand_wash_recommended"] = True
        elif "hand" in low and "wash" in low:
            out["hand_wash_recommended"] = True
            if "only" in low:
                out["dishwasher_safe"] = False
        elif any(w in low for w in ("engraved", "etched", "cut", "polished")):
            out["decoration"] = b
        elif (
            any(w in low for w in ("made", "glass", "import", "domestic"))
            and not out["made_in"]
        ):
            out["made_in"] = b
        if out["capacity_oz"] is None and (oz := OZ_RE.fullmatch(b.strip())):
            out["capacity_oz"] = float(oz.group(1))
    return out


def parse_pack_size(title: str, tags: list[str]) -> int:
    """Figure out how many pieces are in the listing ("Set of 4", "12 Pack", etc.)."""
    if m := PACK_RE.search(title):
        return int(m.group(1) or m.group(2))
    for t in tags:
        if m := PACK_RE.search(t):
            return int(m.group(1) or m.group(2))
    return 1


def infer_shape(title: str, tags: list[str]) -> tuple[str | None, str]:
    """Return ``(shape, source)``, preferring the Shopify tag and falling back to title."""
    for t in tags:
        if t.startswith("Glass Shape_"):
            return t.split("_", 1)[1], "tag"
    low = title.lower()
    for keyword, shape in TITLE_SHAPE_RULES:
        if keyword in low:
            return shape, "title"
    return None, "none"


def infer_drinks(shape: str | None, title: str, tags: list[str]) -> list[str]:
    """Combine shape mapping and keyword hints into a sorted list of drink categories."""
    drinks = set(SHAPE_DRINKS.get(shape or "", []))
    haystack = " ".join([title, *tags]).lower()
    for keyword, drink in KEYWORD_DRINKS.items():
        if keyword in haystack:
            drinks.add(drink)
    if not drinks:
        drinks.add("other")
    return sorted(drinks)


def clean_product(raw: dict) -> Product:
    """Turn one raw Shopify product dict into a :class:`Product`."""
    variant = raw["variants"][0]
    tags: list[str] = raw.get("tags", [])
    tag_set = {t.lower() for t in tags}
    title = raw["title"].strip()

    description, bullets = parse_body(raw.get("body_html", ""))
    specs = parse_bullets(bullets)
    if specs["capacity_oz"] is None and (oz := OZ_RE.search(title)):
        specs["capacity_oz"] = float(oz.group(1))

    shape, shape_source = infer_shape(title, tags)
    price = float(variant["price"])
    compare = (
        float(variant["compare_at_price"]) if variant.get("compare_at_price") else None
    )
    pack = parse_pack_size(title, tags)

    if "wholesale-only" in tag_set:
        channel = "wholesale"
    elif "retail-only" in tag_set:
        channel = "retail"
    else:
        channel = "both"

    images = [img["src"] for img in raw.get("images", [])]
    descriptive_tags = [
        t
        for t in tags
        if t.lower() not in NOISE_TAGS and not t.isdigit() and "_" not in t
    ]

    return Product(
        id=raw["id"],
        handle=raw["handle"],
        title=title,
        url=f"{BASE_URL}/products/{raw['handle']}",
        price=price,
        compare_at_price=compare,
        on_sale=bool(compare and compare > price),
        pack_size=pack,
        price_per_piece=round(price / pack, 2),
        channel=channel,
        available=bool(variant.get("available")),
        sku=variant.get("sku") or "",
        glass_shape=shape,
        shape_source=shape_source,
        drink_types=infer_drinks(shape, title, tags),
        capacity_bucket=next(
            (t.split("_", 1)[1] for t in tags if t.startswith("Capacity_")), None
        ),
        collection=[
            t.split("_", 1)[1]
            for t in tags
            if t.startswith("Collection_")
            and t not in ("Collection_2 Packs", "Collection_Sale")
        ],
        description=description,
        feature_bullets=bullets,
        tags=descriptive_tags,
        image_url=images[0] if images else None,
        image_urls=images,
        **specs,
    )


def write_jsonl(path: Path, records: list[dict], scraped_at: str) -> None:
    """Write one JSON object per line, stamping each with the scrape timestamp."""
    with path.open("w") as f:
        for rec in records:
            f.write(json.dumps({**rec, "scraped_at": scraped_at}, ensure_ascii=False))
            f.write("\n")


def save(
    products: list[Product],
    raw: list[dict],
    scraped_at: str,
    out_dir: Path = DATA_DIR,
) -> None:
    """Write cleaned + raw data as pretty JSON, JSONL snapshots, and a flat CSV.

    The JSONL files under ``data/snapshots/<date>/`` are what get uploaded to the
    Databricks volume. Each scrape lands in its own dated folder so Auto Loader
    picks up new snapshots incrementally.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [asdict(p) for p in products]
    (out_dir / "raw_products.json").write_text(json.dumps(raw, indent=2))
    (out_dir / "products.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False)
    )

    # e.g. "2026-12-14T21:15:00+00:00" -> "20261214T211500"
    snap_id = scraped_at.replace("-", "").replace(":", "")[:15]
    snap_dir = out_dir / "snapshots" / snap_id
    (snap_dir / "products").mkdir(parents=True, exist_ok=True)
    (snap_dir / "shopify_raw").mkdir(parents=True, exist_ok=True)
    write_jsonl(snap_dir / "products" / "products.jsonl", rows, scraped_at)
    write_jsonl(snap_dir / "shopify_raw" / "shopify_raw.jsonl", raw, scraped_at)

    with (out_dir / "products.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        for r in rows:
            writer.writerow(
                {k: " | ".join(v) if isinstance(v, list) else v for k, v in r.items()}
            )


def main() -> None:
    """Scrape, clean, and save the full catalog."""
    print(f"Scraping {BASE_URL} ...")
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30) as client:
        raw = fetch_all_products(client)
    products = [clean_product(r) for r in raw]
    scraped_at = datetime.now(UTC).isoformat(timespec="seconds")
    save(products, raw, scraped_at)
    print(f"Saved {len(products)} products to {DATA_DIR}")


if __name__ == "__main__":
    main()
