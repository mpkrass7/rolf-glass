-- Bronze: the untouched Shopify /products.json payload, kept for full fidelity
-- (HTML body, every image, variant details) in case we want to re-parse later.
CREATE OR REFRESH STREAMING TABLE bronze_shopify_raw
COMMENT "Untouched Shopify product payloads from each rolfglass.com scrape."
AS SELECT
  *,
  _metadata.file_path AS source_file,
  current_timestamp() AS ingested_at
FROM STREAM read_files(
  '${source_volume}/shopify_raw/',
  format => 'json',
  schemaHints => 'id BIGINT, scraped_at TIMESTAMP'
);
