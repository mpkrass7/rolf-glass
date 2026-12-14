"""Run a handful of test personas through the recommender and print the picks.

A quick vibe check after changing prompts, filters, or the catalog.
Usage: uv run python scripts/try_personas.py
"""

from rolf_glass.recommender import Filters, default_recommender

PERSONAS: dict[str, Filters] = {
    "Draft pour, nerdy Pittsburgher": Filters(
        drink_types=["beer"],
        max_price_per_glass=30,
        about="Cold draft after work, chess, a dog, nerdy-but-nice things.",
    ),
    "Whiskey nerd on a budget": Filters(
        drink_types=["whiskey"],
        max_price_per_glass=20,
        about="I collect small-batch bourbon and want a proper nosing glass. Cheap though.",
    ),
    "Beach house cocktail host": Filters(
        drink_types=["cocktail"],
        about="We have a place on the Outer Banks and host big margarita nights.",
    ),
    "Gift for a fly-fishing dad": Filters(
        about="Gift for my dad. He fly fishes every weekend and drinks Scotch.",
    ),
    "Fancy champagne toast": Filters(
        drink_types=["champagne"],
        size="medium",
        about="Our wedding toast. Elegant, timeless, a little art deco.",
    ),
}


def main() -> None:
    """Print the top pick and runner-ups for each persona."""
    rec = default_recommender()
    for name, f in PERSONAS.items():
        out = rec.recommend(f)
        print(
            f"\n=== {name}  ({out.candidates_considered} candidates, llm={out.used_llm})"
        )
        if not out.top_pick:
            print("  no matches:", out.intro)
            continue
        t = out.top_pick
        print(
            f"  TOP: {t.glass.name}  ${t.glass.min_price_per_piece}/glass  | {t.headline}"
        )
        print(f"       {t.why}")
        for r in out.runners_up:
            print(f"   +  {r.glass.name}  ${r.glass.min_price_per_piece}/glass")


if __name__ == "__main__":
    main()
