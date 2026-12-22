-- ============================================================
-- Boston Airbnb & Property Explorer - analytics layer (DuckDB SQL)
--
-- The app runs this file once at startup. Every number the app
-- shows comes from the tables built here.
--
-- Inputs (loaded by common.py before this file runs):
--   listings  one row per Airbnb listing          (data/listings.csv)
--   homes     one row per home x neighborhood     (data/homes.parquet)
--             Central Boston homes appear once per neighborhood whose
--             listings share their zipcode, with a weight so each
--             neighborhood's homes add up to its listing mix.
-- Outputs:
--   listings_v, homes_v, property_summary, neighborhood_stats
-- ============================================================


-- name: listings_v
-- Listing rows plus a bedroom bucket (Studio, 1, 2, 3, 4+).
-- Listings without a price stay in (they count as listings); MEDIAN/AVG skip them.
CREATE VIEW listings_v AS
SELECT *,
       CASE WHEN bedrooms IS NULL THEN 'unknown'
            WHEN bedrooms >= 4    THEN '4+'
            ELSE CAST(CAST(bedrooms AS INTEGER) AS VARCHAR)
       END AS bed_bucket
FROM listings;


-- name: homes_v
-- Home rows plus a bedroom bucket and value per square foot
CREATE VIEW homes_v AS
SELECT *,
       CASE WHEN bedrooms IS NULL THEN 'unknown'
            WHEN bedrooms >= 4    THEN '4+'
            ELSE CAST(CAST(bedrooms AS INTEGER) AS VARCHAR)
       END AS bed_bucket,
       value / NULLIF(living_area, 0) AS value_per_sqft
FROM homes;


-- name: property_summary
-- Home values by neighborhood x home type x bedrooms, plus roll-ups.
-- Averages and medians are both WEIGHTED, because a central-Boston home can count toward
-- more than one neighborhood. SQL has no built-in weighted median, so:
--   1. UNPIVOT the measures into one (measure, val) column pair
--   2. running share of weight per group, ordered by val (window)
--   3. the median is the first val where the running share >= 50%
--   4. PIVOT back to one column per measure
CREATE TABLE property_summary AS
WITH grouped AS (            -- three levels of detail in one set of rows
    SELECT neighborhood, home_type, bed_bucket, method, weight,
           CAST(value AS DOUBLE) AS value, living_area, value_per_sqft,
           COALESCE(tax, 0) AS tax
    FROM homes_v
    WHERE bed_bucket <> 'unknown'
    UNION ALL
    SELECT neighborhood, home_type, 'all', method, weight,
           CAST(value AS DOUBLE), living_area, value_per_sqft, COALESCE(tax, 0)
    FROM homes_v
    UNION ALL
    SELECT neighborhood, 'All homes', 'all', method, weight,
           CAST(value AS DOUBLE), living_area, value_per_sqft, COALESCE(tax, 0)
    FROM homes_v
),
counts AS (                -- counts and weighted averages per group
    SELECT neighborhood, home_type, bed_bucket,
           COUNT(*)          AS n_homes,
           ANY_VALUE(method) AS method,
           ROUND(SUM(weight * value) / SUM(weight))                       AS avg_value,
           ROUND(SUM(weight * value_per_sqft) FILTER (WHERE value_per_sqft IS NOT NULL)
               / SUM(weight)                  FILTER (WHERE value_per_sqft IS NOT NULL)) AS avg_value_per_sqft
    FROM grouped
    GROUP BY ALL
),
long AS (
    UNPIVOT grouped
    ON value, living_area, value_per_sqft, tax
    INTO NAME measure VALUE val
),
running AS (
    SELECT neighborhood, home_type, bed_bucket, measure, val,
           SUM(weight) OVER (PARTITION BY neighborhood, home_type, bed_bucket, measure
                             ORDER BY val ROWS UNBOUNDED PRECEDING)
         / SUM(weight) OVER (PARTITION BY neighborhood, home_type, bed_bucket, measure)
             AS cum_share
    FROM long
),
quantiles AS (
    SELECT neighborhood, home_type, bed_bucket, measure,
           MIN(val) FILTER (WHERE cum_share >= 0.25) AS p25,
           MIN(val) FILTER (WHERE cum_share >= 0.50) AS p50,
           MIN(val) FILTER (WHERE cum_share >= 0.75) AS p75
    FROM running
    GROUP BY ALL
)
SELECT c.neighborhood, c.home_type, c.bed_bucket, c.n_homes, c.method,
       c.avg_value, c.avg_value_per_sqft,
       ROUND(MAX(q.p50) FILTER (WHERE q.measure = 'value'))          AS median_value,
       ROUND(MAX(q.p25) FILTER (WHERE q.measure = 'value'))          AS p25_value,
       ROUND(MAX(q.p75) FILTER (WHERE q.measure = 'value'))          AS p75_value,
       ROUND(MAX(q.p50) FILTER (WHERE q.measure = 'living_area'))    AS median_sqft,
       ROUND(MAX(q.p50) FILTER (WHERE q.measure = 'value_per_sqft')) AS median_value_per_sqft,
       ROUND(MAX(q.p50) FILTER (WHERE q.measure = 'tax'))            AS median_annual_tax
