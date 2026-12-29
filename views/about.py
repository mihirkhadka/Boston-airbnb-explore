import numpy as np
import plotly.express as px
import streamlit as st

from common import BLUE, SQL, chart_layout, load, parse_sql_file, query

listings, prop, nb = load()
big = nb[nb["n_listings"] >= 30]

st.title("About the data")

st.markdown("""
### Sources
- **Boston Airbnb listings**: [Inside Airbnb](https://insideairbnb.com/get-the-data/), detailed
  listings scraped September 19–20, 2026: {n:,} listings, licensed CC BY 4.0. Data © Inside Airbnb.
- **Boston FY2026 Property Assessment**: [City of Boston open data](https://data.boston.gov/dataset/property-assessment),
  condos and 1–3 family homes only.

The app started as a CS689 data warehouse project (Python ETL → PostgreSQL star schema → Tableau).

**How the app works:** Python (`etl/build_data.py`) only cleans the raw files and labels each row
with its neighborhood. Every statistic is then computed in SQL with DuckDB: `sql/app_views.sql`
builds the summary tables when the app starts, and `sql/business_questions.sql` holds the
project's business questions, which you can run on the **SQL Explorer** page. The original
PostgreSQL warehouse script is in `sql/warehouse.sql`. The calculator's suggested price comes
from a gradient boosting model trained with scikit-learn (`etl/train_model.py`); its inputs are
pulled with SQL, and the **Price model** page shows how accurate it is.
""".format(n=len(listings)))

st.markdown("### What I found")
# same SQL as Question 2 on the SQL Explorer page
q2 = query(parse_sql_file(SQL / "business_questions.sql")["q2"]["sql"]).set_index("relationship")
r_sqft = q2.loc["Value per sq ft vs nightly price", "r"]
r_val = q2.loc["Home value vs nightly price", "r"]
r_rev = query("SELECT CORR(median_home_value, avg_rating) FROM neighborhood_stats "
              "WHERE n_listings >= 30").iloc[0, 0]
c = st.columns(3)
c[0].metric("Value per sq ft vs nightly price", f"r = {r_sqft:.2f}")
c[1].metric("Total home value vs nightly price", f"r = {r_val:.2f}")
c[2].metric("Home value vs review rating", f"r = {r_rev:.2f}")
ls = query("""SELECT AVG(CASE WHEN NOT is_short_term THEN 1.0 WHEN is_short_term THEN 0 END) * 100 AS pct_monthly,
                     COUNT(*) FILTER (WHERE is_short_term) AS n_st,
                     COUNT(*) FILTER (WHERE is_short_term AND license_status = 'None listed') AS unreg_st,
                     COUNT(*) FILTER (WHERE price IS NULL) AS n_unpriced
              FROM listings_v""").iloc[0]
pct_monthly, n_st, unreg_st, n_unpriced = ls["pct_monthly"], int(ls["n_st"]), int(ls["unreg_st"]), int(ls["n_unpriced"])
st.markdown(f"""
- **Location, not house size, drives Airbnb prices.** Value per square foot tracks nightly price
  much more closely (r = {r_sqft:.2f}) than total home value does (r = {r_val:.2f}). Total value is
  pushed up in places like Dorchester and West Roxbury by larger houses and multi-family homes.
- **Pricier neighborhoods don't get better reviews.** The correlation is {r_rev:.2f}: guests
  tend to rate listings in expensive areas lower.
- **{pct_monthly:.0f}% of Boston "Airbnbs" are really monthly rentals.** They require a stay of
  28 nights or more. In Chinatown and the West End it's more than 80%.
- **Short-term listings are almost all registered.** Only {unreg_st} of {n_st:,} short-term listings
  show no city registration or exemption. The unregistered listings are almost all monthly
  rentals, which don't need one.
- **A few accounts run most listings.** Hosts with 5+ Boston listings are about 12% of hosts but
  run 60% of listings; their listings are less often registered and rated lower (see Who Runs
  the Listings).
- Correlations use the {len(big)} neighborhoods with at least 30 listings.
""")

f = px.scatter(big, x="median_value_per_sqft", y="median_price", hover_name="neighborhood",
               size="n_listings", size_max=28,
               labels={"median_value_per_sqft": "Median home value per sq ft ($)",
                       "median_price": "Median nightly price ($)", "n_listings": "Listings"})
f.update_traces(marker=dict(color=BLUE, line=dict(color="white", width=2)), selector=dict(mode="markers"))
slope, intercept = np.polyfit(big["median_value_per_sqft"], big["median_price"], 1)
xs = np.array([big["median_value_per_sqft"].min(), big["median_value_per_sqft"].max()])
f.add_scatter(x=xs, y=slope * xs + intercept, mode="lines", hoverinfo="skip",
              line=dict(color="gray", width=2, dash="dot"))
st.plotly_chart(chart_layout(f, 420), width="stretch")

st.markdown(f"""
### How neighborhoods are matched
Airbnb gives every listing a neighborhood. The assessor's file does too for most of the city
(Dorchester, Roxbury, Jamaica Plain and so on), but central addresses are all recorded as
"BOSTON". For those 11 central neighborhoods, a neighborhood's homes are the homes in the
zipcodes where its listings are, weighted by the share of listings in each zipcode. Back Bay's
listings are mostly in 02115 and 02116, so its home values come from those two zipcodes.
That's an approximation, and the explorer flags those neighborhoods.

### Fixes compared to the original project
1. **Neighborhood labels.** The original location table kept one neighborhood per zipcode, which
   mislabeled about a quarter of listings and dropped South End, Chinatown and Bay Village.
2. **No averaging of averages.** Every number is computed from the underlying rows. Averaging
   zipcode averages had overstated Back Bay's home value by 47%.
3. **Medians first.** Both datasets have extreme outliers, from luxury listings to multi-million-dollar townhouses.
4. **Parking spaces and land are excluded** from home values, and so are whole apartment buildings,
   which are valued per building rather than per home.
5. **Current Airbnb data.** The original project used an older Kaggle snapshot; the app now uses
   Inside Airbnb's September 2026 scrape, the same period as the FY2026 assessments.
6. **Monthly rentals separated.** Listings requiring 28+ nights are flagged and left out of the
   calculator, which models nightly Airbnb stays.

### Limitations
- Assessed value is the city's valuation for property tax, not a sale price.
- Occupancy is Inside Airbnb's estimate from reviews and minimum stays, not observed bookings.
- Listed prices are what hosts asked when the data was scraped, not what guests paid.
- {n_unpriced:,} listings had no price when scraped (likely unavailable); they count as
  listings but are left out of price statistics.
- Inside Airbnb no longer publishes zipcodes, so the zipcode mix used to match central
  neighborhoods to home values comes from an earlier Boston listings file.
""")
