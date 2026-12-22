import copy
import json

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

from common import (BLUE, BLUE_RAMP, DATA, HIGHLIGHT, MUTED, SQL, BED_BUCKETS, BED_LABELS,
                    chart_layout, load, parse_sql_file, pct, query, usd)

listings, prop, nb = load()
NAMES = sorted(nb["neighborhood"])
SMALL = 30  # neighborhoods with fewer listings are flagged

# ---- selected neighborhood: the dropdown and map clicks share one value --------
st.session_state.setdefault("nbhd", "Back Bay")


def clicked_neighborhood():
    """The neighborhood clicked on the map in the last interaction, if any.
    Read from the map's widget state before anything is drawn, so the map,
    the dropdown and the details all show the new pick in the same run."""
    try:
        objs = st.session_state["map"]["selection"]["objects"].get("nbhd", [])
    except (KeyError, TypeError, AttributeError):
        return None
    if not objs:
        return None
    obj = objs[0]
    return (obj.get("properties") or obj).get("neighbourhood")


def clicked_dot():
    """The neighborhood whose dot was clicked on the scatter plot, if any."""
    try:
        pts = st.session_state["scatter"]["selection"]["points"]
    except (KeyError, TypeError, AttributeError):
        return None
    return pts[0]["customdata"][0] if pts else None


clicked = clicked_neighborhood()
if clicked in NAMES and clicked != st.session_state.get("last_click"):
    st.session_state["nbhd"] = clicked
st.session_state["last_click"] = clicked
dot = clicked_dot()
if dot in NAMES and dot != st.session_state.get("last_dot"):
    st.session_state["nbhd"] = dot
st.session_state["last_dot"] = dot
selected = st.session_state["nbhd"]

# ---- header and controls --------------------------------------------------------
st.title("Neighborhood Explorer")
st.caption("Inside Airbnb listings (September 2026) and FY2026 property assessments for "
           "25 Boston neighborhoods. Click a neighborhood on the map to see its numbers.")

c1, c2, c3 = st.columns([2, 1, 1])
stat = c2.radio("Statistic", ["Median", "Average"], horizontal=True,
                help="Median = the middle value, so a few extreme listings or mansions don't "
                     "move it. Average = the mean, which outliers can pull up a lot.")
p = "median" if stat == "Median" else "avg"     # column prefix in neighborhood_stats
METRICS = {
    f"{stat} nightly price": (f"{p}_price", usd),
    f"{stat} home value": (f"{p}_home_value", usd),
    f"{stat} value per sq ft": (f"{p}_value_per_sqft", usd),
    f"{stat} condo value": (f"{p}_condo_value", usd),
    "Average review rating (0-5)": ("avg_rating", lambda v: f"{v:.2f}"),
    "Number of listings": ("n_listings", lambda v: f"{v:,.0f}"),
    "Share of entire-home listings": ("pct_entire_home", lambda v: f"{v:.0f}%"),
    "Share of monthly (28+ night) listings": ("pct_monthly_stays", lambda v: f"{v:.0f}%"),
    "Share registered with the city": ("pct_registered", lambda v: f"{v:.0f}%"),
    "Share run by operators (5+ listings)": ("pct_operator_listings", lambda v: f"{v:.0f}%"),
    "Break-even nights (median condo ÷ median nightly price)": ("break_even_nights", lambda v: f"{v:,.0f}"),
}
METRICS = {k: v for k, v in METRICS.items() if v[0] in nb.columns}   # skip data not loaded
metric_label = c1.selectbox("Color neighborhoods by", list(METRICS))
show_dots = c3.toggle("Show individual listings", value=False)
col, fmt = METRICS[metric_label]


@st.cache_data
def boundaries():
    """Neighborhood shapes from Inside Airbnb (data/neighbourhoods.geojson)."""
    with open(DATA / "neighbourhoods.geojson") as f:
        return json.load(f)


m = nb.dropna(subset=[col]).copy()
m["bin"] = pd.qcut(m[col].rank(method="first"), len(BLUE_RAMP), labels=False).values
m["label"] = m[col].map(fmt)
hex_to_rgb = lambda h: [int(h[i:i + 2], 16) for i in (1, 3, 5)]

