-- Gold: how the catalog breaks down by drink type and glass shape.
-- A product can serve several drinks (e.g. a rocks glass is whiskey AND cocktail), so we explode.
CREATE OR REFRESH MATERIALIZED VIEW drink_shape_summary
COMMENT "Product counts and per-glass price ranges by drink type, glass shape, and sales channel."
AS SELECT
  drink_type,
  glass_shape,
  channel,
  count(*) AS product_count,
  count(DISTINCT collection_name) AS collection_count,
  round(min(price_per_piece), 2) AS min_price_per_glass,
  round(avg(price_per_piece), 2) AS avg_price_per_glass,
  round(max(price_per_piece), 2) AS max_price_per_glass,
  round(avg(capacity_oz), 1) AS avg_capacity_oz
FROM (
  SELECT
    p.*,
    explode(p.drink_types) AS drink_type,
    element_at(p.collection, 1) AS collection_name
  FROM products p
)
GROUP BY drink_type, glass_shape, channel;
