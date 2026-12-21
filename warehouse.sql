-- ============================================================
-- CS689 Term Project - Boston Airbnb + Property Assessment DW
-- Database: final_project1 (PostgreSQL)
-- Sections:
--   1. Data quality fix - room_type casing
--   2. SCD Type 2 delta load - listing_dim
--   3. SCD Type 2 delta load - review_dim
--   4. SCD Type 2 delta load - property_dim
--   5. SCD Type 3 delta load - property_condition_dim
--   6. Analytical queries - Questions 1 to 5
--
-- Revision notes
--   * Change detection uses IS DISTINCT FROM instead of IS DISTINCT FROM .
--     NULL IS DISTINCT FROM 2 evaluates to NULL (not TRUE), so a value going from
--     NULL to something was never detected as a change.
--   * Step 2 of each SCD2 load checks only "is there already a current
--     row?", which is NULL-safe and still makes re-runs harmless.
--   * Questions 1-4 aggregate each fact table straight to the
--     neighborhood. Averaging per-zipcode averages weighted a zipcode
--     with 300 homes the same as one with 9,000 (Back Bay was 47% high).
--   * Home values exclude condo parking spaces and land parcels.
--   * expiry_date is a TEXT column in this database (pandas created it
--     from an all-NULL column), hence CURRENT_DATE::text below.
-- ============================================================


-- ============================================================
-- 1. DATA QUALITY FIX - room_type casing
-- Runs first: if the delta loads compared 'Entire Home/Apt' with
-- 'Entire home/apt', the casing difference alone would create a
-- new SCD2 version.
-- 'Private room' and 'Private Room' both existed. The ETL's
-- .str.title() also produced 'Entire Home/Apt', 'Shared Room' and
-- 'Hotel Room', so all four are standardized to the source dataset's
-- spelling. IS DISTINCT FROM limits the update to rows that change.
-- ============================================================
UPDATE listing_dim
SET room_type = CASE LOWER(TRIM(listing_dim.room_type))
                    WHEN 'entire home/apt' THEN 'Entire home/apt'
                    WHEN 'private room'    THEN 'Private room'
                    WHEN 'shared room'     THEN 'Shared room'
                    WHEN 'hotel room'      THEN 'Hotel room'
                    ELSE listing_dim.room_type
                END
WHERE listing_dim.room_type IN ('Entire Home/Apt', 'Private Room', 'Shared Room', 'Hotel Room');

SELECT listing_dim.room_type, COUNT(*) AS total
FROM listing_dim
GROUP BY listing_dim.room_type
ORDER BY listing_dim.room_type;


-- ============================================================
-- 2. SCD TYPE 2 - listing_dim
-- Tracks changes to property_type, room_type, bedrooms, bathrooms
-- Includes listing 1077105, whose bedrooms go from NULL to 2 - the
-- original != comparison missed that change
-- Four steps: stage -> expire changed -> insert new current -> insert brand new
-- ============================================================
DROP TABLE IF EXISTS listing_dim_delta;
CREATE TABLE listing_dim_delta (
    listing_id    INTEGER,
    property_type VARCHAR(100),
    room_type     VARCHAR(100),
    bedrooms      INT,
    bathrooms     FLOAT
);

-- 3781 and 24240 are changed listings, 999999 is a brand new listing
INSERT INTO listing_dim_delta VALUES
    (3781,   'Condominium', 'Private room',    2, 1.0),
    (999999, 'Apartment',   'Entire home/apt', 1, 1.0),
    (24240,  'House',       'Private room',    1, 1.5),
    (1077105, 'Apartment',  'Entire home/apt', 2, 1.0);

SELECT * FROM listing_dim_delta;

-- Step 1: expire current rows where any tracked attribute changed
UPDATE listing_dim
SET expiry_date = CURRENT_DATE::text,
    is_current  = FALSE
WHERE listing_dim.is_current = TRUE
  AND listing_dim.expiry_date IS NULL
  AND listing_dim.listing_id IN (
      SELECT listing_dim_delta.listing_id
      FROM listing_dim_delta
      JOIN listing_dim
          ON listing_dim_delta.listing_id = listing_dim.listing_id
      WHERE listing_dim.is_current = TRUE
        AND (   listing_dim_delta.property_type IS DISTINCT FROM listing_dim.property_type
             OR listing_dim_delta.room_type IS DISTINCT FROM listing_dim.room_type
             OR listing_dim_delta.bedrooms IS DISTINCT FROM listing_dim.bedrooms
             OR listing_dim_delta.bathrooms IS DISTINCT FROM listing_dim.bathrooms)
  );

