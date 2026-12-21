-- ============================================================
-- Boston Airbnb & Property Explorer - business questions (DuckDB SQL)
--
-- These run live on the app's "SQL Explorer" page against the tables
-- built in app_views.sql:
--   listings_v          one row per Airbnb listing
--   homes_v             one row per home x neighborhood (weighted)
--   property_summary    home values by neighborhood x type x bedrooms
--   neighborhood_stats  one row per neighborhood
--
-- Rule used throughout: aggregate each dataset to the neighborhood in
-- its own CTE, then join. Neighborhoods with fewer than 30 listings are
-- kept in the tables but left out of correlations.
-- ============================================================


-- name: q1
-- title: How do property values in Boston neighborhoods influence Airbnb prices?
-- Ranks neighborhoods by median home value and by median nightly price.
-- rank_gap > 0 means a neighborhood's Airbnb prices rank higher than its
-- home values do, so guests pay more there than home prices would suggest.
WITH airbnb_stats AS (
    SELECT neighborhood,
           COUNT(*)              AS total_listings,
           MEDIAN(price)         AS median_price,
           ROUND(AVG(price), 2)  AS average_price
    FROM listings_v
    GROUP BY neighborhood
),
property_stats AS (
    SELECT neighborhood,
           n_homes,
           median_value          AS median_home_value,
           median_value_per_sqft
    FROM property_summary
    WHERE home_type = 'All homes'
),
ranked AS (
    SELECT a.neighborhood, a.total_listings, p.median_home_value,
           p.median_value_per_sqft, a.median_price, a.average_price,
           RANK() OVER (ORDER BY p.median_home_value DESC) AS home_value_rank,
           RANK() OVER (ORDER BY a.median_price DESC)      AS airbnb_price_rank
    FROM airbnb_stats a
    JOIN property_stats p USING (neighborhood)
)
SELECT *,
       home_value_rank - airbnb_price_rank AS rank_gap
FROM ranked
ORDER BY home_value_rank;


-- name: q2
-- title: Is there a correlation between property characteristics and Airbnb prices?
-- Neighborhood level: does home value, or value per square foot, track
-- nightly price? Listing level: do bigger listings cost more?
-- r = Pearson correlation, r_squared = share of variation explained.
WITH nbhd AS (
    SELECT * FROM neighborhood_stats WHERE n_listings >= 30
)
SELECT 'Home value vs nightly price'       AS relationship, 'neighborhood' AS level,
       COUNT(*) AS n,
       ROUND(CORR(median_home_value, median_price), 3)        AS r,
       ROUND(REGR_R2(median_price, median_home_value), 3)     AS r_squared
FROM nbhd
UNION ALL
SELECT 'Value per sq ft vs nightly price', 'neighborhood', COUNT(*),
       ROUND(CORR(median_value_per_sqft, median_price), 3),
       ROUND(REGR_R2(median_price, median_value_per_sqft), 3)
FROM nbhd
UNION ALL
SELECT 'Bedrooms vs nightly price (' || room_type || ')', 'listing', COUNT(*),
       ROUND(CORR(bedrooms, price), 3),
       ROUND(REGR_R2(price, bedrooms), 3)
FROM listings_v
WHERE room_type IN ('Entire home/apt', 'Private room')
GROUP BY room_type
UNION ALL
SELECT 'Guests accommodated vs nightly price (Entire home/apt)', 'listing', COUNT(*),
       ROUND(CORR(accommodates, price), 3),
       ROUND(REGR_R2(price, accommodates), 3)
FROM listings_v
WHERE room_type = 'Entire home/apt'
ORDER BY level DESC, r DESC;


-- name: q3
-- title: Which neighborhoods have the highest home values and Airbnb prices, and do recent remodels matter?
-- A home counts as remodeled only if its recorded remodel year is 2010 or
-- later AND later than the year it was built, so new construction isn't
-- counted as a remodel. Percentages are weighted (see homes_v).
WITH remodels AS (
    SELECT neighborhood,
           ROUND(100 * SUM(weight * CASE WHEN year_remodel >= 2010
                                          AND year_remodel > COALESCE(year_built, 0)
                                         THEN 1 ELSE 0 END)
                     / SUM(weight), 1)                                  AS pct_remodeled_since_2010,
           ROUND(SUM(weight * year_built) FILTER (WHERE year_built > 1700)
               / SUM(weight)              FILTER (WHERE year_built > 1700)) AS avg_year_built
    FROM homes_v
    GROUP BY neighborhood
),
combined AS (
    SELECT n.neighborhood, n.n_listings, n.median_home_value, n.median_price,
           r.pct_remodeled_since_2010, r.avg_year_built
    FROM neighborhood_stats n
    JOIN remodels r USING (neighborhood)
)
SELECT *,
       RANK() OVER (ORDER BY median_home_value DESC)        AS home_value_rank,
       RANK() OVER (ORDER BY median_price DESC)             AS airbnb_price_rank,
       RANK() OVER (ORDER BY pct_remodeled_since_2010 DESC) AS remodel_rank,
       ROUND(CORR(pct_remodeled_since_2010, median_home_value)
             FILTER (WHERE n_listings >= 30) OVER (), 3)    AS corr_remodel_vs_home_value,
       ROUND(CORR(pct_remodeled_since_2010, median_price)
             FILTER (WHERE n_listings >= 30) OVER (), 3)    AS corr_remodel_vs_price
