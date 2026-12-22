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
-- title: Which property types generate the highest Airbnb prices?
-- Ranked by median price because a few very expensive listings distort
-- averages. Types with fewer than 10 priced listings are ranked separately.
-- (The original project also compared cleaning fees; Inside Airbnb stopped
-- publishing them, so typical minimum stay is shown instead.)
WITH type_stats AS (
    SELECT property_type,
           COUNT(*)                                              AS total_listings,
           COUNT(price)                                          AS priced_listings,
           MEDIAN(price)                                         AS median_price,
           ROUND(AVG(price), 2)                                  AS average_price,
           QUANTILE_CONT(price, 0.9)                             AS p90_price,
           MEDIAN(minimum_nights)                                AS median_min_nights,
           ROUND(100 * AVG(CASE WHEN is_short_term THEN 1
                                WHEN NOT is_short_term THEN 0 END), 1) AS pct_short_term
    FROM listings_v
    GROUP BY property_type
)
SELECT *,
       priced_listings < 10 AS small_sample,
       RANK() OVER (PARTITION BY priced_listings < 10
                    ORDER BY median_price DESC NULLS LAST)       AS median_price_rank
FROM type_stats
ORDER BY small_sample, median_price_rank;


-- name: q6
-- title: Where does Airbnb revenue cover the most of a condo's value?
-- Gross yield = a year of revenue for a typical active short-term entire-home
-- listing (median price x median nights booked) / median condo value.
-- Before any costs, so it's an upper bound on the return. "Active" = at
-- least 12 reviews in the past year; "short-term" = minimum stay under 28
-- nights. Nights booked is Inside Airbnb's estimate for the past 365 days.
WITH active AS (
    SELECT neighborhood,
           COUNT(*)                         AS active_listings,
           MEDIAN(price)                    AS median_price,
           MEDIAN(est_nights_booked_l365d)  AS median_nights_booked
    FROM listings_v
    WHERE room_type = 'Entire home/apt'
      AND is_short_term
      AND number_of_reviews_ltm >= 12
      AND price IS NOT NULL
    GROUP BY neighborhood
)
SELECT a.neighborhood, a.active_listings, a.median_price,
       a.median_nights_booked,
       ROUND(100 * a.median_nights_booked / 365, 1)              AS occupancy_pct,
       ROUND(a.median_price * a.median_nights_booked)            AS est_annual_revenue,
       n.median_condo_value,
       ROUND(100 * a.median_price * a.median_nights_booked
                 / n.median_condo_value, 2)                      AS gross_yield_pct,
       RANK() OVER (ORDER BY a.median_price * a.median_nights_booked
                             / n.median_condo_value DESC)        AS yield_rank
FROM active a
JOIN neighborhood_stats n USING (neighborhood)
WHERE a.active_listings >= 10
ORDER BY yield_rank;


-- name: q7
-- title: How much of each neighborhood's Airbnb supply is really short-term, and registered?
-- Monthly = minimum stay of 28+ nights (a monthly rental, not a nightly
-- Airbnb). Registered = shows a City of Boston short-term rental number.
-- unregistered_short_term counts short-term listings with no registration
-- or exemption shown.
SELECT neighborhood,
       COUNT(*)                                                         AS total_listings,
       COUNT(*) FILTER (WHERE is_short_term)                            AS short_term,
       COUNT(*) FILTER (WHERE NOT is_short_term)                        AS monthly,
       ROUND(100.0 * COUNT(*) FILTER (WHERE NOT is_short_term)
                   / COUNT(is_short_term), 1)                           AS pct_monthly,
       ROUND(100.0 * COUNT(*) FILTER (WHERE license_status = 'Registered')
                   / COUNT(*), 1)                                       AS pct_registered,
       ROUND(100.0 * COUNT(*) FILTER (WHERE license_status = 'Exempt')
                   / COUNT(*), 1)                                       AS pct_exempt,
       COUNT(*) FILTER (WHERE is_short_term
                          AND license_status = 'None listed')           AS unregistered_short_term,
       RANK() OVER (ORDER BY COUNT(*) FILTER (WHERE NOT is_short_term) * 1.0
                             / COUNT(is_short_term) DESC)               AS monthly_share_rank
FROM listings_v
GROUP BY neighborhood
ORDER BY total_listings DESC;