FROM counts c
JOIN quantiles q
  ON  q.neighborhood = c.neighborhood
  AND q.home_type    = c.home_type
  AND q.bed_bucket   = c.bed_bucket
GROUP BY c.neighborhood, c.home_type, c.bed_bucket, c.n_homes, c.method,
         c.avg_value, c.avg_value_per_sqft;


-- name: neighborhood_stats
-- One row per neighborhood: listing stats joined to home values.
-- Each side is aggregated on its own first, then joined, so the two
-- fact sets never multiply each other (no cartesian product).
-- Review scores are on Airbnb's 0-5 scale. pct_monthly_stays = listings
-- requiring 28+ nights; pct_registered = listings showing a city STR number.
CREATE TABLE neighborhood_stats AS
WITH listing_stats AS (
    SELECT neighborhood,
           COUNT(*)                                                     AS n_listings,
           MEDIAN(lat)                                                  AS lat,
           MEDIAN(lon)                                                  AS lon,
           MEDIAN(price)                                                AS median_price,
           ROUND(AVG(price), 2)                                         AS avg_price,
           MEDIAN(price) FILTER (WHERE room_type = 'Entire home/apt')   AS median_price_entire_home,
           ROUND(AVG(price) FILTER (WHERE room_type = 'Entire home/apt'), 2) AS avg_price_entire_home,
           ROUND(AVG(review_scores_rating), 2)                          AS avg_rating,
           ROUND(100 * AVG(CASE WHEN room_type = 'Entire home/apt'
                                THEN 1 ELSE 0 END))                     AS pct_entire_home,
           ROUND(100 * AVG(CASE WHEN is_short_term THEN 0
                                WHEN NOT is_short_term THEN 1 END))  AS pct_monthly_stays,
           ROUND(100 * AVG(CASE WHEN license_status = 'Registered'
                                THEN 1 ELSE 0 END))                     AS pct_registered,
           ROUND(MEDIAN(est_occupancy), 3)                              AS median_est_occupancy,
           MEDIAN(est_revenue_l365d) FILTER (WHERE est_revenue_l365d > 0) AS median_est_revenue
    FROM listings_v
    GROUP BY neighborhood
)
SELECT l.*,
       a.median_value                                AS median_home_value,
       a.avg_value                                   AS avg_home_value,
       a.median_value_per_sqft,
       a.avg_value_per_sqft,
       c.median_value                                AS median_condo_value,
       c.avg_value                                   AS avg_condo_value,
       a.n_homes,
       a.method                                      AS property_match,
       ROUND(c.median_value / l.median_price_entire_home) AS break_even_nights
FROM listing_stats l
LEFT JOIN property_summary a
       ON a.neighborhood = l.neighborhood AND a.home_type = 'All homes'
LEFT JOIN property_summary c
       ON c.neighborhood = l.neighborhood AND c.home_type = 'Condo' AND c.bed_bucket = 'all';
