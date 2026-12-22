import streamlit as st

from common import LINKS, ROOT, SQL, parse_sql_file, query

questions = parse_sql_file(SQL / "business_questions.sql")

# ---- headline numbers, all from SQL ---------------------------------------
# The host figures need the Hosts feature's data (host columns in listings.csv).
# Without it, the page shows other figures instead, so it works either way.
cols = set(query("DESCRIBE listings_v")["column_name"])
HAS_HOSTS = "host_listings" in cols and (ROOT / "views" / "hosts.py").exists()
operator_sql = ("100 * AVG(CASE WHEN host_listings >= 5 THEN 1 ELSE 0 END)" if HAS_HOSTS
                else "NULL")
kpi = query(f"""
    SELECT COUNT(*)                                              AS listings,
           COUNT(DISTINCT neighborhood)                          AS neighborhoods,
           MEDIAN(price)                                         AS median_price,
           100 * AVG(CASE WHEN is_short_term THEN 0
                          WHEN NOT is_short_term THEN 1 END)    AS pct_monthly,
           {operator_sql}                                        AS pct_operator
    FROM listings_v""").iloc[0]
rel = query(questions["q2"]["sql"]).set_index("relationship")
r_sqft = rel.loc["Value per sq ft vs nightly price", "r"]
r_val = rel.loc["Home value vs nightly price", "r"]
yields = query(questions["q6"]["sql"])
best = yields.iloc[0]

# ---- hero ---------------------------------------------------------------------
st.title("Boston Airbnb & Property Explorer")
st.markdown(
    f"How Boston's Airbnb market lines up with its housing market: **{kpi['listings']:,.0f} "
    f"Airbnb listings** and the city's property assessments, compared across "
    f"**{kpi['neighborhoods']:.0f} neighborhoods**.")

k = st.columns(4)
cards = [
    ("Median nightly price", f"${kpi['median_price']:,.0f}", "September 2026 listings"),
    ("Monthly rentals", f"{kpi['pct_monthly']:.0f}%", "of listings need 28+ nights"),
    ("Run by operators", f"{kpi['pct_operator']:.0f}%", "of listings, hosts with 5+")
    if HAS_HOSTS else
    ("Neighborhoods", f"{kpi['neighborhoods']:.0f}", "compared on the map"),
    ("Top gross yield", f"{best['gross_yield_pct']:.1f}%", f"{best['neighborhood']}, before costs"),
]
for col, (label, value, note) in zip(k, cards):
    with col.container(border=True):
        st.metric(label, value)
        st.caption(note)

# ---- pages ------------------------------------------------------------------------
st.subheader("Explore")
PAGES = [
    ("views/explorer.py", "Neighborhood Explorer", "🗺️",
     "Compare neighborhoods on a map: prices, values, ratings."),
    ("views/calculator.py", "Is It Worth It?", "🧮",
     "Estimate what a home would earn as an Airbnb."),
    ("views/sql_explorer.py", "SQL Explorer", "🗄️",
     "Run the SQL behind every number, or your own."),
]
if HAS_HOSTS:
    PAGES.insert(2, ("views/hosts.py", "Who Runs the Listings", "🏢",
                     "Single hosts vs operators: who controls the supply."))
row1, row2 = st.columns(2), st.columns(2)
for col, (path, title, icon, blurb) in zip([*row1, *row2], PAGES):
    with col.container(border=True):
        st.page_link(path, label=f"**{title}**", icon=icon)
        st.caption(blurb)

# ---- findings ----------------------------------------------------------------------
st.subheader("What the data shows")
st.markdown(f"""
1. **Location drives price more than house size.** Value per square foot tracks nightly price
   (r = {r_sqft:.2f}) more closely than total home value does (r = {r_val:.2f}).
2. **Many "Airbnbs" are really monthly rentals.** {kpi['pct_monthly']:.0f}% of listings require
   stays of 28 nights or more.
""" + (f"""3. **A few accounts run most of the supply.** Hosts with 5+ listings run
   {kpi['pct_operator']:.0f}% of listings, and their listings are less often registered.
""" if HAS_HOSTS else f"""3. **The best returns are outside the priciest areas.** The top gross yield is in
   {best['neighborhood']} ({best['gross_yield_pct']:.1f}% before costs), not Back Bay or Downtown.
"""))

# ---- about --------------------------------------------------------------------------
with st.container(border=True):
    st.markdown("**About this project**")
    st.markdown(
        "Built by **Mihir Khadka**. It started as a data warehouse course project "
        "(Python ETL, a PostgreSQL star schema with slowly changing dimensions, and Tableau) "
        "and was rebuilt as this app: Python cleans the data, and every number is computed "
        "in SQL (DuckDB). See **About the data** for sources, methods and limits.")
    links = [(name, url) for name, url in LINKS.items() if url]
    if links:
        lc = st.columns(len(links) + 2)
        for col, (name, url) in zip(lc, links):
            col.link_button(name, url)
