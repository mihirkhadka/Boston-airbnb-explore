# Boston Airbnb & Property Explorer

An interactive Streamlit app that combines **3,842 Boston Airbnb listings** with the
**City of Boston FY2026 property assessments** to answer two questions:

1. **How do Boston's neighborhoods compare** on nightly prices, home values, value per
   square foot and guest ratings? (Neighborhood Explorer)
2. **Would a home in a given neighborhood pay off as a full-time Airbnb?** (Is It Worth It?)

**Live app:** _add your Streamlit Cloud link here_

## Features

- **Neighborhood Explorer**: map of 25 neighborhoods colored by any metric, a ranking chart,
  and a detail view with price and condo value by bedroom count.
- **Is It Worth It? calculator**: choose a neighborhood, home type and bedroom count. It
  fills in the median home price, nightly rate, occupancy and property tax from the data,
  then estimates revenue, net operating income, cap rate, and the occupancy needed to hit
  your target return. Every input can be changed. It also compares all neighborhoods under
  the same costs.
- **About the data**: sources, method, findings and limitations.

## Key findings

- **Value per square foot predicts nightly price far better than total home value**
  (r = 0.80 vs 0.54 across neighborhoods). Location drives Airbnb pricing more than house size.
- **Expensive neighborhoods don't earn better reviews** (r = −0.62 between home value and rating).
- **Boston condos are expensive relative to Airbnb rates.** Under the default assumptions, a
  one-bedroom condo comes in under a 5% cap rate in all 25 neighborhoods. The best are Allston
  (4.9%) and the North End (4.7%); the priciest areas, like Back Bay, are near 1%.

## Background

This started as my CS689 data warehouse term project: a Python ETL into a PostgreSQL
constellation schema (3 fact tables, 6 dimensions with SCD types 1–3), analyzed with SQL
and Tableau. While building the app I revisited the pipeline and fixed several issues:

| Issue in the original | Fix in this app |
|---|---|
| Location table kept one neighborhood per zipcode, mislabeling ~26% of listings and dropping South End, Chinatown and Bay Village | Each listing keeps its own neighborhood |
| Neighborhood values were averages of zipcode averages (Back Bay overstated by 47%) | Statistics computed directly from rows |
| Means distorted by outliers (several listings at $10,000/night) | Medians as headline numbers |
| Parking spaces and land counted as homes | Only condos and 1–3 family homes |
| Missing cleaning fees filled with the city median | Left missing |

## Project structure

```
app.py                  entry point and navigation
common.py               data loading, formatting, colors
views/explorer.py       Neighborhood Explorer page
views/calculator.py     Is It Worth It? page
views/about.py          About the data page
etl/build_data.py       turns the raw CSVs into the small files in data/
sql/warehouse.sql       the original PostgreSQL warehouse: SCD loads and the 5 analytical queries
data/                   prebuilt data the app reads (~500 KB)
```

## Run it locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Rebuild the data (optional)

The `data/` folder is already built. To rebuild it from the raw sources, download them into
`raw/` (which is git-ignored, because the assessment file is ~80 MB):

- Airbnb listings: https://www.kaggle.com/datasets/katerynaosadchuk/boston-airbnb-listings
- FY2026 property assessment: https://data.boston.gov/dataset/property-assessment

```bash
python etl/build_data.py --listings raw/boston_listings.csv \
    --property raw/fy2026-property-assessment-data_12_23_2025.csv
```

## Method notes

- **Central neighborhoods.** The assessor records central addresses only as "BOSTON", so for
  Back Bay, Downtown, Beacon Hill, the North and South End, Fenway and five smaller areas,
  home values come from the zipcodes where each neighborhood's listings are, weighted by the
  share of listings in each zipcode.
- **Occupancy** is estimated with Inside Airbnb's review-based model: reviews per month × 12
  ÷ 0.5 review rate × 3-night average stay, capped at 70%. The calculator's default uses
  active listings (at least one review a month).
- **Cap rate** assumes an all-cash purchase and ignores financing.

## Limitations

The Airbnb snapshot and the FY2026 assessments come from different years; assessed value is
not a sale price; occupancy is estimated, not observed. Boston restricts short-term rentals,
so the calculator is for exploring the data, not an investment recommendation.

## Tools

Python · pandas · NumPy · Streamlit · Plotly · pydeck