-- Step 2: insert new current rows for the changed listings
-- NOT EXISTS stops a duplicate current row if the load is re-run,
-- DISTINCT ON stops one if the listing already has an older expired row
INSERT INTO listing_dim
    (listing_id, property_type, room_type, bedrooms, bathrooms,
     effective_date, expiry_date, is_current)
SELECT DISTINCT ON (listing_dim_delta.listing_id)
       listing_dim_delta.listing_id, listing_dim_delta.property_type,
       listing_dim_delta.room_type, listing_dim_delta.bedrooms,
       listing_dim_delta.bathrooms, CURRENT_DATE, NULL, TRUE
FROM listing_dim_delta
JOIN listing_dim
    ON listing_dim_delta.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current  = FALSE
  AND listing_dim.expiry_date = CURRENT_DATE::text
  AND NOT EXISTS (
      SELECT 1 FROM listing_dim existing
      WHERE existing.listing_id = listing_dim_delta.listing_id
        AND existing.is_current = TRUE
  );

-- Step 3: insert brand new listings that do not exist in the dimension
INSERT INTO listing_dim
    (listing_id, property_type, room_type, bedrooms, bathrooms,
     effective_date, expiry_date, is_current)
SELECT listing_dim_delta.listing_id, listing_dim_delta.property_type,
       listing_dim_delta.room_type, listing_dim_delta.bedrooms,
       listing_dim_delta.bathrooms, CURRENT_DATE, NULL, TRUE
FROM listing_dim_delta
WHERE NOT EXISTS (
    SELECT 1 FROM listing_dim
    WHERE listing_dim.listing_id = listing_dim_delta.listing_id
);

-- Step 4: verify - changed listings show 2 rows, new listing shows 1 row
SELECT listing_dim.listing_id, listing_dim.property_type, listing_dim.room_type,
       listing_dim.effective_date, listing_dim.expiry_date, listing_dim.is_current
FROM listing_dim
WHERE listing_dim.listing_id IN (3781, 999999, 24240, 1077105)
ORDER BY listing_dim.listing_id, listing_dim.effective_date;


-- ============================================================
-- 3. SCD TYPE 2 - review_dim
-- Tracks changes to the six review score categories and reviews_per_month
-- ============================================================
DROP TABLE IF EXISTS review_dim_delta;
CREATE TABLE review_dim_delta (
    listing_id                  INTEGER,
    review_scores_rating        FLOAT,
    review_scores_location      FLOAT,
    review_scores_value         FLOAT,
    review_scores_cleanliness   FLOAT,
    review_scores_checkin       FLOAT,
    review_scores_communication FLOAT,
    reviews_per_month           FLOAT
);

INSERT INTO review_dim_delta VALUES
    (3781,   96.0, 9.8, 9.5, 9.7, 10.0, 10.0, 0.45),
    (5506,   92.0, 9.2, 9.1, 9.3,  9.5,  9.6, 0.90),
    (999999, 88.0, 9.0, 8.8, 9.1,  9.4,  9.3, 0.30);

-- Step 1: expire changed rows
UPDATE review_dim
SET expiry_date = CURRENT_DATE::text,
    is_current  = FALSE
WHERE review_dim.is_current = TRUE
  AND review_dim.expiry_date IS NULL
  AND review_dim.listing_id IN (
      SELECT review_dim_delta.listing_id
      FROM review_dim_delta
      JOIN review_dim
          ON review_dim_delta.listing_id = review_dim.listing_id
      WHERE review_dim.is_current = TRUE
        AND (   review_dim_delta.review_scores_rating IS DISTINCT FROM review_dim.review_scores_rating
             OR review_dim_delta.review_scores_location IS DISTINCT FROM review_dim.review_scores_location
             OR review_dim_delta.review_scores_value IS DISTINCT FROM review_dim.review_scores_value
             OR review_dim_delta.review_scores_cleanliness IS DISTINCT FROM review_dim.review_scores_cleanliness
             OR review_dim_delta.review_scores_checkin IS DISTINCT FROM review_dim.review_scores_checkin
             OR review_dim_delta.review_scores_communication IS DISTINCT FROM review_dim.review_scores_communication
             OR review_dim_delta.reviews_per_month IS DISTINCT FROM review_dim.reviews_per_month)
  );