left, right = st.columns([3, 2], gap="large")

# ---- left: the map -----------------------------------------------------------------
with left:
    shapes = copy.deepcopy(boundaries())
    by_name = m.set_index("neighborhood")
    for feat in shapes["features"]:
        props = feat["properties"]
        name = props["neighbourhood"]
        chosen = name == selected
        if name in by_name.index:
            r = by_name.loc[name]
            small = r["n_listings"] < SMALL
            props.update(
                fill=hex_to_rgb(BLUE_RAMP[int(r["bin"])]) + [95 if small else 215],
                line=[150, 150, 150] if small else [255, 255, 255],
                value=r["label"] + (" (fewer than 30 listings)" if small else ""),
                listings=f"{int(r['n_listings']):,}",
            )
        else:
            n_here = int(nb.set_index("neighborhood")["n_listings"].get(name, 0))
            props.update(fill=[215, 215, 215, 160], line=[255, 255, 255],
                         value="no data", listings=f"{n_here:,}")
    # the selected neighborhood's orange outline, drawn as its own layer on top
    outline = {"type": "FeatureCollection",
               "features": [f for f in shapes["features"]
                            if f["properties"]["neighbourhood"] == selected]}

    layers = [pdk.Layer("GeoJsonLayer", shapes, id="nbhd", pickable=True, stroked=True,
                        filled=True, get_fill_color="properties.fill",
                        get_line_color="properties.line", line_width_min_pixels=1.5,
                        auto_highlight=True, highlight_color=[244, 114, 48, 90]),
              pdk.Layer("GeoJsonLayer", outline, id="selected", pickable=False, stroked=True,
                        filled=False, get_line_color=hex_to_rgb(HIGHLIGHT),
                        line_width_min_pixels=3.5)]
    if show_dots:
        layers.append(pdk.Layer("ScatterplotLayer", listings, id="dots",
                                get_position=["lon", "lat"], get_radius=22,
                                get_fill_color=[60, 60, 60, 110], pickable=False))
    st.pydeck_chart(pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=42.32, longitude=-71.08, zoom=10.6),
        tooltip={"html": f"<b>{{neighbourhood}}</b><br/>{metric_label}: {{value}}<br/>"
                         "Listings: {listings}", "style": {"fontSize": "13px"}},
        map_style=None,
    ), height=500, on_select="rerun", selection_mode="single-object", key="map")

    ranges = m.groupby("bin")[col].agg(["min", "max"])
    swatches = "".join(
        f'<span style="display:inline-flex;align-items:center;margin-right:12px;white-space:nowrap">'
        f'<span style="width:12px;height:12px;border-radius:3px;background:{BLUE_RAMP[b]};'
        f'margin-right:5px;border:1px solid rgba(0,0,0,.1)"></span>{fmt(lo)}–{fmt(hi)}</span>'
        for b, (lo, hi) in ranges.iterrows())
    st.markdown(f'<div style="font-size:0.78rem;line-height:1.9">{swatches}'
                '<span style="display:inline-flex;align-items:center;white-space:nowrap">'
                '<span style="width:12px;height:12px;border-radius:3px;background:#d7d7d7;'
                'margin-right:5px"></span>no data</span></div>', unsafe_allow_html=True)
    st.caption(f"Darker blue = higher. Faded shapes have fewer than {SMALL} listings; the "
               "orange outline marks the selected neighborhood.")

