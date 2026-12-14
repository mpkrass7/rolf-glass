"""The recommender: hard filters -> vector search -> LLM picks and explains.

1. Hard filters (drink type, budget, size, dishwasher) are plain Python, so they
   are guaranteed. A $40 glass never sneaks past a $20 budget.
2. A small in-memory vector index ranks the survivors by how close each glass's
   description is to what the person wrote about themselves.
3. Claude reads the top candidates and picks one favorite plus a few runner-ups,
   explaining each choice in plain language.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from rolf_glass import llm
from rolf_glass.catalog import DATA_DIR, Glass, load_glasses

log = logging.getLogger(__name__)

Size = Literal["small", "medium", "large"]
SIZE_RANGES: dict[str, tuple[float, float]] = {
    "small": (0, 9),  # shots, cordials, small rocks
    "medium": (9, 15),  # most rocks, flutes, smaller wine
    "large": (15, 1000),  # pints, big wine bowls, coolers
}
CANDIDATES_FOR_LLM = 15
NUM_RUNNERS_UP = 3

SYSTEM_PROMPT = """\
You are the friendly glassware expert at Rolf Glass, a family-owned glass studio \
in Pennsylvania that designs and engraves its own glassware.

Someone filled out a short form. You get what they wrote plus a shortlist of glasses \
that already match their hard filters (drink type, budget, size). Pick the glass that \
fits this specific person best, and a few runner-ups.

