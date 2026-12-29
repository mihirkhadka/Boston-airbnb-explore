import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from common import (BLUE, HIGHLIGHT, BED_BUCKETS, BED_LABELS, chart_layout, load, pct,
                    predict_prices, price_model, property_group, show_sql, usd)

listings, prop, nb = load()
MODEL = price_model()   # None when the model files aren't uploaded: medians are used instead
AVG_STAY = 3          # nights per booking, same assumption as the occupancy estimate
HOST_FEE = 0.03       # Airbnb's standard host service fee
MIN_LISTINGS = 5      # below this, fall back to all bedroom counts

st.title("Is It Worth It?")
st.caption("Estimate what a home in a Boston neighborhood could earn as a full-time Airbnb, "
           "using real listing prices and assessed home values. Every default comes from the "
           "data and can be changed.")


def occupancy_default(use):
    """Median estimated occupancy of *active* listings (12+ reviews in the past year).
    A full-time rental should be compared with listings that are actually booked,
    not ones that sit mostly idle."""
    active = use[use["number_of_reviews_ltm"] >= 12]
    pool = active if len(active) >= 3 else use
    occ = pool["est_occupancy"].median()
    return 0.25 if pd.isna(occ) else float(occ)


@st.cache_data
def model_prices(home_type, beds, baths, guests):
    """The price model's nightly price for this home in every neighborhood, as an
    entire home with typical reviews and minimum stay. {neighborhood: price}"""
    rows = pd.DataFrame({
        "neighborhood": nb["neighborhood"], "lat": nb["lat"], "lon": nb["lon"],
        "nbhd_value_per_sqft": nb["median_value_per_sqft"],
        "room_type": "Entire home/apt", "property_group": property_group(home_type),
        "bedrooms": 4 if beds == "4+" else int(beds),
        "bathrooms": baths, "accommodates": guests})
    return dict(zip(nb["neighborhood"], predict_prices(rows)))


def defaults(nbhd, home_type, beds, baths=None, guests=None):
    """Data-driven starting values for one neighborhood / home type / bedroom count.
    With the price model loaded, the nightly price comes from the model; the median
    of similar listings is kept for comparison."""
    # nightly Airbnb market only: entire homes, under 28-night minimum, with a price
    market = listings[(listings.room_type == "Entire home/apt")
                      & (listings.is_short_term == True) & listings.price.notna()]
    eh = market[market.neighborhood == nbhd]
    match = eh[eh.bed_bucket == beds]
    fallback = len(match) < MIN_LISTINGS
    if fallback:
        # Too few same-size listings here. Comparing all sizes with a home of one size
        # would mismatch them, so use the citywide price for this bedroom count, scaled
        # by the neighborhood's size-adjusted price level: the median of each listing's
        # price divided by the citywide median for its own bedroom count.
        city_by_beds = market.groupby("bed_bucket")["price"].median()
        if eh.empty or beds not in city_by_beds:
            return None
        level = (eh["price"] / eh["bed_bucket"].map(city_by_beds)).median()
        price = city_by_beds[beds] * level
        occupancy = occupancy_default(eh)
        n_used = len(eh)
    else:
        price = match["price"].median()
        occupancy = occupancy_default(match)
        n_used = len(match)
    p = prop[(prop.neighborhood == nbhd) & (prop.home_type == home_type)]
    pb = p[p.bed_bucket == beds]
    pv = (pb if len(pb) and pb["n_homes"].iloc[0] >= MIN_LISTINGS else p[p.bed_bucket == "all"])
    if pv.empty:
        return None
    median_price = float(price)
    model_price = None
    if MODEL is not None and baths is not None:
        model_price = float(model_prices(home_type, beds, baths, guests)[nbhd])
    return {
        "price": model_price if model_price is not None else median_price,
        "median_price": median_price, "model_price": model_price,
        "occupancy": occupancy,
        "cleaning": 0.0,   # Inside Airbnb no longer publishes cleaning fees
        "value": float(pv["median_value"].iloc[0]),
        "tax": float(pv["median_annual_tax"].iloc[0]),
        "n_listings": n_used, "fallback": fallback,
        "value_fallback": pv["bed_bucket"].iloc[0] == "all" and beds != "all",
    }


