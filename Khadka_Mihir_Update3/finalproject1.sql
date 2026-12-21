SELECT * FROM location_dim

SELECT * FROM listing_dim
SELECT * FROM airbnb_listing_fact
SELECT * FROM property_value_fact

DROP TABLE IF EXISTS listing_dim_delta; 
CREATE TABLE listing_dim_delta 
( listing_id INTEGER, 
property_type VARCHAR(100),
room_type VARCHAR(100), 
bedrooms INT, 
bathrooms FLOAT
); 

INSERT INTO listing_dim_delta VALUES 
(3781, 'Condominium', 'Private Room', 2, 1.0), 
(999999, 'Apartment', 'Entire home/apt', 1, 1.0), 
(24240, 'House', 'Private Room', 1, 1.5)

SELECT * FROM listing_dim_delta;

--- Expire chnaged records in listing_dim 
UPDATE listing_dim
SET 
expiry_date = CURRENT_DATE::text, 
is_current = FALSE
WHERE listing_dim.is_current = TRUE
AND listing_dim.expiry_date IS NULL
AND listing_dim.listing_id IN ( 
SELECT listing_dim_delta.listing_id
FROM listing_dim_delta 
JOIN listing_dim
ON listing_dim_delta.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current = TRUE 
AND (listing_dim_delta.property_type != listing_dim.property_type
OR listing_dim_delta.room_type     != listing_dim.room_type
OR listing_dim_delta.bedrooms      != listing_dim.bedrooms
OR listing_dim_delta.bathrooms     != listing_dim.bathrooms
        )
);

--- New current rows for chnaged rows 
INSERT INTO listing_dim 
( listing_id, property_type, room_type, bedrooms, bathrooms, 
effective_date, expiry_date, is_current)
SELECT listing_dim_delta.listing_id, listing_dim_delta.property_type, 
listing_dim_delta.room_type, listing_dim_delta.bedrooms, listing_dim_delta.bathrooms, 
CURRENT_DATE, NULL, TRUE
FROM listing_dim_delta
JOIN listing_dim
ON listing_dim_delta.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current = FALSE
AND listing_dim.expiry_date = CURRENT_DATE::text 
AND NOT EXISTS (
SELECT 1 FROM listing_dim existing
WHERE  existing.listing_id    = listing_dim_delta.listing_id
AND  existing.property_type = listing_dim_delta.property_type
AND  existing.room_type     = listing_dim_delta.room_type
AND  existing.is_current    = TRUE
  );

-- INSERT brand new records that are not in dimension
INSERT INTO listing_dim 
( listing_id, property_type, room_type, bedrooms, bathrooms, 
effective_date, expiry_date, is_current)
SELECT listing_dim_delta.listing_id, listing_dim_delta.property_type, 
listing_dim_delta.room_type, listing_dim_delta.bedrooms, listing_dim_delta.bathrooms, 
CURRENT_DATE, NULL, TRUE
FROM listing_dim_delta
WHERE NOT EXISTS (SELECT 1 FROM listing_dim
WHERE listing_dim.listing_id = listing_dim_delta.listing_id
);

SELECT listing_dim.listing_id, listing_dim.property_type, listing_dim.room_type, 
listing_dim.effective_date, listing_dim.expiry_date, listing_dim.is_current
FROM listing_dim 
WHERE listing_dim.listing_id IN (3781, 999999, 24240)
ORDER BY listing_dim.listing_id, listing_dim.effective_date;

--- Query for: Which property types generate the highest Airbnb listing prices and cleaning fees?
WITH property_stats AS ( 
SELECT 
listing_dim.property_type, COUNT(airbnb_listing_fact.listing_id) AS total_listings, 
ROUND(AVG(airbnb_listing_fact.listing_price):: numeric, 2) AS average_listing_price,
ROUND(AVG(airbnb_listing_fact.cleaning_fee):: numeric, 2) AS average_cleaning_fee,
ROUND(AVG(airbnb_listing_fact.total_price_per_night):: numeric, 2) AS average_total_price, 
ROUND(MAX(airbnb_listing_fact.total_price_per_night):: numeric, 2) AS max_total_price, 
ROUND(MIN(airbnb_listing_fact.total_price_per_night):: numeric, 2) AS min_total_price
FROM airbnb_listing_fact JOIN listing_dim 
ON airbnb_listing_fact.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current = TRUE 
GROUP BY listing_dim.property_type
), 
rank_property_types AS (
    SELECT
        property_stats.property_type,
        property_stats.total_listings,
        property_stats.average_listing_price,
        property_stats.average_cleaning_fee,
        property_stats.average_total_price,
        property_stats.max_total_price,
        property_stats.min_total_price,
        RANK() OVER (ORDER BY property_stats.average_total_price DESC) AS average_price_rank
    FROM property_stats
)

