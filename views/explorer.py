import numpy as np
import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

from common import (BLUE, BLUE_RAMP, HIGHLIGHT, MUTED, BED_BUCKETS, BED_LABELS,
                    chart_layout, load, pct, show_sql, usd)

listings, prop, nb = load()

METRICS = {
    "Median nightly price": ("median_price", usd),
    "Median home value": ("median_home_value", usd),
    "Median value per sq ft": ("median_value_per_sqft", usd),
    "Median condo value": ("median_condo_value", usd),
    "Average review rating": ("avg_rating", lambda v: f"{v:.1f}"),
    "Number of listings": ("n_listings", lambda v: f"{v:,.0f}"),
    "Share of entire-home listings": ("pct_entire_home", lambda v: f"{v:.0f}%"),
    "Break-even nights (condo ÷ nightly price)": ("break_even_nights", lambda v: f"{v:,.0f}"),
}
SMALL = 30  # neighborhoods with fewer listings are flagged

st.title("Boston Neighborhood Explorer")
st.caption("Airbnb listings and FY2026 property assessments for 25 Boston neighborhoods. "
           "Bubble size = number of listings.")

c1, c2 = st.columns([2, 1])
metric_label = c1.selectbox("Color neighborhoods by", list(METRICS))
show_dots = c2.toggle("Show individual listings", value=False)
col, fmt = METRICS[metric_label]

# ---- map ---------------------------------------------------------------
m = nb.dropna(subset=[col]).copy()
bins = pd.qcut(m[col].rank(method="first"), len(BLUE_RAMP), labels=False)
hex_to_rgb = lambda h: [int(h[i:i + 2], 16) for i in (1, 3, 5)]
m["color"] = [hex_to_rgb(BLUE_RAMP[b]) + [215] for b in bins]
m["radius"] = 120 + np.sqrt(m["n_listings"]) * 32
m["label"] = m[col].map(fmt)

layers = []
if show_dots:
    layers.append(pdk.Layer("ScatterplotLayer", listings, get_position=["lon", "lat"],
                            get_radius=22, get_fill_color=[110, 110, 110, 90], pickable=False))
layers.append(pdk.Layer("ScatterplotLayer", m, get_position=["lon", "lat"], get_radius="radius",
                        get_fill_color="color", get_line_color=[255, 255, 255],
                        line_width_min_pixels=2, stroked=True, pickable=True))
st.pydeck_chart(pdk.Deck(
    layers=layers,
    initial_view_state=pdk.ViewState(latitude=42.325, longitude=-71.083, zoom=11.2),
    tooltip={"html": f"<b>{{neighborhood}}</b><br/>{metric_label}: {{label}}<br/>"
                     "Listings: {n_listings}", "style": {"fontSize": "13px"}},
    map_style=None,
), height=480)
st.caption("Darker blue = higher value. Seven equal-count steps, so each shade covers "
           "about the same number of neighborhoods.")

# ---- ranking -----------------------------------------------------------
st.subheader(f"Ranking: {metric_label.lower()}")
selected = st.selectbox("Highlight a neighborhood", sorted(nb["neighborhood"]),
                        index=sorted(nb["neighborhood"]).index("Back Bay"))
r = m.sort_values(col)
r["shade"] = np.where(r["neighborhood"] == selected, "selected", "other")
r["note"] = np.where(r["n_listings"] < SMALL, " *", "")
r["name"] = r["neighborhood"] + r["note"]
fig = px.bar(r, x=col, y="name", orientation="h", color="shade",
             color_discrete_map={"selected": HIGHLIGHT, "other": BLUE},
             custom_data=["label", "n_listings"])
fig.update_traces(hovertemplate="<b>%{y}</b><br>%{customdata[0]}<br>"
                                "%{customdata[1]} listings<extra></extra>",
                  marker_line_width=0)