-- Step 2: insert new current rows for changed records
INSERT INTO review_dim
    (listing_id, review_scores_rating, review_scores_location,
     review_scores_value, review_scores_cleanliness, review_scores_checkin,
     review_scores_communication, reviews_per_month,
     effective_date, expiry_date, is_current)
SELECT DISTINCT ON (review_dim_delta.listing_id)
       review_dim_delta.listing_id, review_dim_delta.review_scores_rating,
       review_dim_delta.review_scores_location, review_dim_delta.review_scores_value,
       review_dim_delta.review_scores_cleanliness, review_dim_delta.review_scores_checkin,
       review_dim_delta.review_scores_communication, review_dim_delta.reviews_per_month,
       CURRENT_DATE, NULL, TRUE
FROM review_dim_delta
JOIN review_dim
    ON review_dim_delta.listing_id = review_dim.listing_id
WHERE review_dim.is_current  = FALSE
  AND review_dim.expiry_date = CURRENT_DATE::text
  AND NOT EXISTS (
      SELECT 1 FROM review_dim existing
      WHERE existing.listing_id = review_dim_delta.listing_id
        AND existing.is_current = TRUE
  );

-- Step 3: insert brand new records
INSERT INTO review_dim
    (listing_id, review_scores_rating, review_scores_location,
     review_scores_value, review_scores_cleanliness, review_scores_checkin,
     review_scores_communication, reviews_per_month,
     effective_date, expiry_date, is_current)
SELECT review_dim_delta.listing_id, review_dim_delta.review_scores_rating,
       review_dim_delta.review_scores_location, review_dim_delta.review_scores_value,
       review_dim_delta.review_scores_cleanliness, review_dim_delta.review_scores_checkin,
       review_dim_delta.review_scores_communication, review_dim_delta.reviews_per_month,
       CURRENT_DATE, NULL, TRUE
FROM review_dim_delta
WHERE NOT EXISTS (
    SELECT 1 FROM review_dim
    WHERE review_dim.listing_id = review_dim_delta.listing_id
);

-- Step 4: verify
SELECT review_dim.listing_id, review_dim.review_scores_rating,
       review_dim.review_scores_location, review_dim.review_scores_cleanliness,
       review_dim.reviews_per_month, review_dim.effective_date,
       review_dim.expiry_date, review_dim.is_current
FROM review_dim
WHERE review_dim.listing_id IN (3781, 5506, 999999)
ORDER BY review_dim.listing_id, review_dim.effective_date;


-- ============================================================
-- 4. SCD TYPE 2 - property_dim
-- Tracks changes to property_type, building_class, living_area, year_built
-- DISTINCT ON guarantees one inserted row per property_id even if
-- the delta load is run more than once
-- ============================================================
DROP TABLE IF EXISTS property_dim_delta;
CREATE TABLE property_dim_delta (
    property_id    BIGINT,
    year_built     FLOAT,
    property_type  VARCHAR(100),
    building_class VARCHAR(100),
    living_area    INTEGER
);

INSERT INTO property_dim_delta VALUES
    (100001000, 1900.0, 'THREE-FAM DWELLING', 'RE - Row End',    2500),
    (100002000, 1920.0, 'THREE-FAM DWELLING', 'RM - Row Middle', 2400),
    (999999999, 2005.0, 'RESIDENTIAL CONDO',  'CD - Condo',      1200);

SELECT * FROM property_dim_delta;

-- Step 1: expire changed rows
UPDATE property_dim
SET expiry_date = CURRENT_DATE::text,
    is_current  = FALSE
WHERE property_dim.is_current = TRUE
  AND property_dim.expiry_date IS NULL
  AND property_dim.property_id IN (
      SELECT property_dim_delta.property_id
      FROM property_dim_delta
      JOIN property_dim
          ON property_dim_delta.property_id = property_dim.property_id
      WHERE property_dim.is_current = TRUE
        AND (   property_dim_delta.property_type IS DISTINCT FROM property_dim.property_type
             OR property_dim_delta.building_class IS DISTINCT FROM property_dim.building_class
             OR property_dim_delta.living_area IS DISTINCT FROM property_dim.living_area
             OR property_dim_delta.year_built IS DISTINCT FROM property_dim.year_built)
  );

