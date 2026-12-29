# Boston Airbnb & Property Explorer

An interactive Streamlit app that combines **4,368 Boston Airbnb listings** (Inside Airbnb,
September 2026) with the
**City of Boston FY2026 property assessments** to answer two questions:

1. **How do Boston's neighborhoods compare** on nightly prices, home values, value per
   square foot and guest ratings? (Neighborhood Explorer)
2. **Would a home in a given neighborhood pay off as a full-time Airbnb?** (Is It Worth It?)

**Live app:** _add your Streamlit Cloud link here_

## Features

- **Home**: what the app is, four headline numbers, a card for each page, and the key findings.
- **Neighborhood Explorer**: a map of Boston's 25 neighborhoods shaded by their real boundaries
  for any metric (as a median or an average). Click a neighborhood to see its numbers beside
  the map; tabs hold the ranking, prices and condo values by bedroom count, the full table and
  the SQL.
- **Is It Worth It? calculator**: choose a neighborhood, home type, bedrooms, bathrooms and
  guests. It suggests a nightly price from the price model (with the median of similar
  listings beside it) and fills in the median home price, occupancy and property tax,
  then estimates revenue, net operating income, cap rate, and the occupancy needed to hit
  your target return. Every input can be changed. It also compares all neighborhoods under
  the same costs.
- **Who Runs the Listings**: groups hosts by how many Boston listings their account runs and
  compares single-listing hosts with operators: share of supply, prices, monthly rentals,
  registration and ratings, by neighborhood. Large accounts are ranked, not named.
- **Price model**: a gradient boosting model that predicts nightly prices for short-term
  listings. Tested on 458 held-out listings, its typical error is $80 a night against $107
  for the median of the same neighborhood and bedrooms, and 55% of predictions land within
  20% of the real price (40% before). The page compares five methods and shows where the
  model is weaker and which inputs it relies on.
- **SQL Explorer**: the project's business questions as SQL queries that run live, with the
  query and results side by side, plus a read-only box for writing your own SQL.
- **About the data**: sources, method, findings and limitations.

## Key findings

- **Value per square foot predicts nightly price better than total home value**
  (r = 0.70 vs 0.53 across neighborhoods). Location drives Airbnb pricing more than house size.
- **Expensive neighborhoods don't earn better reviews** (r = −0.40 between home value and rating).
- **42% of Boston "Airbnbs" are really monthly rentals** that require stays of 28+ nights;
  in Chinatown and the West End it's over 80%.
- **Short-term listings are almost all registered with the city.** Only 34 of 2,512 show no
  registration or exemption; the unregistered listings are nearly all monthly rentals.
- **A few accounts run most of the listings.** Hosts with 5+ Boston listings are 12% of hosts
  but run 60% of listings. Large operators' listings are less often registered (45% vs 72%) and
  rated lower (4.67 vs 4.86) than single-listing hosts'.
- **Airbnb returns are highest outside the priciest areas.** For a one-bedroom condo under the
  calculator's default costs, Allston (11.7%), the North End (9.8%) and South Boston (9.6%)
  lead; Back Bay (2.8%) and Bay Village (1.6%) trail. Before financing, and occupancy is estimated.

## Background

This started as my CS689 data warehouse term project: a Python ETL into a PostgreSQL
constellation schema (3 fact tables, 6 dimensions with SCD types 1–3), analyzed with SQL
and Tableau. While building the app I revisited the pipeline and fixed several issues:

| Issue in the original | Fix in this app |
|---|---|
| Location table kept one neighborhood per zipcode, mislabeling ~26% of listings and dropping South End, Chinatown and Bay Village | Each listing keeps its own neighborhood |
| Neighborhood values were averages of zipcode averages (Back Bay overstated by 47%) | Statistics computed directly from rows |
| Means distorted by outliers | Medians as headline numbers, averages available |
| Parking spaces and land counted as homes | Only condos and 1–3 family homes |
| Older Kaggle snapshot, not from the same period as the FY2026 assessments | Inside Airbnb, September 2026 |
| Monthly (28+ night) rentals mixed in with nightly Airbnbs | Flagged; excluded from the calculator |

## How it works