Rules:
- Only choose glasses from the shortlist, using their exact "key".
- Speak to the person directly ("you"), warm and specific, no fluff. Reference \
details they mentioned and concrete details of the glass (shape, size, design, \
how it's made). Never invent features that aren't in the description.
- Runner-ups should give real variety: different collections or shapes, not four \
versions of the same design.
- Keep "why" for the top pick to 2-4 sentences, and runner-ups to 1-2 sentences.

Reply with ONLY a JSON object, no markdown:
{"intro": "<one short sentence summarizing what you looked for>",
 "top_pick": {"key": "...", "headline": "<3-6 word hook, no glass name>", "why": "..."},
 "runners_up": [{"key": "...", "why": "..."}]}
"""


class Filters(BaseModel):
    """What the person picked on the form."""

    drink_types: list[str] = Field(default_factory=list)
    max_price_per_glass: float | None = None
    size: Size | None = None
    dishwasher_safe_only: bool = False
    about: str = ""


class Recommendation(BaseModel):
    """One recommended glass and why."""

    glass: Glass
    why: str
    headline: str | None = None
    match_score: float


class RecommendResponse(BaseModel):
    """Everything the UI needs to render results."""

    intro: str
    top_pick: Recommendation | None
    runners_up: list[Recommendation]
    candidates_considered: int
    used_llm: bool


def apply_filters(glasses: list[Glass], f: Filters) -> list[Glass]:
    """Return glasses that pass every hard filter."""
    wanted = set(f.drink_types)
    out = []
    for g in glasses:
        if wanted and not wanted & set(g.drink_types):
            continue
        if (
            f.max_price_per_glass is not None
            and g.min_price_per_piece > f.max_price_per_glass
        ):
            continue
        if f.dishwasher_safe_only and g.dishwasher_safe is not True:
            continue
        if f.size:
            lo, hi = SIZE_RANGES[f.size]
            if g.capacity_oz is None or not lo <= g.capacity_oz < hi:
                continue
        out.append(g)
    return out


def build_query(f: Filters) -> str:
    """Text we embed for the person. Falls back to filters if they wrote nothing."""
    drinks = ", ".join(f.drink_types) or "any drink"
    about = f.about.strip() or "I want a beautiful, well-made glass."
    return f"Looking for a glass for {drinks}. {about}"


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of an LLM reply (tolerates code fences)."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("No JSON object in LLM reply")
    return json.loads(match.group(0))


def candidate_card(g: Glass) -> dict:
    """Compact view of a glass for the LLM prompt."""
    return {
        "key": g.key,
        "name": g.name,
        "shape": g.glass_shape,
        "oz": g.capacity_oz,
        "good_for": g.drink_types,
        "collection": g.collection,
        "price_per_glass_from": g.min_price_per_piece,
        "pack_sizes": sorted({o.pack_size for o in g.options}),
        "made": " / ".join(x for x in (g.made_in, g.decoration) if x),
        "description": g.description[:600],
    }


def diverse_top(ranked: list[tuple[Glass, float]], n: int) -> list[tuple[Glass, float]]:
    """Fallback ranking that avoids repeating a collection when possible."""
    picked: list[tuple[Glass, float]] = []
    seen: set[str] = set()
    for g, s in ranked:
        coll = (g.collection or [g.name])[0]
        if coll not in seen:
            picked.append((g, s))
            seen.add(coll)
        if len(picked) == n:
            return picked
    for g, s in ranked:  # top up if there weren't enough distinct collections
        if (g, s) not in picked and len(picked) < n:
            picked.append((g, s))
    return picked


class Recommender:
    """Holds the catalog and its vector index in memory."""

    def __init__(
        self, glasses: list[Glass], cache_path: Path = DATA_DIR / "embeddings.npz"
    ):
        """Build (or load from cache) embeddings for every glass."""
        self.glasses = glasses
        self.by_key = {g.key: g for g in glasses}
        self.vectors = self._load_or_build_index(cache_path)

    def _load_or_build_index(self, cache_path: Path) -> np.ndarray:
        """Embed every glass once; reuse the cache when the catalog text hasn't changed."""
        fingerprint = hashlib.sha256(
            (
                "\n\0".join(g.search_text for g in self.glasses) + llm.EMBED_MODEL
            ).encode()
        ).hexdigest()
        if cache_path.exists():
            cached = np.load(cache_path, allow_pickle=False)
            if str(cached["fingerprint"]) == fingerprint:
                log.info("Loaded %d cached embeddings", len(cached["vectors"]))
                return cached["vectors"]
        log.info("Embedding %d glasses with %s ...", len(self.glasses), llm.EMBED_MODEL)
        vectors = llm.embed([g.search_text for g in self.glasses])
        np.savez(cache_path, vectors=vectors, fingerprint=np.array(fingerprint))
        return vectors

    def search(self, query: str, pool: list[Glass]) -> list[tuple[Glass, float]]:
        """Rank ``pool`` by cosine similarity to ``query`` (vectors are pre-normalized)."""
        q = llm.embed([query])[0]
        idx = {g.key: i for i, g in enumerate(self.glasses)}
        scores = self.vectors[[idx[g.key] for g in pool]] @ q
        order = np.argsort(-scores)
        return [(pool[i], float(scores[i])) for i in order]

    def recommend(self, f: Filters) -> RecommendResponse:
        """Run the full filter -> search -> LLM flow."""
        pool = apply_filters(self.glasses, f)
        if not pool:
            return RecommendResponse(
                intro="No glasses match those filters. Try raising the budget or "
                "picking another drink or size.",
                top_pick=None,
                runners_up=[],
                candidates_considered=0,
                used_llm=False,
            )

        ranked = self.search(build_query(f), pool)
        shortlist = ranked[:CANDIDATES_FOR_LLM]
        scores = {g.key: s for g, s in ranked}

        try:
            return self._llm_pick(f, shortlist, scores, len(pool))
        except Exception:
            log.exception("LLM pick failed; falling back to similarity ranking")
            top = diverse_top(shortlist, NUM_RUNNERS_UP + 1)
            recs = [
                Recommendation(glass=g, why=g.description.split("\n")[0], match_score=s)
                for g, s in top
            ]
            return RecommendResponse(
                intro="Here are the closest matches to what you described.",
                top_pick=recs[0],
                runners_up=recs[1:],
                candidates_considered=len(pool),
                used_llm=False,
            )

    def _llm_pick(
        self,
        f: Filters,
        shortlist: list[tuple[Glass, float]],
        scores: dict[str, float],
        pool_size: int,
    ) -> RecommendResponse:
        """Ask Claude to choose and justify from the shortlist."""
        user_msg = json.dumps(
            {
                "person_wrote": f.about.strip() or "(nothing, just use the filters)",
                "filters": f.model_dump(exclude={"about"}),
                "shortlist": [candidate_card(g) for g, _ in shortlist],
                "num_runners_up": min(NUM_RUNNERS_UP, len(shortlist) - 1),
            },
            ensure_ascii=False,
        )
        data = extract_json(llm.chat_json(SYSTEM_PROMPT, user_msg))

        def to_rec(item: dict, with_headline: bool = False) -> Recommendation | None:
            g = self.by_key.get(item.get("key", ""))
            if g is None or g.key not in scores:
                return None  # hallucinated or filtered-out key
            return Recommendation(
                glass=g,
                why=item.get("why", ""),
                headline=item.get("headline") if with_headline else None,
                match_score=scores[g.key],
            )

        top = to_rec(data.get("top_pick", {}), with_headline=True)
        if top is None:
            raise ValueError("LLM top pick was not in the shortlist")
        runners: list[Recommendation] = []
        for item in data.get("runners_up", []):
            rec = to_rec(item)
            if (
                rec
                and rec.glass.key != top.glass.key
                and rec.glass.key not in {r.glass.key for r in runners}
            ):
                runners.append(rec)
        return RecommendResponse(
            intro=data.get("intro", ""),
            top_pick=top,
            runners_up=runners[:NUM_RUNNERS_UP],
            candidates_considered=pool_size,
            used_llm=True,
        )


def default_recommender() -> Recommender:
    """Build a recommender from ``data/products.json``."""
    return Recommender(load_glasses())