# ---- right: the selected neighborhood -----------------------------------------
with right:
    st.selectbox("Neighborhood", NAMES, key="nbhd",
                 help="Or click a neighborhood on the map.")
    row = nb.set_index("neighborhood").loc[selected]
    city = nb.median(numeric_only=True)
    st.subheader(selected)
    if row["n_listings"] < SMALL:
        st.warning(f"Only {row['n_listings']:.0f} listings here, so these numbers are fragile.")
    if p == "avg" and row["avg_price"] > 1.5 * row["median_price"]:
        st.info(f"The average nightly price ({usd(row['avg_price'])}) is far above the median "
                f"({usd(row['median_price'])}): a few very expensive listings pull it up.")

    def vs_city(c):
        return f"{(row[c] / city[c] - 1) * 100:+.0f}% vs typical"

    a, b = st.columns(2)
    a.metric(f"{stat} nightly price", usd(row[f"{p}_price"]), vs_city(f"{p}_price"),
             delta_color="off", help="Compared with the median of all 25 neighborhoods.")
    b.metric(f"{stat} home value", usd(row[f"{p}_home_value"]), vs_city(f"{p}_home_value"),
             delta_color="off", help="Compared with the median of all 25 neighborhoods.")
    a.metric(f"{stat} value per sq ft", usd(row[f"{p}_value_per_sqft"]))
    b.metric("Avg review rating", f"{row['avg_rating']:.2f} / 5")
    a.metric("Listings", f"{row['n_listings']:,.0f}")
    b.metric("Monthly stays", f"{row['pct_monthly_stays']:.0f}%",
             help="Share of listings that require a stay of 28 nights or more: monthly "
                  "rentals, not nightly Airbnb stays.")
    a.metric("Registered", f"{row['pct_registered']:.0f}%",
             help="Share of listings showing a City of Boston short-term rental "
                  "registration number.")
    b.metric("Est. occupancy", pct(row["median_est_occupancy"]),
             help="Median of Inside Airbnb's estimate of nights booked in the past year, across all "
                  "listings in the neighborhood, including inactive ones.")
    if row["property_match"] == "matched by zipcode":
        st.caption("Home values here are matched by zipcode, because the assessor records "
                   "central Boston addresses only as \"BOSTON\". See About the data.")

# ---- tabs: ranking, size breakdown, table, SQL ------------------------------------
t_rank, t_scatter, t_size, t_table, t_sql = st.tabs(
    ["Ranking", "Compare two measures", "Price vs home value by size", "All neighborhoods", "SQL"])

with t_rank:
    r = m.sort_values(col)
    r["shade"] = np.where(r["neighborhood"] == selected, "selected", "other")
    r["name"] = r["neighborhood"] + np.where(r["n_listings"] < SMALL, " *", "")
    fig = px.bar(r, x=col, y="name", orientation="h", color="shade",
                 color_discrete_map={"selected": HIGHLIGHT, "other": MUTED},
                 custom_data=["label", "n_listings"])
    fig.update_traces(hovertemplate="<b>%{y}</b><br>%{customdata[0]}<br>"
                                    "%{customdata[1]} listings<extra></extra>",
                      marker_line_width=0)
    fig.update_layout(bargap=0.25, yaxis_title=None, xaxis_title=metric_label,
                      yaxis=dict(categoryorder="array", categoryarray=list(r["name"])))
    st.plotly_chart(chart_layout(fig, height=560), width="stretch")
    st.caption(f"{selected} in orange. \\* Fewer than {SMALL} listings: read with caution.")