-- Step 2: insert new current rows for changed records
INSERT INTO property_dim
    (property_id, year_built, property_type, building_class, living_area,
     effective_date, expiry_date, is_current)
SELECT DISTINCT ON (property_dim_delta.property_id)
       property_dim_delta.property_id, property_dim_delta.year_built,
       property_dim_delta.property_type, property_dim_delta.building_class,
       property_dim_delta.living_area, CURRENT_DATE, NULL, TRUE
FROM property_dim_delta
JOIN property_dim
    ON property_dim_delta.property_id = property_dim.property_id
WHERE property_dim.is_current  = FALSE
  AND property_dim.expiry_date = CURRENT_DATE::text
  AND NOT EXISTS (
      SELECT 1 FROM property_dim existing
      WHERE existing.property_id = property_dim_delta.property_id
        AND existing.is_current  = TRUE
  );

-- Step 3: insert brand new records
INSERT INTO property_dim
    (property_id, year_built, property_type, building_class, living_area,
     effective_date, expiry_date, is_current)
SELECT DISTINCT ON (property_dim_delta.property_id)
       property_dim_delta.property_id, property_dim_delta.year_built,
       property_dim_delta.property_type, property_dim_delta.building_class,
       property_dim_delta.living_area, CURRENT_DATE, NULL, TRUE
FROM property_dim_delta
WHERE NOT EXISTS (
    SELECT 1 FROM property_dim
    WHERE property_dim.property_id = property_dim_delta.property_id
);

-- Step 4: verify
SELECT property_dim.property_id, property_dim.property_type,
       property_dim.building_class, property_dim.living_area,
       property_dim.year_built, property_dim.effective_date,
       property_dim.expiry_date, property_dim.is_current
FROM property_dim
WHERE property_dim.property_id IN (100001000, 100002000, 999999999)
ORDER BY property_dim.property_id, property_dim.effective_date;

-- Duplicate check: every property should have exactly 1 current row
SELECT property_dim.property_id,
       COUNT(*) FILTER (WHERE property_dim.is_current = TRUE)  AS current_rows,
       COUNT(*) FILTER (WHERE property_dim.is_current = FALSE) AS expired_rows,
       COUNT(*)                                                AS total_rows
FROM property_dim
WHERE property_dim.property_id IN (100001000, 100002000, 999999999)
GROUP BY property_dim.property_id
ORDER BY property_dim.property_id;


-- ============================================================
-- 5. SCD TYPE 3 - property_condition_dim
-- No new rows: current values shift into the previous_* columns
-- in the same row and the new values become current
-- ============================================================
DROP TABLE IF EXISTS property_condition_delta;
CREATE TABLE property_condition_delta (
    property_id  BIGINT,
    overall_cond VARCHAR(100),
    year_remodel FLOAT
);

INSERT INTO property_condition_delta VALUES
    (100001000, 'E - Excellent', 2026.0),
    (100002000, 'G - Good',      1920.0),
    (999999999, 'A - Average',   2020.0);

SELECT * FROM property_condition_delta;

-- Step 1: shift current -> previous and apply the new values
UPDATE property_condition_dim
SET previous_overall_cond = property_condition_dim.current_overall_cond,
    current_overall_cond  = property_condition_delta.overall_cond,
    previous_year_remodel = property_condition_dim.current_year_remodel,
    current_year_remodel  = property_condition_delta.year_remodel,
    date_changed          = CURRENT_DATE
FROM property_condition_delta
WHERE property_condition_dim.property_id = property_condition_delta.property_id
  AND (   property_condition_delta.overall_cond IS DISTINCT FROM property_condition_dim.current_overall_cond
       OR property_condition_delta.year_remodel IS DISTINCT FROM property_condition_dim.current_year_remodel);

-- Step 2: insert brand new properties (previous columns are NULL - no history)
INSERT INTO property_condition_dim
    (property_id, current_overall_cond, previous_overall_cond,
     current_year_remodel, previous_year_remodel, date_changed)
SELECT property_condition_delta.property_id, property_condition_delta.overall_cond,
       NULL, property_condition_delta.year_remodel, NULL, CURRENT_DATE
FROM property_condition_delta
WHERE NOT EXISTS (
    SELECT 1 FROM property_condition_dim
    WHERE property_condition_dim.property_id = property_condition_delta.property_id
);

