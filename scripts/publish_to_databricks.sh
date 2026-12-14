#!/usr/bin/env bash
# Push the latest Rolf Glass scrape to Databricks and refresh the pipeline.
# Rebuilds everything from scratch if the workspace got cleaned up.
#
# Usage:
#   scripts/publish_to_databricks.sh [--scrape] [--profile stablebox]
#
#   --scrape    re-scrape rolfglass.com first (otherwise uses newest local snapshot)
set -euo pipefail

PROFILE="stablebox"
CATALOG="stablebox_catalog"
SCHEMA="rolf_glass"
VOLUME="raw"
PIPELINE_NAME="rolf_glass_catalog"
DO_SCRAPE=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --scrape) DO_SCRAPE=true; shift ;;
    --profile) PROFILE="$2"; shift 2 ;;
    *) echo "Unknown arg: $1"; exit 1 ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DB=(databricks --profile "$PROFILE")
VOLUME_PATH="/Volumes/$CATALOG/$SCHEMA/$VOLUME"

if $DO_SCRAPE; then
  echo "==> Scraping rolfglass.com"
  (cd "$ROOT" && uv run python -m rolf_glass.scrape)
fi

SNAP_DIR="$(ls -d "$ROOT"/data/snapshots/*/ 2>/dev/null | sort | tail -1)"
[[ -n "$SNAP_DIR" ]] || { echo "No snapshots found. Run with --scrape."; exit 1; }
SNAP_ID="$(basename "$SNAP_DIR")"
echo "==> Using snapshot $SNAP_ID"

echo "==> Ensuring schema + volume exist"
"${DB[@]}" schemas get "$CATALOG.$SCHEMA" >/dev/null 2>&1 \
  || "${DB[@]}" schemas create "$SCHEMA" "$CATALOG" \
       --comment "Rolf Glass product catalog scraped from rolfglass.com" >/dev/null
"${DB[@]}" volumes read "$CATALOG.$SCHEMA.$VOLUME" >/dev/null 2>&1 \
  || "${DB[@]}" volumes create "$CATALOG" "$SCHEMA" "$VOLUME" MANAGED \
       --comment "Raw JSONL snapshots from each scrape" >/dev/null

echo "==> Uploading snapshot to $VOLUME_PATH"
for kind in products shopify_raw; do
  "${DB[@]}" fs mkdir "dbfs:$VOLUME_PATH/$kind"
  "${DB[@]}" fs cp "$SNAP_DIR/$kind/$kind.jsonl" \
    "dbfs:$VOLUME_PATH/$kind/${kind}_${SNAP_ID}.jsonl" --overwrite
done

echo "==> Uploading pipeline source"
ME="$("${DB[@]}" current-user me -o json | jq -r .userName)"
WS_DIR="/Workspace/Users/$ME/rolf_glass/pipeline"
"${DB[@]}" workspace mkdirs "$WS_DIR"
"${DB[@]}" workspace import-dir "$ROOT/pipeline" "$WS_DIR" --overwrite >/dev/null

PIPELINE_SPEC=$(jq -n \
  --arg name "$PIPELINE_NAME" --arg catalog "$CATALOG" --arg schema "$SCHEMA" \
  --arg glob "$WS_DIR/**" --arg vol "$VOLUME_PATH" '{
    name: $name, catalog: $catalog, schema: $schema,
    serverless: true, continuous: false, development: true, channel: "PREVIEW",
    configuration: {
      source_volume: $vol,
      "pipelines.numUpdateRetryAttempts": "0",
      "pipelines.maxFlowRetryAttempts": "0"
    },
    libraries: [{glob: {include: $glob}}]
  }')

PIPELINE_ID="$("${DB[@]}" pipelines list-pipelines --filter "name LIKE '$PIPELINE_NAME'" -o json \
  | jq -r '.[0].pipeline_id // empty')"
if [[ -z "$PIPELINE_ID" ]]; then
  echo "==> Creating pipeline $PIPELINE_NAME"
  PIPELINE_ID="$("${DB[@]}" pipelines create --json "$PIPELINE_SPEC" | jq -r .pipeline_id)"
else
  echo "==> Updating pipeline $PIPELINE_NAME ($PIPELINE_ID)"
  "${DB[@]}" pipelines update "$PIPELINE_ID" \
    --json "$(jq --arg id "$PIPELINE_ID" '. + {id: $id}' <<<"$PIPELINE_SPEC")"
fi

echo "==> Starting update"
UPDATE_ID="$("${DB[@]}" pipelines start-update "$PIPELINE_ID" | jq -r .update_id)"
while :; do
  STATE="$("${DB[@]}" pipelines get-update "$PIPELINE_ID" "$UPDATE_ID" | jq -r .update.state)"
  echo "    $(date +%H:%M:%S) $STATE"
  case "$STATE" in COMPLETED|FAILED|CANCELED) break ;; esac
  sleep 20
done

if [[ "$STATE" != "COMPLETED" ]]; then
  echo "==> Update $STATE. Errors:"
  "${DB[@]}" pipelines list-pipeline-events "$PIPELINE_ID" -o json | jq '[.[] | select(.level=="ERROR") |
    {summary: (.message // "")[0:200], exception: ((.error.exceptions[0].message // "") | .[0:800])}] | .[0:5]'
  exit 1
fi
echo "==> Done! Tables live in $CATALOG.$SCHEMA (pipeline $PIPELINE_ID)"
