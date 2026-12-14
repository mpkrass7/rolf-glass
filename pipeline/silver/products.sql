-- Silver: the current Rolf Glass catalog (latest scrape only), ready for the recommender.
-- Products that disappear from the site drop out on the next refresh.
CREATE OR REFRESH MATERIALIZED VIEW products (
  CONSTRAINT has_title EXPECT (title IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT positive_price EXPECT (price > 0),
  CONSTRAINT has_description EXPECT (length(description) > 0),
  CONSTRAINT has_shape EXPECT (glass_shape IS NOT NULL)
)
COMMENT "Current Rolf Glass product catalog with parsed specs, drink types, and a search_text column for embeddings."
AS
WITH latest AS (
  SELECT * FROM bronze_products
  WHERE scraped_at = (SELECT max(scraped_at) FROM bronze_products)
)
SELECT
  id,
  handle,
  title,
  url,
  price,
  compare_at_price,
  on_sale,
  pack_size,
  price_per_piece,
  channel,
  channel != 'retail' AS wholesale_available,
  available,
  sku,
  glass_shape,
  shape_source,
  drink_types,
  capacity_bucket,
  capacity_oz,
  height_in,
  diameter_in,
  collection,
  dishwasher_safe,
  hand_wash_recommended,
  made_in,
  decoration,
  description,
  feature_bullets,
  tags,
  image_url,
  image_urls,
  -- One blob of text per product, handy for vector search / LLM context later.
  concat_ws(
    '\n',
    title,
    concat('Shape: ', coalesce(glass_shape, 'unknown')),
    concat('Good for: ', array_join(drink_types, ', ')),
    concat('Collection: ', array_join(collection, ', ')),
    concat('Tags: ', array_join(tags, ', ')),
    description,
    array_join(feature_bullets, '; ')
  ) AS search_text,
  scraped_at
FROM latest
QUALIFY row_number() OVER (PARTITION BY id ORDER BY ingested_at DESC) = 1;