fig.update_layout(bargap=0.25, yaxis_title=None, xaxis_title=metric_label,
                  yaxis=dict(categoryorder="array", categoryarray=list(r["name"])))
st.plotly_chart(chart_layout(fig, height=620), width="stretch")
st.caption(f"\\* Fewer than {SMALL} listings. Read with caution.")

# ---- neighborhood detail -----------------------------------------------
st.subheader(selected)
row = nb.set_index("neighborhood").loc[selected]
city = nb.median(numeric_only=True)
if row["n_listings"] < SMALL:
    st.warning(f"Only {row['n_listings']:.0f} listings here, so these numbers are fragile.")

k = st.columns(4)
k[0].metric("Median nightly price", usd(row["median_price"]),
            f"{(row['median_price'] / city['median_price'] - 1) * 100:+.0f}% vs typical neighborhood",
            delta_color="off")
k[1].metric("Median home value", usd(row["median_home_value"]),
            f"{(row['median_home_value'] / city['median_home_value'] - 1) * 100:+.0f}% vs typical neighborhood",
            delta_color="off")
k[2].metric("Value per sq ft", usd(row["median_value_per_sqft"]))
k[3].metric("Avg review rating", f"{row['avg_rating']:.1f} / 100")
k = st.columns(4)
k[0].metric("Listings", f"{row['n_listings']:,.0f}")
k[1].metric("Entire-home share", f"{row['pct_entire_home']:.0f}%")
k[2].metric("Median cleaning fee", usd(row["median_cleaning_fee"]))
k[3].metric("Est. occupancy (median)", pct(row["median_est_occupancy"]),
            help="Estimated from reviews per month (see About the data).")

left, right = st.columns(2)
sub = listings[listings["neighborhood"] == selected]
with left:
    st.markdown("**Median nightly price by bedrooms** (entire homes)")
    eh = sub[(sub.room_type == "Entire home/apt") & sub.bed_bucket.isin(BED_BUCKETS)]
    b = (eh.groupby("bed_bucket")["price"].agg(["median", "size"])
         .reindex(BED_BUCKETS).dropna().reset_index())
    b["label"] = b["bed_bucket"].map(BED_LABELS)
    if b.empty:
        st.info("No entire-home listings.")
    else:
        f = px.bar(b, x="label", y="median", custom_data=["size"])
        f.update_traces(marker_color=BLUE, marker_line_width=0,
                        hovertemplate="%{x}<br>Median $%{y:,.0f}<br>%{customdata[0]} listings<extra></extra>")
        f.update_layout(xaxis_title=None, yaxis_title="Median price ($/night)")
        st.plotly_chart(chart_layout(f, 300), width="stretch")
with right:
    st.markdown("**Median condo value by bedrooms**")
    pc = prop[(prop.neighborhood == selected) & (prop.home_type == "Condo")
              & prop.bed_bucket.isin(BED_BUCKETS)].copy()
    pc["label"] = pc["bed_bucket"].map(BED_LABELS)
    if pc.empty:
        st.info("No condo records matched.")
    else:
        f = px.bar(pc, x="label", y="median_value", custom_data=["n_homes"])
        f.update_traces(marker_color=BLUE, marker_line_width=0,
                        hovertemplate="%{x}<br>Median $%{y:,.0f}<extra></extra>")
        f.update_layout(xaxis_title=None, yaxis_title="Median value ($)")
        st.plotly_chart(chart_layout(f, 300), width="stretch")

if row["property_match"] == "matched by zipcode":
    st.caption("Home values for this neighborhood are matched by zipcode, because the assessor "
               "records central Boston addresses only as \"BOSTON\". See About the data.")

show_sql("neighborhood_stats", "View the SQL that builds these neighborhood numbers")

with st.expander("Table view: all neighborhoods"):
    t = nb.drop(columns=["lat", "lon"]).sort_values("n_listings", ascending=False)
    st.dataframe(t, hide_index=True, width="stretch")