FROM combined
ORDER BY home_value_rank;


-- name: q4
-- title: Do higher property values in a neighborhood correlate with better-reviewed listings?
-- AVG() skips listings with no reviews, so rated_listings shows how many
-- listings each average rests on. The two correlations compare home value
-- with the overall rating and with the "value for money" score.
WITH reviews AS (
    SELECT neighborhood,
           COUNT(review_scores_rating)                     AS rated_listings,
           ROUND(AVG(review_scores_rating), 2)             AS avg_rating,
           ROUND(AVG(review_scores_location), 2)           AS avg_location,
           ROUND(AVG(review_scores_value), 2)              AS avg_value_score,
           ROUND(AVG(review_scores_cleanliness), 2)        AS avg_cleanliness,
           ROUND(AVG(review_scores_checkin), 2)            AS avg_checkin,
           ROUND(AVG(review_scores_communication), 2)      AS avg_communication
    FROM listings_v
    GROUP BY neighborhood
),
combined AS (
    SELECT r.*, n.median_home_value
    FROM reviews r
    JOIN neighborhood_stats n USING (neighborhood)
)
SELECT neighborhood, rated_listings, median_home_value, avg_rating, avg_location,
       avg_value_score, avg_cleanliness, avg_checkin, avg_communication,
       RANK() OVER (ORDER BY median_home_value DESC) AS home_value_rank,
       RANK() OVER (ORDER BY avg_rating DESC)        AS rating_rank,
       ROUND(CORR(median_home_value, avg_rating)
             FILTER (WHERE rated_listings >= 30) OVER (), 3)      AS corr_home_value_vs_rating,
       ROUND(CORR(median_home_value, avg_value_score)
             FILTER (WHERE rated_listings >= 30) OVER (), 3)      AS corr_home_value_vs_value_score
FROM combined
ORDER BY home_value_rank;


-- name: q5
-- title: Which property types generate the highest Airbnb prices and cleaning fees?
-- Ranked by median price because a few listings at $10,000/night distort
-- averages. Types with fewer than 10 listings are ranked separately.
WITH type_stats AS (
    SELECT property_type,
           COUNT(*)                                              AS total_listings,
           MEDIAN(price)                                         AS median_price,
           ROUND(AVG(price), 2)                                  AS average_price,
           QUANTILE_CONT(price, 0.9)                             AS p90_price,
           MEDIAN(cleaning_fee)                                  AS median_cleaning_fee,
           ROUND(100 * MEDIAN(cleaning_fee / NULLIF(price, 0)), 1) AS cleaning_fee_pct_of_price
    FROM listings_v
    GROUP BY property_type
)
SELECT *,
       total_listings < 10 AS small_sample,
       RANK() OVER (PARTITION BY total_listings < 10
                    ORDER BY median_price DESC)                  AS median_price_rank
FROM type_stats
ORDER BY small_sample, median_price_rank;


-- name: q6
-- title: Where does Airbnb revenue cover the most of a condo's value?
-- Gross yield = a year of revenue for a typical active entire-home listing
-- (median price x 365 x median estimated occupancy) / median condo value.
-- Before any costs, so it's an upper bound on the return. "Active" means
-- at least one review a month.
WITH active AS (
    SELECT neighborhood,
           COUNT(*)              AS active_listings,
           MEDIAN(price)         AS median_price,
           MEDIAN(est_occupancy) AS median_occupancy
    FROM listings_v
    WHERE room_type = 'Entire home/apt'
      AND reviews_per_month >= 1
    GROUP BY neighborhood
)
SELECT a.neighborhood, a.active_listings, a.median_price,
       ROUND(100 * a.median_occupancy, 1)                         AS occupancy_pct,
       ROUND(a.median_price * 365 * a.median_occupancy)           AS est_annual_revenue,
       n.median_condo_value,
       ROUND(100 * a.median_price * 365 * a.median_occupancy
                 / n.median_condo_value, 2)                       AS gross_yield_pct,
       RANK() OVER (ORDER BY a.median_price * a.median_occupancy
                             / n.median_condo_value DESC)         AS yield_rank
FROM active a
JOIN neighborhood_stats n USING (neighborhood)
WHERE a.active_listings >= 10
ORDER BY yield_rank;