SELECT *
FROM rank_property_types
ORDER BY rank_property_types.average_price_rank;


SELECT * FROM review_dim

--- SCD 2 Maintinence for review_dim
DROP TABLE IF EXISTS review_dim_delta;

CREATE TABLE review_dim_delta (listing_id INTEGER,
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

SELECT * FROM review_dim_delta; 



UPDATE review_dim SET 
expiry_date = CURRENT_DATE::text,  is_current = FALSE
WHERE review_dim.is_current = TRUE AND review_dim.expiry_date IS NULL AND review_dim.listing_id IN ( 
SELECT review_dim_delta.listing_id FROM review_dim_delta 
JOIN review_dim ON review_dim_delta.listing_id = review_dim.listing_id
WHERE review_dim.is_current = TRUE 
 AND (review_dim_delta.review_scores_rating        != review_dim.review_scores_rating
OR review_dim_delta.review_scores_location      != review_dim.review_scores_location
OR review_dim_delta.review_scores_value         != review_dim.review_scores_value
OR review_dim_delta.review_scores_cleanliness   != review_dim.review_scores_cleanliness
OR review_dim_delta.review_scores_checkin       != review_dim.review_scores_checkin
OR review_dim_delta.review_scores_communication != review_dim.review_scores_communication
OR review_dim_delta.reviews_per_month           != review_dim.reviews_per_month));


--- Insert new current rows for changed records
INSERT INTO review_dim (listing_id,review_scores_rating,review_scores_location,review_scores_value,
review_scores_cleanliness,review_scores_checkin,review_scores_communication,reviews_per_month,
effective_date,expiry_date,is_current)
SELECT review_dim_delta.listing_id,review_dim_delta.review_scores_rating,review_dim_delta.review_scores_location,
review_dim_delta.review_scores_value,review_dim_delta.review_scores_cleanliness,review_dim_delta.review_scores_checkin,
review_dim_delta.review_scores_communication,review_dim_delta.reviews_per_month,CURRENT_DATE,NULL,TRUE
FROM review_dim_delta
JOIN review_dim ON review_dim_delta.listing_id = review_dim.listing_id
WHERE review_dim.is_current  = FALSE
AND review_dim.expiry_date = CURRENT_DATE::text
AND NOT EXISTS (SELECT 1 FROM review_dim existing
WHERE  existing.listing_id           = review_dim_delta.listing_id
AND  existing.review_scores_rating = review_dim_delta.review_scores_rating
AND  existing.is_current           = TRUE);

--- Step 3: Insert brand new records
INSERT INTO review_dim (listing_id,review_scores_rating,review_scores_location,
review_scores_value,review_scores_cleanliness,review_scores_checkin,
review_scores_communication,reviews_per_month,effective_date,
expiry_date,is_current)
SELECT review_dim_delta.listing_id,review_dim_delta.review_scores_rating,review_dim_delta.review_scores_location,
review_dim_delta.review_scores_value,review_dim_delta.review_scores_cleanliness,review_dim_delta.review_scores_checkin,
review_dim_delta.review_scores_communication,review_dim_delta.reviews_per_month,
CURRENT_DATE,NULL,TRUE FROM review_dim_delta
WHERE NOT EXISTS (SELECT 1 FROM review_dim WHERE review_dim.listing_id = review_dim_delta.listing_id);

SELECT review_dim.listing_id,review_dim.review_scores_rating,review_dim.review_scores_location,
review_dim.review_scores_cleanliness,review_dim.reviews_per_month,review_dim.effective_date,
review_dim.expiry_date,review_dim.is_current FROM review_dim
WHERE review_dim.listing_id IN (3781, 5506, 999999)
ORDER BY review_dim.listing_id, review_dim.effective_date;

--- SCD 2 Change for Property Dim 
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

--- Step 1: Expire changed rows
UPDATE property_dim SET
expiry_date = CURRENT_DATE::text,
is_current  = FALSE
WHERE property_dim.is_current = TRUE AND property_dim.expiry_date IS NULL
 AND property_dim.property_id IN (
SELECT property_dim_delta.property_id
FROM property_dim_delta
JOIN property_dim ON property_dim_delta.property_id = property_dim.property_id
WHERE property_dim.is_current = TRUE
AND ( property_dim_delta.property_type  != property_dim.property_type
OR property_dim_delta.building_class != property_dim.building_class
OR property_dim_delta.living_area    != property_dim.living_area
 OR property_dim_delta.year_built     != property_dim.year_built)
  );

---  Insert new current rows for changed records
INSERT INTO property_dim (property_id,year_built,property_type,
building_class,living_area,effective_date,expiry_date,is_current)
SELECT DISTINCT ON (property_dim_delta.property_id)
property_dim_delta.property_id,property_dim_delta.year_built,property_dim_delta.property_type,
property_dim_delta.building_class,property_dim_delta.living_area,
CURRENT_DATE,NULL,TRUE
FROM property_dim_delta
JOIN property_dim
    ON property_dim_delta.property_id = property_dim.property_id
WHERE property_dim.is_current  = FALSE
  AND property_dim.expiry_date = CURRENT_DATE::text
  AND NOT EXISTS (
      SELECT 1 FROM property_dim existing
      WHERE  existing.property_id    = property_dim_delta.property_id
        AND  existing.property_type  = property_dim_delta.property_type
        AND  existing.building_class = property_dim_delta.building_class
        AND  existing.living_area    = property_dim_delta.living_area
        AND  existing.is_current     = TRUE
  );

--- Insert brand new records
INSERT INTO property_dim (property_id,year_built,property_type,building_class,
living_area,effective_date,expiry_date,is_current)
SELECT DISTINCT ON (property_dim_delta.property_id)
property_dim_delta.property_id,property_dim_delta.year_built,property_dim_delta.property_type,
property_dim_delta.building_class,property_dim_delta.living_area,
CURRENT_DATE,NULL,TRUE
FROM property_dim_delta
WHERE NOT EXISTS (
    SELECT 1 FROM property_dim WHERE property_dim.property_id = property_dim_delta.property_id);

--- Step 4: Verify results
SELECT property_dim.property_id,property_dim.property_type,
property_dim.building_class,property_dim.living_area,property_dim.year_built,
property_dim.effective_date,property_dim.expiry_date,property_dim.is_current
FROM property_dim
WHERE property_dim.property_id IN (100001000, 100002000, 999999999)
ORDER BY property_dim.property_id, property_dim.effective_date;


--- SCD 3 property_condition_dim
DROP TABLE IF EXISTS property_condition_delta;

CREATE TABLE property_condition_delta (
    property_id  BIGINT,
    overall_cond VARCHAR(100),
    year_remodel FLOAT);

INSERT INTO property_condition_delta VALUES
    (100001000, 'E - Excellent', 2026.0),
    (100002000, 'G - Good',      1920.0),
    (999999999, 'A - Average',   2020.0);

SELECT * FROM property_condition_delta;

UPDATE property_condition_dim
SET previous_overall_cond = property_condition_dim.current_overall_cond,
 current_overall_cond  = property_condition_delta.overall_cond,
previous_year_remodel = property_condition_dim.current_year_remodel,
current_year_remodel  = property_condition_delta.year_remodel,
 date_changed          = CURRENT_DATE
FROM property_condition_delta
WHERE property_condition_dim.property_id = property_condition_delta.property_id
  AND (property_condition_delta.overall_cond  != property_condition_dim.current_overall_cond
      OR property_condition_delta.year_remodel  != property_condition_dim.current_year_remodel);

--- Step 2: Insert brand new records
INSERT INTO property_condition_dim (property_id,current_overall_cond,
previous_overall_cond,current_year_remodel,previous_year_remodel,date_changed)
SELECT property_condition_delta.property_id,property_condition_delta.overall_cond,
NULL,property_condition_delta.year_remodel,NULL,CURRENT_DATE
FROM property_condition_delta
WHERE NOT EXISTS (SELECT 1 FROM property_condition_dim
    WHERE property_condition_dim.property_id = property_condition_delta.property_id
);

--- Step 3: Verify results
SELECT property_condition_dim.condition_id,
property_condition_dim.property_id,property_condition_dim.current_overall_cond,
property_condition_dim.previous_overall_cond,property_condition_dim.current_year_remodel,
property_condition_dim.previous_year_remodel,
property_condition_dim.date_changed
FROM property_condition_dim
WHERE property_condition_dim.property_id IN (100001000, 100002000, 999999999)
ORDER BY property_condition_dim.property_id;


--- Question 1
WITH airbnb_stats AS ( SELECT airbnb_listing_fact.location_id, ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2) AS average_listing
FROM airbnb_listing_fact
 JOIN listing_dim ON airbnb_listing_fact.listing_id = listing_dim.listing_id
 WHERE listing_dim.is_current = TRUE
GROUP BY airbnb_listing_fact.location_id
),
property_stats AS (SELECT property_value_fact.location_id,ROUND(AVG(property_value_fact.property_value)::numeric, 2) AS average_property
FROM property_value_fact
WHERE property_value_fact.location_id IS NOT NULL GROUP BY property_value_fact.location_id
),
location_type AS (SELECT location_dim.neighborhood,ROUND(AVG(property_stats.average_property)::numeric, 2) AS average_property,
ROUND(AVG(airbnb_stats.average_listing)::numeric, 2)    AS average_listing
FROM location_dim
JOIN airbnb_stats ON location_dim.location_id = airbnb_stats.location_id
JOIN property_stats ON location_dim.location_id = property_stats.location_id
GROUP BY location_dim.neighborhood
),
rank_locations AS (
SELECT location_type.neighborhood,location_type.average_property,location_type.average_listing,
RANK() OVER (ORDER BY location_type.average_property DESC) AS property_value_rank,
RANK() OVER (ORDER BY location_type.average_listing DESC)  AS airbnb_price_rank
FROM location_type
)
SELECT rank_locations.neighborhood, rank_locations.average_property,rank_locations.average_listing,
rank_locations.property_value_rank,rank_locations.airbnb_price_rank
FROM rank_locations
ORDER BY rank_locations.property_value_rank;