with t_scatter:
    # label -> (column in neighborhood_stats, how to show it)
    money = ("$", lambda v: f"${v:,.0f}")
    share = ("%", lambda v: f"{v:.0f}%")
    X_OPTS = {
        f"{stat} home value per sq ft": (f"{p}_value_per_sqft", money),
        f"{stat} home value": (f"{p}_home_value", money),
        f"{stat} condo value": (f"{p}_condo_value", money),
    }
    Y_OPTS = {
        f"{stat} nightly price": (f"{p}_price", money),
        f"{stat} nightly price, entire homes": (f"{p}_price_entire_home", money),
        "Median estimated revenue per year": ("median_est_revenue", money),
        "Median estimated occupancy": ("median_est_occupancy", ("%", lambda v: f"{v * 100:.0f}%")),
        "Average review rating (0-5)": ("avg_rating", ("", lambda v: f"{v:.2f}")),
        "Share of monthly (28+ night) listings": ("pct_monthly_stays", share),
    }
    sx, sy = st.columns(2)
    x_label = sx.selectbox("Horizontal axis: what homes are worth", list(X_OPTS), key="sc_x")
    y_label = sy.selectbox("Vertical axis: how listings do", list(Y_OPTS), key="sc_y")
    xc, (_, xfmt) = X_OPTS[x_label]
    yc, (_, yfmt) = Y_OPTS[y_label]

    # correlation and trend line computed in SQL; neighborhoods with fewer than
    # SMALL listings are drawn but left out of the fit
    FIT_SQL = f"""SELECT COUNT(*)                     AS n,
       CORR({yc}, {xc})             AS r,
       REGR_SLOPE({yc}, {xc})       AS slope,
       REGR_INTERCEPT({yc}, {xc})   AS intercept
FROM neighborhood_stats
WHERE n_listings >= {SMALL}
  AND {xc} IS NOT NULL AND {yc} IS NOT NULL"""
    fit = query(FIT_SQL).iloc[0]

    d = nb.dropna(subset=[xc, yc]).copy()
    d["small"] = d["n_listings"] < SMALL
    d["xs"] = d[xc].map(xfmt)
    d["ys"] = d[yc].map(yfmt)

    fig = go.Figure()
    if pd.notna(fit["slope"]):
        x0, x1 = d.loc[~d.small, xc].min(), d.loc[~d.small, xc].max()
        fig.add_trace(go.Scatter(
            x=[x0, x1], y=[fit["intercept"] + fit["slope"] * x0, fit["intercept"] + fit["slope"] * x1],
            mode="lines", line=dict(color="rgba(128,128,128,0.6)", width=2, dash="dash"),
            hoverinfo="skip"))
    for small, part in d.groupby("small"):
        is_sel = part["neighborhood"] == selected
        fig.add_trace(go.Scatter(
            x=part[xc], y=part[yc], mode="markers",
            customdata=part[["neighborhood", "xs", "ys", "n_listings"]].values,
            marker=dict(
                size=part["n_listings"], sizemode="area", sizemin=7,
                sizeref=2.0 * d["n_listings"].max() / 34 ** 2,
                color=np.where(is_sel, HIGHLIGHT, BLUE),
                opacity=0.45 if small else 0.85,
                line=dict(width=np.where(is_sel, 2.5, 1.5),
                          color=np.where(is_sel, HIGHLIGHT, "white"))),
            hovertemplate="<b>%{customdata[0]}</b><br>" + x_label + ": %{customdata[1]}<br>"
                          + y_label + ": %{customdata[2]}<br>%{customdata[3]:,} listings"
                          + ("<br>Fewer than 30 listings" if small else "") + "<extra></extra>"))

    # name the selected neighborhood and the ones furthest along each axis
    to_name = dict.fromkeys([selected, d.loc[d[xc].idxmax(), "neighborhood"],
                             d.loc[d[yc].idxmax(), "neighborhood"],
                             d.loc[d[yc].idxmin(), "neighborhood"]])
    for name in to_name:
        row = d[d["neighborhood"] == name]
        if row.empty:
            continue
        row = row.iloc[0]
        radius = max(7, 34 * (row["n_listings"] / d["n_listings"].max()) ** 0.5) / 2
        fig.add_annotation(x=row[xc], y=row[yc], text=name, showarrow=False,
                           # low dots get their name underneath, away from the trend line
                           yshift=(radius + 10) * (-1 if row[yc] < d[yc].median() else 1),
                           font=dict(size=12, color=HIGHLIGHT if name == selected else None))

    fig.update_layout(xaxis_title=x_label, yaxis_title=y_label, dragmode=False,
                      clickmode="event+select")
    fig.update_xaxes(tickformat="$,.0f" if xfmt is money[1] else None,
                     gridcolor="rgba(128,128,128,0.15)", showgrid=True)
    if yc == "median_est_occupancy":
        fig.update_yaxes(tickformat=".0%")
    elif yfmt is money[1]:
        fig.update_yaxes(tickformat="$,.0f")
    chart_layout(fig, 460).update_xaxes(showgrid=True)
    st.plotly_chart(fig, width="stretch", key="scatter", on_select="rerun",
                    selection_mode="points", config={"displayModeBar": False})

    if pd.notna(fit["r"]):
        r = fit["r"]
        strength = ("strong" if abs(r) >= 0.7 else "moderate" if abs(r) >= 0.4
                    else "weak" if abs(r) >= 0.2 else "little or no")
        direction = "positive" if r > 0 else "negative"
        link = f"a {strength} {direction} link" if strength != "little or no" else "little or no link"
        st.markdown(f"**r = {r:.2f}** across {int(fit['n'])} neighborhoods: {link} between "
                    f"{x_label.lower()} and {y_label.lower()}.")
    st.caption(f"Each dot is a neighborhood, sized by its number of listings; {selected} in "
               f"orange. Click a dot to select it. Faded dots have fewer than {SMALL} listings and "
               "are left out of the dashed trend line and r.")
    with st.expander("SQL for the trend line"):
        st.code(FIT_SQL, language="sql")