```
raw CSVs ──► etl/build_data.py ──► data/listings.csv, data/homes.parquet
             (Python: clean rows,     (row-level, ~2 MB)
              label neighborhoods)            │
                                              ▼  loaded into DuckDB at startup
                                   sql/app_views.sql
                                   (SQL: weighted medians, rankings, joins)
                                              │
                         ┌────────────────────┼──────────────────────┐
                         ▼                    ▼                      ▼
                 Explorer + Calculator   SQL Explorer page      About page
                                       (sql/business_questions.sql)
```

Python only cleans and labels rows; **every statistic in the app is computed in SQL**.
Highlights in the SQL: a weighted median built from `UNPIVOT`, running-sum window functions and
`PIVOT`-style `FILTER` aggregates; `RANK()` and `CORR() ... FILTER ... OVER ()` window functions;
and CTEs that aggregate each dataset before joining to avoid a cartesian product.

The SQL Explorer runs visitors' queries on a read-only DuckDB connection with file access
disabled, so they can't change the data or read files on the server.

## Project structure

```
app.py                       entry point, navigation and footer
views/home.py                Home page
common.py                    builds the DuckDB database, runs queries, formatting, colors
views/explorer.py            Neighborhood Explorer page
views/calculator.py          Is It Worth It? page
views/price_model.py         Price model page
views/hosts.py               Who Runs the Listings page
views/sql_explorer.py        SQL Explorer page
views/about.py               About the data page
etl/build_data.py            cleans the raw CSVs into the files in data/
etl/train_model.py           trains and tests the price model, saves it to models/
models/                      the saved price model and its test results
sql/app_views.sql            DuckDB SQL that builds every table the app uses
sql/business_questions.sql   the project's business questions Q1-Q9 (run live in the app)
sql/hosts.sql                largest operator accounts (Hosts page)
sql/warehouse.sql            the original PostgreSQL warehouse: SCD loads and analytical queries
data/                        cleaned row-level data and neighborhood boundaries (~3 MB)
```

## Run it locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Rebuild the data (optional)

The `data/` folder is already built and the SQL runs automatically when the app starts. To rebuild it from the raw sources, download them into
`raw/` (which is git-ignored, because the assessment file is ~80 MB):

- Airbnb listings: https://insideairbnb.com/get-the-data/ (Boston, "Detailed Listings data",
  `listings.csv.gz`; licensed CC BY 4.0, data © Inside Airbnb)
- FY2026 property assessment: https://data.boston.gov/dataset/property-assessment

```bash
python etl/build_data.py --listings raw/listings.csv.gz \
    --property raw/fy2026-property-assessment-data_12_23_2025.csv
```

## Method notes

- **Central neighborhoods.** The assessor records central addresses only as "BOSTON", so for
  Back Bay, Downtown, Beacon Hill, the North and South End, Fenway and five smaller areas,
  home values come from the zipcodes where each neighborhood's listings are, weighted by the
  share of listings in each zipcode. Inside Airbnb no longer publishes zipcodes, so that mix is
  saved from an earlier Boston listings file in `etl/central_zip_shares.csv`.
- **Occupancy** is Inside Airbnb's own estimate of nights booked in the past 365 days
  (`estimated_occupancy_l365d`), based on reviews and minimum stays and capped at 255 nights.
  The calculator's default uses active short-term entire homes (minimum stay under 28 nights,
  12+ reviews in the past year).
- **Prices** are Inside Airbnb's quotes for specific upcoming dates (mostly fall 2026), after
  any discounts. Listings with no quote are counted but left out of price statistics.
- **Small neighborhoods in the calculator.** Where there are fewer than 5 same-size listings,
  the price is the citywide median for that size, adjusted by how the neighborhood's listings
  compare with same-size listings citywide. These are marked with an asterisk.
- **Cap rate** assumes an all-cash purchase and ignores financing.

## Limitations

Assessed value is not a sale price; occupancy is estimated, not observed; prices are fall
quotes and don't capture seasonal swings; Inside Airbnb no longer publishes cleaning fees. Boston restricts short-term rentals,
so the calculator is for exploring the data, not an investment recommendation.

## Retrain the price model (optional)

After rebuilding the data, retrain the model so it matches:

```bash
python etl/train_model.py
```

It pulls short-term listings with SQL, holds out 20% as a test set, scores two baselines and
three models (linear regression, random forest, gradient boosting), and saves gradient
boosting to `models/`. The random forest scores about $2 better but its file is ~20 MB, so the
app uses gradient boosting (under 1 MB).

## Tools

Python · SQL (DuckDB, PostgreSQL) · pandas · scikit-learn · Streamlit · Plotly · pydeck