-- Step 3: verify
SELECT property_condition_dim.condition_id, property_condition_dim.property_id,
       property_condition_dim.current_overall_cond, property_condition_dim.previous_overall_cond,
       property_condition_dim.current_year_remodel, property_condition_dim.previous_year_remodel,
       property_condition_dim.date_changed
FROM property_condition_dim
WHERE property_condition_dim.property_id IN (100001000, 100002000, 999999999)
ORDER BY property_condition_dim.property_id;


-- ============================================================
-- 6. ANALYTICAL QUERIES
-- Pattern used in every query: each fact table is aggregated to ONE
-- row per NEIGHBORHOOD in its own CTE, then the CTEs are joined on
-- neighborhood.
--   * Joining both fact tables directly would multiply rows
--     (cartesian product) before the GROUP BY runs.
--   * Aggregating to location_id (zipcode) first and then averaging
--     those averages gives every zipcode equal weight, no matter how
--     many homes or listings it has. Aggregating straight to the
--     neighborhood avoids that.
-- Home values exclude condo parking spaces and land parcels
-- (median ~$44,000), which are not homes.
-- ============================================================


-- ------------------------------------------------------------
-- Question 1: How do property values in Boston neighborhoods
-- influence Airbnb prices?
-- ------------------------------------------------------------
WITH airbnb_stats AS (
    SELECT location_dim.neighborhood,
           COUNT(*)                                                   AS total_listings,
           ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2)  AS average_listing,
           ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP
                 (ORDER BY airbnb_listing_fact.listing_price)::numeric, 2) AS median_listing
    FROM airbnb_listing_fact
    JOIN listing_dim
        ON airbnb_listing_fact.listing_id = listing_dim.listing_id
    JOIN location_dim
        ON airbnb_listing_fact.location_id = location_dim.location_id
    WHERE listing_dim.is_current = TRUE          -- SCD2 filter
    GROUP BY location_dim.neighborhood
),
property_stats AS (
    SELECT location_dim.neighborhood,
           COUNT(*)                                                     AS total_properties,
           ROUND(AVG(property_value_fact.property_value)::numeric, 2)  AS average_property,
           ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP
                 (ORDER BY property_value_fact.property_value)::numeric, 2) AS median_property
    FROM property_value_fact
    JOIN property_dim
        ON property_value_fact.property_id = property_dim.property_id
    JOIN location_dim
        ON property_value_fact.location_id = location_dim.location_id
    WHERE property_dim.is_current = TRUE         -- SCD2 filter
      AND property_dim.property_type NOT IN
          ('CONDO PARKING (RES)', 'RESIDENTIAL LAND', 'RES LAND (Unusable)')
    GROUP BY location_dim.neighborhood
),
rank_locations AS (
    SELECT airbnb_stats.neighborhood,
           property_stats.total_properties,
           airbnb_stats.total_listings,
           property_stats.average_property,
           property_stats.median_property,
           airbnb_stats.average_listing,
           airbnb_stats.median_listing,
           RANK() OVER (ORDER BY property_stats.average_property DESC) AS property_value_rank,
           RANK() OVER (ORDER BY airbnb_stats.average_listing DESC)    AS airbnb_price_rank
    FROM airbnb_stats
    JOIN property_stats
        ON airbnb_stats.neighborhood = property_stats.neighborhood
)
SELECT rank_locations.neighborhood,
       rank_locations.total_properties,
       rank_locations.total_listings,
       rank_locations.average_property,
       rank_locations.median_property,
       rank_locations.average_listing,
       rank_locations.median_listing,
       rank_locations.property_value_rank,
       rank_locations.airbnb_price_rank
FROM rank_locations
ORDER BY rank_locations.property_value_rank;