def economics(d, other_monthly, maint_pct, mgmt_pct):
    nights = d["occupancy"] * 365
    revenue = nights * d["price"] + nights / AVG_STAY * d["cleaning"]
    costs = (revenue * (HOST_FEE + maint_pct + mgmt_pct)
             + nights / AVG_STAY * d["cleaning"]          # cleaning fee pays the cleaner
             + d["tax"] + other_monthly * 12)
    noi = revenue - costs
    return {"nights": nights, "revenue": revenue, "costs": costs, "noi": noi,
            "cap_rate": noi / d["value"], "breakeven_nights": d["value"] / d["price"]}


# ---- inputs --------------------------------------------------------------
c = st.columns(5 if MODEL else 3)
nbhd = c[0].selectbox("Neighborhood", sorted(nb["neighborhood"]),
                      index=sorted(nb["neighborhood"]).index("South End"))
home_type = c[1].selectbox("Home type", ["Condo", "Single-family", "Two-family", "Three-family"])
beds = c[2].selectbox("Bedrooms", BED_BUCKETS, index=1, format_func=BED_LABELS.get)
baths = guests = None
if MODEL:
    # start at the typical bathrooms and guests for this bedroom count
    typ = MODEL["scores"]["typical_inputs"]["by_bedrooms"][beds.rstrip("+")]
    baths = c[3].selectbox("Bathrooms", [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
                           index=[1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0].index(min(typ["bathrooms"], 4.0)),
                           format_func=lambda b: f"{b:g}", key=f"baths|{beds}",
                           help="Used by the price model. Starts at the typical count for this size.")
    guests = c[4].number_input("Sleeps (guests)", 1, 16, int(typ["accommodates"]), key=f"guests|{beds}",
                               help="Used by the price model. Starts at the typical count for this size.")

d0 = defaults(nbhd, home_type, beds, baths, guests)
if d0 is None:
    st.error("Not enough data for that combination. Try another home type or neighborhood.")
    st.stop()

key = f"{nbhd}|{home_type}|{beds}|{baths}|{guests}"   # new selection -> inputs reset to its defaults

if d0["model_price"] is not None:
    acc = MODEL["scores"]
    mae = next(r["mae"] for r in acc["results"] if r["method"] == acc["best_model"])
    with st.container(border=True):
        m1, m2 = st.columns(2)
        m1.metric("Suggested nightly price (price model)", usd(d0["model_price"]),
                  f"typically within about {usd(mae)}", delta_color="off", delta_arrow="off",
                  help="Predicted from bedrooms, bathrooms, guests, home type and location, using "
                       "a model trained on short-term Boston listings. See the Price model page.")
        m2.metric("Median of similar listings (old method)", usd(d0["median_price"]),
                  (f"estimated, few {BED_LABELS[beds].lower()} listings here" if d0["fallback"]
                   else f"based on {d0['n_listings']} {BED_LABELS[beds].lower()} entire-home listings"),
                  delta_color="off", delta_arrow="off")
        st.caption("The suggested price is used below unless you change it. The model covers "
                   "short-term stays (under 28 nights) for an entire home.")
st.markdown("#### Your assumptions")
a = st.columns(4)
d = dict(d0)
d["value"] = a[0].number_input("Home price ($)", min_value=50_000, step=25_000,
                               value=int(round(d0["value"], -3)), key="v" + key,
                               help="Default: median FY2026 assessed value for this home type.")
d["price"] = a[1].number_input("Nightly price ($)", min_value=20, step=5,
                               value=int(round(d0["price"])), key="p" + key,
                               help=("Default: the price model's suggestion (shown above)."
                                     if d0["model_price"] is not None else
                                     "Default: estimated from the citywide price for this size (see note below)."
                                     if d0["fallback"] else
                                     f"Default: median of {d0['n_listings']} short-term "
                                     f"{BED_LABELS[beds].lower()} entire-home listings."))
d["occupancy"] = a[2].slider("Occupancy (% of nights booked)", 5, 90, int(round(d0["occupancy"] * 100)),
                             step=1, format="%d%%", key="o" + key,
                             help="Share of nights booked. Default: median estimate for active listings "
                                  "(at least one review a month) of this type.")
target = a[3].slider("Target return (cap rate)", 2.0, 10.0, 5.0, step=0.5, format="%.1f%%",
                     help="The yearly return you'd want, as a share of the home price.")

with st.expander("Costs"):
    e = st.columns(4)
    d["cleaning"] = e[0].number_input("Cleaning fee per stay ($)", min_value=0,
                                      value=int(round(d0["cleaning"])), key="c" + key,
                                      help="Charged to guests and paid to the cleaner, so it nets to zero. "
                                           "Inside Airbnb no longer publishes cleaning fees, so this starts at $0.")
    d["tax"] = e[1].number_input("Property tax per year ($)", min_value=0, step=100,
                                 value=int(round(d0["tax"], -2)), key="t" + key,
                                 help="Default: median FY2026 gross tax for this home type. "
                                      "Non-owner-occupied rates may be higher.")
    other = e[2].number_input("Insurance, HOA, utilities ($/month)", min_value=0,
                              value=600, step=50)
    maint = e[3].slider("Maintenance & supplies (% of revenue)", 0, 25, 8, format="%d%%") / 100
    mgmt = st.slider("Property management (% of revenue)", 0, 30, 0, format="%d%%",
                     help="Often 15-25% if you hire a manager. 0% means you manage it yourself.") / 100

d["occupancy"] /= 100
target /= 100
res = economics(d, other, maint, mgmt)

notes = []
if d0["fallback"] and d0["model_price"] is not None:
    notes.append(f"Fewer than {MIN_LISTINGS} short-term {BED_LABELS[beds].lower()} listings here, so "
                 "occupancy uses all its short-term entire homes. The model's price still accounts "
                 "for size, using similar homes across the city.")
elif d0["fallback"]:
    notes.append(f"Fewer than {MIN_LISTINGS} short-term {BED_LABELS[beds].lower()} listings here. "
                 f"Price is the citywide median for {BED_LABELS[beds].lower()} listings, adjusted for how "
                 "this neighborhood's listings compare with same-size listings citywide; occupancy "
                 "uses all its short-term entire homes.")
if d0["value_fallback"]:
    notes.append(f"Too few {BED_LABELS[beds].lower()} {home_type.lower()} records, "
                 f"so home price uses all {home_type.lower()}s in the neighborhood.")
for n in notes:
    st.info(n)

# ---- results --------------------------------------------------------------
st.markdown("#### Estimated results")
k = st.columns(4)
k[0].metric("Gross revenue / year", usd(res["revenue"]), f"{res['nights']:.0f} booked nights",
            delta_color="off", delta_arrow="off")
k[1].metric("Net operating income / year", usd(res["noi"]))
k[2].metric("Cap rate", pct(res["cap_rate"], 1),
            f"{(res['cap_rate'] - target) * 100:+.1f} pts vs your target",
            delta_color="normal")
k[3].metric("Nights to earn the home price", f"{res['breakeven_nights']:,.0f}",
            f"≈ {res['breakeven_nights'] / max(res['nights'], 1):,.0f} years at this occupancy",
            delta_color="off", delta_arrow="off")

if res["noi"] <= 0:
    st.error("At these assumptions the costs exceed the revenue.")
elif res["cap_rate"] >= target:
    st.success(f"At these assumptions, {nbhd} clears your {target:.1%} target.")
else:
    need = None
    for occ in np.arange(0.05, 0.91, 0.01):
        if economics({**d, "occupancy": occ}, other, maint, mgmt)["cap_rate"] >= target:
            need = occ
            break
    msg = f"Below your {target:.1%} target."
    msg += (f" You'd need about {need:.0%} occupancy to reach it." if need
            else " Even 90% occupancy wouldn't reach it.")
    st.warning(msg)

left, right = st.columns(2)

# cap rate vs occupancy
with left:
    st.markdown("**How occupancy changes the return**")
    occs = np.arange(0.05, 0.91, 0.01)
    caps = [economics({**d, "occupancy": o}, other, maint, mgmt)["cap_rate"] for o in occs]
    f = go.Figure()
    f.add_trace(go.Scatter(x=occs, y=caps, mode="lines", line=dict(color=BLUE, width=2),
                           hovertemplate="Occupancy %{x:.0%}<br>Cap rate %{y:.1%}<extra></extra>"))
    f.add_hline(y=target, line_dash="dot", line_color="gray",
                annotation_text=f"target {target:.1%}", annotation_position="top left")
    f.add_trace(go.Scatter(x=[d["occupancy"]], y=[res["cap_rate"]], mode="markers",
                           marker=dict(size=11, color=HIGHLIGHT, line=dict(color="white", width=2)),
                           hovertemplate="Your assumption<br>%{x:.0%} → %{y:.1%}<extra></extra>"))
    f.update_layout(xaxis_title="Occupancy", yaxis_title="Cap rate",
                    xaxis_tickformat=".0%", yaxis_tickformat=".0%", hovermode="closest")
    st.plotly_chart(chart_layout(f, 340), width="stretch")

# same assumptions across every neighborhood
with right:
    st.markdown(f"**Every neighborhood, same costs** ({BED_LABELS[beds].lower()} {home_type.lower()})")
    rows = []
    for n in nb["neighborhood"]:
        dn = defaults(n, home_type, beds, baths, guests)
        if dn is None:
            continue
        star = dn["fallback"] and dn["model_price"] is None
        rows.append({"neighborhood": n + (" *" if star else ""),
                     "cap_rate": economics(dn, other, maint, mgmt)["cap_rate"],
                     "price": dn["price"], "value": dn["value"], "occ": dn["occupancy"]})
    comp = pd.DataFrame(rows).sort_values("cap_rate")
    colors = [HIGHLIGHT if n.rstrip(" *") == nbhd else BLUE for n in comp["neighborhood"]]
    f = go.Figure(go.Bar(x=comp["cap_rate"], y=comp["neighborhood"], orientation="h",
                         marker_color=colors, marker_line_width=0,
                         customdata=np.stack([comp["price"], comp["value"], comp["occ"]], axis=1),
                         hovertemplate="<b>%{y}</b><br>Cap rate %{x:.1%}<br>"
                                       "$%{customdata[0]:,.0f}/night · %{customdata[2]:.0%} occupancy<br>"
                                       "Home $%{customdata[1]:,.0f}<extra></extra>"))
    f.add_vline(x=target, line_dash="dot", line_color="gray")
    f.update_layout(xaxis_tickformat=".0%", xaxis_title="Cap rate", yaxis_title=None, bargap=0.25)
    st.plotly_chart(chart_layout(f, 620), width="stretch")
    if MODEL:
        st.caption("Each neighborhood uses the model's price for this same home, plus its own "
                   "occupancy and home value. Dotted line = your target.")
    else:
        st.caption("Each neighborhood uses its own median price, occupancy and home value. "
                   "Dotted line = your target. \\* Too few same-size listings, so the price is "
                   "estimated from the citywide price for this size.")

with st.expander("How this is calculated"):
    st.markdown(f"""
- **Booked nights** = occupancy × 365. **Stays** = booked nights ÷ {AVG_STAY}.
- **Revenue** = booked nights × nightly price + stays × cleaning fee.
- **Costs** = Airbnb host fee ({HOST_FEE:.0%}) + maintenance and management (% of revenue)
  + cleaning (one fee per stay) + property tax + monthly costs × 12.
- **Cap rate** = (revenue − costs) ÷ home price. It ignores mortgage interest, so it's the
  return on an all-cash purchase.
- **Default nightly price** comes from the price model when it's loaded: a gradient boosting
  model trained on short-term Boston listings (see the Price model page). The median of similar
  listings is shown beside it.
- **Default occupancy** (and the median price) come from active short-term listings: entire homes with a
  minimum stay under 28 nights and at least 12 reviews in the past year. Occupancy is Inside
  Airbnb's estimate of nights booked in the past 365 days, which is based on reviews, minimum
  stays and a 70% cap.
""")

show_sql("property_summary", "View the SQL behind the home prices and taxes")

st.caption("This is an estimate for exploring the data, not financial advice. Listing prices come "
           "from Inside Airbnb's September 2026 data. Boston restricts short-term rentals "
           "(registration is required and most non-owner-occupied units are not allowed), so check "
           "the city's rules before acting on any of this.")
