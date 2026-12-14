-- Bronze: cleaned product snapshots scraped from rolfglass.com.
-- Each scrape uploads a new JSONL file to the volume; Auto Loader picks up only new files.
CREATE OR REFRESH STREAMING TABLE bronze_products
COMMENT "Raw-ish cleaned product records from each rolfglass.com scrape (one row per product per snapshot)."
AS SELECT
  *,
  _metadata.file_path AS source_file,
  current_timestamp() AS ingested_at
FROM STREAM read_files(
  '${source_volume}/products/',
  format => 'json',
  schemaHints => 'id BIGINT, price DOUBLE, compare_at_price DOUBLE, price_per_piece DOUBLE, pack_size INT, capacity_oz DOUBLE, height_in DOUBLE, diameter_in DOUBLE, scraped_at TIMESTAMP'
);