-- ------------------------------------------------------------
-- Question 2: Is there a correlation between property
-- characteristics and Airbnb listings?
-- CORR() OVER () runs across the neighborhood rows. Neighborhoods with
-- fewer than 30 listings are left out of the correlations (FILTER):
-- one tiny neighborhood can swing r on its own.
-- Value per square foot is added because total value mixes up
-- expensive locations with large houses.
-- ------------------------------------------------------------
WITH property_characteristics AS (
    SELECT location_dim.neighborhood,
           ROUND(AVG(property_value_fact.property_value)::numeric, 2) AS avg_property_value,
           ROUND(AVG(property_dim.living_area)::numeric, 2)           AS avg_living_area,
           ROUND(AVG(property_dim.year_built)::numeric, 0)            AS avg_year_built,
           ROUND(AVG(property_value_fact.property_value /
                     NULLIF(property_dim.living_area, 0))::numeric, 2) AS avg_value_per_sqft
    FROM property_value_fact
    JOIN property_dim
        ON property_value_fact.property_id = property_dim.property_id
    JOIN location_dim
        ON property_value_fact.location_id = location_dim.location_id
    WHERE property_dim.is_current = TRUE         -- SCD2 filter
      AND property_dim.property_type NOT IN
          ('CONDO PARKING (RES)', 'RESIDENTIAL LAND', 'RES LAND (Unusable)')
      AND property_dim.living_area > 0
    GROUP BY location_dim.neighborhood
),
airbnb_characteristics AS (
    SELECT location_dim.neighborhood,
           COUNT(*)                                                          AS total_listings,
           ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2)         AS avg_listing_price,
           ROUND(AVG(airbnb_listing_fact.total_price_per_night)::numeric, 2) AS avg_total_price,
           ROUND(AVG(listing_dim.bedrooms)::numeric, 2)                      AS avg_bedrooms,
           ROUND(AVG(listing_dim.bathrooms)::numeric, 2)                     AS avg_bathrooms
    FROM airbnb_listing_fact
    JOIN listing_dim
        ON airbnb_listing_fact.listing_id = listing_dim.listing_id
    JOIN location_dim
        ON airbnb_listing_fact.location_id = location_dim.location_id
    WHERE listing_dim.is_current = TRUE          -- SCD2 filter
    GROUP BY location_dim.neighborhood
),
ranked AS (
    SELECT property_characteristics.neighborhood,
           property_characteristics.avg_property_value,
           property_characteristics.avg_value_per_sqft,
           property_characteristics.avg_living_area,
           property_characteristics.avg_year_built,
           airbnb_characteristics.total_listings,
           airbnb_characteristics.avg_listing_price,
           airbnb_characteristics.avg_total_price,
           airbnb_characteristics.avg_bedrooms,
           airbnb_characteristics.avg_bathrooms,
           RANK() OVER (ORDER BY property_characteristics.avg_property_value DESC) AS property_value_rank,
           RANK() OVER (ORDER BY airbnb_characteristics.avg_listing_price DESC)    AS listing_price_rank,
           RANK() OVER (ORDER BY property_characteristics.avg_living_area DESC)    AS living_area_rank,
           RANK() OVER (ORDER BY airbnb_characteristics.avg_bedrooms DESC)         AS bedrooms_rank
    FROM property_characteristics
    JOIN airbnb_characteristics
        ON property_characteristics.neighborhood = airbnb_characteristics.neighborhood
)
SELECT ranked.neighborhood, ranked.total_listings,
       ranked.avg_property_value, ranked.avg_value_per_sqft,
       ranked.avg_living_area, ranked.avg_year_built,
       ranked.avg_listing_price, ranked.avg_total_price,
       ranked.avg_bedrooms, ranked.avg_bathrooms,
       ranked.property_value_rank, ranked.listing_price_rank,
       ranked.living_area_rank, ranked.bedrooms_rank,
       ROUND(CORR(ranked.avg_property_value, ranked.avg_listing_price)
             FILTER (WHERE ranked.total_listings >= 30)
             OVER ()::numeric, 4) AS corr_property_vs_listing,
       ROUND(CORR(ranked.avg_value_per_sqft, ranked.avg_listing_price)
             FILTER (WHERE ranked.total_listings >= 30)
             OVER ()::numeric, 4) AS corr_value_per_sqft_vs_listing,
       ROUND(CORR(ranked.avg_property_value, ranked.avg_living_area)
             FILTER (WHERE ranked.total_listings >= 30)
             OVER ()::numeric, 4) AS corr_property_vs_living_area,
       ROUND(CORR(ranked.avg_property_value, ranked.avg_year_built)
             FILTER (WHERE ranked.total_listings >= 30)
             OVER ()::numeric, 4) AS corr_property_vs_year_built
FROM ranked
ORDER BY ranked.property_value_rank;


