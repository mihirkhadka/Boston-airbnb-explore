import numpy as np
import plotly.express as px
import streamlit as st

from common import BLUE, chart_layout, load

listings, prop, nb = load()
big = nb[nb["n_listings"] >= 30]

st.title("About the data")

st.markdown("""
### Sources
- **Boston Airbnb listings**: [Kaggle](https://www.kaggle.com/datasets/katerynaosadchuk/boston-airbnb-listings),
  {n:,} listings after cleaning.
- **Boston FY2026 Property Assessment**: [City of Boston open data](https://data.boston.gov/dataset/property-assessment),
  condos and 1–3 family homes only.

The app started as a CS689 data warehouse project (Python ETL → PostgreSQL star schema → Tableau).
The data prep for this app (`etl/build_data.py`) fixes issues found while reviewing that project.
""".format(n=len(listings)))

st.markdown("### What I found")
r_sqft = big["median_value_per_sqft"].corr(big["median_price"])
r_val = big["median_home_value"].corr(big["median_price"])
r_rev = big["median_home_value"].corr(big["avg_rating"])
c = st.columns(3)
c[0].metric("Value per sq ft vs nightly price", f"r = {r_sqft:.2f}")
c[1].metric("Total home value vs nightly price", f"r = {r_val:.2f}")
c[2].metric("Home value vs review rating", f"r = {r_rev:.2f}")
st.markdown(f"""
- **Location, not house size, drives Airbnb prices.** Value per square foot tracks nightly price
  much more closely (r = {r_sqft:.2f}) than total home value does (r = {r_val:.2f}). Total value is
  pushed up in places like Dorchester and West Roxbury by larger houses and multi-family homes.
- **Pricier neighborhoods don't get better reviews.** The correlation is {r_rev:.2f}: guests
  tend to rate listings in expensive areas lower.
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

st.markdown("""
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
3. **Medians first.** Both datasets have extreme outliers (several boutique hotel listings are priced at $10,000/night).
4. **Parking spaces and land are excluded** from home values, and so are whole apartment buildings,
   which are valued per building rather than per home.
5. **Missing cleaning fees stay missing** instead of being filled with a citywide median.

### Limitations
- The Airbnb snapshot and the FY2026 assessments are from different years.
- Assessed value is the city's valuation for property tax, not a sale price.
- Occupancy is estimated from review activity, not observed bookings.
""")