--- Question 4
WITH property_stats AS (SELECT property_value_fact.location_id,
ROUND(AVG(property_value_fact.property_value)::numeric, 2) AS average_property
FROM property_value_fact
WHERE property_value_fact.location_id IS NOT NULL
GROUP BY property_value_fact.location_id
),
airbnb_reviews AS (SELECT
airbnb_listing_fact.location_id,
ROUND(AVG(review_dim.review_scores_rating)::numeric, 2)        AS avg_review_rating,
ROUND(AVG(review_dim.review_scores_location)::numeric, 2)      AS avg_review_location,
ROUND(AVG(review_dim.review_scores_value)::numeric, 2)         AS avg_review_value,
ROUND(AVG(review_dim.review_scores_cleanliness)::numeric, 2)   AS avg_review_cleanliness,
ROUND(AVG(review_dim.review_scores_checkin)::numeric, 2)       AS avg_review_checkin,
ROUND(AVG(review_dim.review_scores_communication)::numeric, 2) AS avg_review_communication
FROM airbnb_listing_fact
JOIN review_dim ON airbnb_listing_fact.listing_id = review_dim.listing_id
JOIN listing_dim ON airbnb_listing_fact.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current = TRUE AND review_dim.is_current  = TRUE
GROUP BY airbnb_listing_fact.location_id
), combined AS (SELECT
location_dim.neighborhood,
ROUND(AVG(property_stats.average_property)::numeric, 2)          AS avg_property_value,
ROUND(AVG(airbnb_reviews.avg_review_rating)::numeric, 2)         AS avg_review_rating,
ROUND(AVG(airbnb_reviews.avg_review_location)::numeric, 2)       AS avg_review_location,
ROUND(AVG(airbnb_reviews.avg_review_value)::numeric, 2)          AS avg_review_value,
ROUND(AVG(airbnb_reviews.avg_review_cleanliness)::numeric, 2)    AS avg_review_cleanliness,
ROUND(AVG(airbnb_reviews.avg_review_checkin)::numeric, 2)        AS avg_review_checkin,
ROUND(AVG(airbnb_reviews.avg_review_communication)::numeric, 2)  AS avg_review_communication
FROM location_dim
JOIN airbnb_reviews ON location_dim.location_id = airbnb_reviews.location_id
JOIN property_stats ON location_dim.location_id = property_stats.location_id
GROUP BY location_dim.neighborhood
),
ranked AS (SELECT combined.neighborhood,combined.avg_property_value,combined.avg_review_rating,
combined.avg_review_location,combined.avg_review_value,combined.avg_review_cleanliness,
combined.avg_review_checkin,combined.avg_review_communication,
RANK() OVER (ORDER BY combined.avg_property_value DESC) AS property_value_rank,
 RANK() OVER (ORDER BY combined.avg_review_rating DESC)  AS review_rating_rank
FROM combined)
SELECT ranked.neighborhood,ranked.avg_property_value,ranked.avg_review_rating,
ranked.avg_review_location,ranked.avg_review_value,ranked.avg_review_cleanliness,
ranked.avg_review_checkin,ranked.avg_review_communication,ranked.property_value_rank,
ranked.review_rating_rank
FROM ranked
ORDER BY ranked.property_value_rank;