-- ------------------------------------------------------------
-- Question 3: Which neighborhoods have the highest average property
-- values and Airbnb prices, and how do recent remodels impact them?
-- Uses property_condition_dim (SCD Type 3) - current_year_remodel.
-- The ETL fills a missing remodel year with the year built, so a
-- home only counts as "recently remodeled" when its remodel year is
-- 2010 or later AND later than the year it was built. Otherwise
-- every home built since 2010 would count as remodeled.
-- NOTE: requires the termupdate3 notebook fix that fills the remodel
-- year before drop_duplicates()/reset_index().
-- ------------------------------------------------------------
WITH property_stats AS (
    SELECT location_dim.neighborhood,
           ROUND(AVG(property_value_fact.property_value)::numeric, 2) AS avg_property_value,
           ROUND(AVG(property_condition_dim.current_year_remodel::numeric), 0) AS avg_remodel_year,
           ROUND(100.0 * AVG(CASE
                     WHEN property_condition_dim.current_year_remodel >= 2010
                      AND property_condition_dim.current_year_remodel > property_dim.year_built
                     THEN 1 ELSE 0 END)::numeric, 2)                    AS pct_recently_remodeled
    FROM property_value_fact
    JOIN property_dim
        ON property_value_fact.property_id = property_dim.property_id
    JOIN property_condition_dim
        ON property_value_fact.property_id = property_condition_dim.property_id
    JOIN location_dim
        ON property_value_fact.location_id = location_dim.location_id
    WHERE property_dim.is_current = TRUE         -- SCD2 filter
      AND property_dim.property_type NOT IN
          ('CONDO PARKING (RES)', 'RESIDENTIAL LAND', 'RES LAND (Unusable)')
    GROUP BY location_dim.neighborhood
),
airbnb_stats AS (
    SELECT location_dim.neighborhood,
           ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2) AS avg_listing_price
    FROM airbnb_listing_fact
    JOIN listing_dim
        ON airbnb_listing_fact.listing_id = listing_dim.listing_id
    JOIN location_dim
        ON airbnb_listing_fact.location_id = location_dim.location_id
    WHERE listing_dim.is_current = TRUE          -- SCD2 filter
    GROUP BY location_dim.neighborhood
),
ranked AS (
    SELECT property_stats.neighborhood,
           property_stats.avg_property_value,
           airbnb_stats.avg_listing_price,
           property_stats.avg_remodel_year,
           property_stats.pct_recently_remodeled,
           RANK() OVER (ORDER BY property_stats.avg_property_value DESC)     AS property_value_rank,
           RANK() OVER (ORDER BY airbnb_stats.avg_listing_price DESC)        AS airbnb_price_rank,
           RANK() OVER (ORDER BY property_stats.pct_recently_remodeled DESC) AS remodel_rank
    FROM property_stats
    JOIN airbnb_stats
        ON property_stats.neighborhood = airbnb_stats.neighborhood
)
SELECT ranked.neighborhood, ranked.avg_property_value, ranked.avg_listing_price,
       ranked.avg_remodel_year, ranked.pct_recently_remodeled,
       ranked.property_value_rank, ranked.airbnb_price_rank, ranked.remodel_rank
FROM ranked
ORDER BY ranked.property_value_rank;


