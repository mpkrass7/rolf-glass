# Rolf Glass Recommender

A glassware recommender for [Rolf Glass](https://rolfglass.com). You pick a few filters (drink type, budget, size) and describe yourself, and it suggests a glass plus a few runner-ups, explaining why each one fits you.

**Try it:** https://mpkrass7.github.io/rolf-glass/

## How it works

1. **Scrape** every product from the site's public Shopify feed and collapse duplicate listings (set of 2, set of 4, 12-pack) into about 300 unique glasses.
2. **Filter** with plain code, so the rules are guaranteed. A $40 glass never sneaks past a $20 budget.
3. **Vector search** ranks the remaining glasses by how close their description is to what you wrote.
4. **Claude** reads the top 15 and picks a favorite plus 3 runner-ups, with a reason for each.

There are two backends with the same API, so the React app works with either:

| | Public site | Local dev |
|---|---|---|
| Frontend | GitHub Pages | FastAPI serves `web/dist` |
| Backend | Cloudflare Worker (`worker/`) | FastAPI (`src/rolf_glass/api.py`) |
| Embeddings | Workers AI `bge-base-en-v1.5` | Databricks `system.ai.gte-large-en` |
| LLM | Claude API (`claude-opus-5-5`) | Databricks `system.ai.claude-sonnet-5-5` |
| Catalog | Retail sets only | Retail and wholesale |

## Run it locally

```bash
uv sync && (cd web && npm install && npm run build)
uv run uvicorn rolf_glass.api:app --port 8000     # open http://localhost:8000
```

For frontend work, run `npm run dev` in `web/` too. It proxies `/api` to port 8000. Local dev needs a Databricks CLI profile (`DATABRICKS_CONFIG_PROFILE`, default `stablebox`).

Other handy commands:

```bash
uv run python -m rolf_glass.scrape          # refresh data/ from the site
uv run python scripts/try_personas.py       # vibe check the picks on test personas
uv run pytest                               # tests
scripts/publish_to_databricks.sh --scrape   # push the catalog to Databricks tables
```

## Update the public site

```bash
uv run python -m rolf_glass.scrape                             # 1. fresh catalog
uv run --group export python scripts/export_worker_data.py     # 2. embed it for the Worker
(cd worker && npx wrangler deploy)                             # 3. ship the Worker
git push                                                       # 4. Pages rebuilds on web/ changes
```

One-time Worker setup: `npx wrangler login`, then set the Claude key with `npx wrangler secret put ANTHROPIC_API_KEY` from a real terminal (it prompts for the value). The repo variable `WORKER_URL` tells the Pages build where the Worker lives. The Worker allows 6 recommendations per minute per visitor.

## What's here

| Path | What it does |
|---|---|
| `src/rolf_glass/scrape.py` | Scrapes and parses the catalog into `data/` |
| `src/rolf_glass/catalog.py` | Collapses duplicate listings into unique glasses |
| `src/rolf_glass/recommender.py` | Filters, vector search, and the Claude pick (local) |
| `src/rolf_glass/api.py` | FastAPI backend, also serves the built UI |
| `worker/` | Cloudflare Worker backend for the public site |
| `scripts/export_worker_data.py` | Builds the Worker's catalog, embeddings, and prompt |
| `web/` | React frontend |
| `pipeline/` | Lakeflow SQL pipeline that turns scrapes into Databricks tables (demo content) |

## Config (local backend)

| Env var | Default |
|---|---|
| `DATABRICKS_CONFIG_PROFILE` | `stablebox` |
| `ROLF_CHAT_MODEL` | `system.ai.claude-sonnet-5-5` |
| `ROLF_EMBED_MODEL` | `system.ai.gte-large-en` |