SELECT * FROM property_listing_fact










UPDATE listing_dim
SET room_type = 'Private room'
WHERE listing_dim.room_type = 'Private Room';

DROP TABLE property_listing_fact;


--- Question 2
WITH property_stats AS (SELECT property_value_fact.location_id,
ROUND(SUM(property_value_fact.property_value) /
            NULLIF(COUNT(property_value_fact.property_id), 0)
        ::numeric, 2) AS avg_property_value
FROM property_value_fact
WHERE property_value_fact.location_id IS NOT NULL
GROUP BY property_value_fact.location_id),
property_characteristics AS (SELECT property_value_fact.location_id,
ROUND(AVG(property_dim.living_area)::numeric, 2) AS avg_living_area,
ROUND(AVG(property_dim.year_built)::numeric, 0)  AS avg_year_built
FROM property_value_fact JOIN property_dim ON property_value_fact.property_id = property_dim.property_id
WHERE property_value_fact.location_id IS NOT NULL AND property_dim.is_current = TRUE
GROUP BY property_value_fact.location_id
),
airbnb_characteristics AS (SELECT
airbnb_listing_fact.location_id,
ROUND(AVG(airbnb_listing_fact.listing_price)::numeric, 2)         AS avg_listing_price,
ROUND(AVG(airbnb_listing_fact.total_price_per_night)::numeric, 2) AS avg_total_price,
ROUND(AVG(listing_dim.bedrooms)::numeric, 2)                      AS avg_bedrooms,
ROUND(AVG(listing_dim.bathrooms)::numeric, 2)                     AS avg_bathrooms
FROM airbnb_listing_fact
JOIN listing_dim ON airbnb_listing_fact.listing_id = listing_dim.listing_id
WHERE listing_dim.is_current = TRUE
GROUP BY airbnb_listing_fact.location_id
),
combined AS (SELECT location_dim.neighborhood,
ROUND(AVG(property_stats.avg_property_value)::numeric, 2)        AS avg_property_value,
ROUND(AVG(property_characteristics.avg_living_area)::numeric, 2) AS avg_living_area,
ROUND(AVG(property_characteristics.avg_year_built)::numeric, 0)  AS avg_year_built,
ROUND(AVG(airbnb_characteristics.avg_listing_price)::numeric, 2) AS avg_listing_price,
ROUND(AVG(airbnb_characteristics.avg_total_price)::numeric, 2)   AS avg_total_price,
ROUND(AVG(airbnb_characteristics.avg_bedrooms)::numeric, 2)      AS avg_bedrooms,
ROUND(AVG(airbnb_characteristics.avg_bathrooms)::numeric, 2)     AS avg_bathrooms
FROM location_dim
JOIN property_stats ON location_dim.location_id = property_stats.location_id
JOIN property_characteristics ON location_dim.location_id = property_characteristics.location_id
JOIN airbnb_characteristics ON location_dim.location_id = airbnb_characteristics.location_id
GROUP BY location_dim.neighborhood),