-- ------------------------------------------------------------
-- Question 4: Do higher property values in a neighborhood correlate
-- with better reviewed Airbnb listings?
-- AVG() skips listings with no reviews (NULL scores), so
-- rated_listings shows how many listings each average is based on;
-- neighborhoods with fewer than 30 are left out of the correlation.
-- ------------------------------------------------------------
WITH property_stats AS (
    SELECT location_dim.neighborhood,
           ROUND(AVG(property_value_fact.property_value)::numeric, 2) AS avg_property_value
    FROM property_value_fact
    JOIN property_dim
        ON property_value_fact.property_id = property_dim.property_id
    JOIN location_dim
        ON property_value_fact.location_id = location_dim.location_id
    WHERE property_dim.is_current = TRUE         -- SCD2 filter
      AND property_dim.property_type NOT IN
          ('CONDO PARKING (RES)', 'RESIDENTIAL LAND', 'RES LAND (Unusable)')
    GROUP BY location_dim.neighborhood
),
airbnb_reviews AS (
    SELECT location_dim.neighborhood,
           COUNT(review_dim.review_scores_rating)                         AS rated_listings,
           ROUND(AVG(review_dim.review_scores_rating)::numeric, 2)        AS avg_review_rating,
           ROUND(AVG(review_dim.review_scores_location)::numeric, 2)      AS avg_review_location,
           ROUND(AVG(review_dim.review_scores_value)::numeric, 2)         AS avg_review_value,
           ROUND(AVG(review_dim.review_scores_cleanliness)::numeric, 2)   AS avg_review_cleanliness,
           ROUND(AVG(review_dim.review_scores_checkin)::numeric, 2)       AS avg_review_checkin,
           ROUND(AVG(review_dim.review_scores_communication)::numeric, 2) AS avg_review_communication
    FROM airbnb_listing_fact
    JOIN review_dim
        ON airbnb_listing_fact.listing_id = review_dim.listing_id
    JOIN listing_dim
        ON airbnb_listing_fact.listing_id = listing_dim.listing_id
    JOIN location_dim
        ON airbnb_listing_fact.location_id = location_dim.location_id
    WHERE listing_dim.is_current = TRUE          -- SCD2 filters on both dimensions
      AND review_dim.is_current  = TRUE
    GROUP BY location_dim.neighborhood
),
ranked AS (
    SELECT property_stats.neighborhood,
           property_stats.avg_property_value,
           airbnb_reviews.rated_listings,
           airbnb_reviews.avg_review_rating, airbnb_reviews.avg_review_location,
           airbnb_reviews.avg_review_value, airbnb_reviews.avg_review_cleanliness,
           airbnb_reviews.avg_review_checkin, airbnb_reviews.avg_review_communication,
           RANK() OVER (ORDER BY property_stats.avg_property_value DESC) AS property_value_rank,
           RANK() OVER (ORDER BY airbnb_reviews.avg_review_rating DESC)  AS review_rating_rank
    FROM property_stats
    JOIN airbnb_reviews
        ON property_stats.neighborhood = airbnb_reviews.neighborhood
)
SELECT ranked.neighborhood, ranked.avg_property_value, ranked.rated_listings,
       ranked.avg_review_rating, ranked.avg_review_location, ranked.avg_review_value,
       ranked.avg_review_cleanliness, ranked.avg_review_checkin,
       ranked.avg_review_communication, ranked.property_value_rank,
       ranked.review_rating_rank,
       ROUND(CORR(ranked.avg_property_value, ranked.avg_review_rating)
             FILTER (WHERE ranked.rated_listings >= 30)
             OVER ()::numeric, 4) AS corr_property_vs_rating
FROM ranked
ORDER BY ranked.property_value_rank;


-- ------------------------------------------------------------
-- Question 5: Which property types generate the highest Airbnb
-- listing prices and cleaning fees?
-- A few listings at $10,000/night inflate some averages, so the
-- median is shown and the rank uses it. Types with fewer than 10
-- listings are flagged rather than ranked as if they were reliable.
-- ------------------------------------------------------------
WITH property_stats AS (
    SELECT listing_dim.property_type,
           COUNT(airbnb_listing_fact.listing_id)                              AS total_listings,
           ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2)          AS average_listing_price,
           ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP
                 (ORDER BY airbnb_listing_fact.listing_price)::numeric, 2)    AS median_listing_price,
           ROUND(AVG(airbnb_listing_fact.cleaning_fee)::numeric, 2)           AS average_cleaning_fee,
           ROUND(AVG(airbnb_listing_fact.total_price_per_night)::numeric, 2)  AS average_total_price,
           ROUND(MAX(airbnb_listing_fact.total_price_per_night)::numeric, 2)  AS max_total_price,
           ROUND(MIN(airbnb_listing_fact.total_price_per_night)::numeric, 2)  AS min_total_price
    FROM airbnb_listing_fact
    JOIN listing_dim
        ON airbnb_listing_fact.listing_id = listing_dim.listing_id
    WHERE listing_dim.is_current = TRUE
    GROUP BY listing_dim.property_type
),
rank_property_types AS (
    SELECT property_stats.property_type, property_stats.total_listings,
           property_stats.average_listing_price, property_stats.median_listing_price,
           property_stats.average_cleaning_fee,
           property_stats.average_total_price, property_stats.max_total_price,
           property_stats.min_total_price,
           property_stats.total_listings < 10 AS small_sample,
           RANK() OVER (ORDER BY property_stats.median_listing_price DESC) AS median_price_rank
    FROM property_stats
)
SELECT *
FROM rank_property_types
ORDER BY rank_property_types.small_sample, rank_property_types.median_price_rank;