with t_size:
    st.caption(f"{selected}: what each size of home earns per night as an Airbnb (left) and what "
               "a home that size is worth (right). The Is It Worth It? calculator turns these "
               "into a return.")
    sub = listings[listings["neighborhood"] == selected]
    l2, r2 = st.columns(2)
    with l2:
        st.markdown(f"**{stat} nightly price by bedrooms** (entire homes)")
        eh = sub[(sub.room_type == "Entire home/apt") & sub.bed_bucket.isin(BED_BUCKETS)
                 & sub.price.notna()]
        bb = (eh.groupby("bed_bucket")["price"]
              .agg(value="median" if p == "median" else "mean", size="size")
              .reindex(BED_BUCKETS).dropna().reset_index())
        bb["label"] = bb["bed_bucket"].map(BED_LABELS)
        if bb.empty:
            st.info("No entire-home listings.")
        else:
            f = px.bar(bb, x="label", y="value", custom_data=["size"],
                       text=bb["value"].map(lambda v: f"${v:,.0f}"))
            f.update_traces(marker_color=BLUE, marker_line_width=0, textposition="outside",
                            cliponaxis=False,
                            hovertemplate=f"%{{x}}<br>{stat} $%{{y:,.0f}}/night<br>"
                                          "%{customdata[0]} listings<extra></extra>")
            f.update_layout(xaxis_title=None, yaxis=dict(visible=False))
            st.plotly_chart(chart_layout(f, 320), width="stretch")
    with r2:
        st.markdown(f"**{stat} home value by bedrooms**")
        # condos and single-family houses are one home each, so they compare with one
        # listing; 2-3 family houses are valued per building and are left out here
        hv = prop[(prop.neighborhood == selected)
                  & prop.home_type.isin(["Condo", "Single-family"])
                  & prop.bed_bucket.isin(BED_BUCKETS) & (prop.n_homes >= 5)].copy()
        hv["label"] = hv["bed_bucket"].map(BED_LABELS)
        hv["value"] = hv[f"{p}_value"]
        if hv.empty:
            st.info("Too few condo or single-family records here.")
        else:
            f = px.bar(hv, x="label", y="value", color="home_type", barmode="group",
                       category_orders={"label": [BED_LABELS[b] for b in BED_BUCKETS],
                                        "home_type": ["Condo", "Single-family"]},
                       color_discrete_map={"Condo": BLUE, "Single-family": "#00b894"},
                       custom_data=["n_homes", "home_type"],
                       text=hv["value"].map(lambda v: f"${v / 1e6:.1f}M" if v >= 1e6
                                            else f"${v / 1e3:,.0f}K"))
            f.update_traces(marker_line_width=0, textposition="outside", cliponaxis=False,
                            textfont_size=11,
                            hovertemplate=f"%{{customdata[1]}}, %{{x}}<br>{stat} $%{{y:,.0f}}"
                                          "<br>%{customdata[0]:,} homes<extra></extra>")
            f.update_layout(xaxis_title=None, yaxis=dict(visible=False), bargap=0.25,
                            legend=dict(orientation="h", y=1.12, x=0, title=None))
            chart_layout(f, 320).update_layout(showlegend=True)
            st.plotly_chart(f, width="stretch")
        st.caption("Condos and single-family houses only, with at least 5 homes per bar. "
                   "Two- and three-family houses are valued per building, so they don't "
                   "compare with a single listing.")

with t_table:
    t = nb.drop(columns=["lat", "lon"]).sort_values("n_listings", ascending=False)
    st.dataframe(t, hide_index=True, width="stretch")

with t_sql:
    block = parse_sql_file(SQL / "app_views.sql")["neighborhood_stats"]
    st.caption(block["description"])
    st.code(block["sql"], language="sql")