ranked AS (SELECT combined.neighborhood,combined.avg_property_value,
combined.avg_living_area,combined.avg_year_built,combined.avg_listing_price,
combined.avg_total_price,combined.avg_bedrooms,combined.avg_bathrooms,
RANK() OVER (ORDER BY combined.avg_property_value DESC) AS property_value_rank,
RANK() OVER (ORDER BY combined.avg_listing_price DESC)  AS listing_price_rank,
RANK() OVER (ORDER BY combined.avg_living_area DESC)    AS living_area_rank,
RANK() OVER (ORDER BY combined.avg_bedrooms DESC)       AS bedrooms_rank
FROM combined
)
SELECT ranked.neighborhood,ranked.avg_property_value,ranked.avg_living_area,
ranked.avg_year_built,ranked.avg_listing_price,ranked.avg_total_price,
ranked.avg_bedrooms,ranked.avg_bathrooms,ranked.property_value_rank,
ranked.listing_price_rank,ranked.living_area_rank,ranked.bedrooms_rank,
ROUND(CORR(ranked.avg_property_value, ranked.avg_listing_price)
 OVER ()::numeric, 4) AS corr_property_vs_listing,
 ROUND(CORR(ranked.avg_property_value, ranked.avg_living_area)
 OVER ()::numeric, 4) AS corr_property_vs_living_area,
ROUND(CORR(ranked.avg_property_value, ranked.avg_year_built)
OVER ()::numeric, 4) AS corr_property_vs_year_built
FROM ranked
ORDER BY ranked.property_value_rank;





