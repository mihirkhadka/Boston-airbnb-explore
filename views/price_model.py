import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from common import BLUE, MUTED, chart_layout, price_model, usd

st.title("Price model")
st.caption("A machine learning model that predicts the nightly price of a short-term Boston "
           "listing from its size, type and location. It powers the suggested price on the "
           "Is It Worth It? page.")

MODEL = price_model()
if MODEL is None:
    st.info("The model files aren't loaded. Upload the models/ folder and add scikit-learn to "
            "requirements.txt, then reboot the app.")
    st.stop()

S = MODEL["scores"]
res = pd.DataFrame(S["results"])
best = res[res["method"] == S["best_model"]].iloc[0]
old = res[res["method"] == "Neighborhood + bedrooms median"].iloc[0]
OLD_COLOR = "#9c9c9c"   # the old method is the quiet comparison, the model is the blue series

# ---- headline ---------------------------------------------------------------------
st.markdown(
    f"On {S['n_test']} listings it never saw in training, the model's typical error is "
    f"**{usd(best['mae'])} a night**, against **{usd(old['mae'])}** for the old method "
    f"(the median price for the same neighborhood and bedrooms). "
    f"That's {1 - best['mae'] / old['mae']:.0%} smaller.")

k = st.columns(4)
cards = [
    ("Typical error (MAE)", usd(best["mae"]), f"was {usd(old['mae'])}"),
    ("Within ±20% of the real price", f"{best['within_20']:.0f}%", f"was {old['within_20']:.0f}%"),
    ("Typical error (%)", f"{best['mape']:.0f}%", f"was {old['mape']:.0f}%"),
    ("R² (price differences explained)", f"{best['r2']:.2f}", f"was {old['r2']:.2f}"),
]
for col, (label, value, note) in zip(k, cards):
    with col.container(border=True):
        st.metric(label, value)
        st.caption(note)

# ---- comparison table ---------------------------------------------------------------
st.markdown("#### Five methods, same test listings")
table = res.assign(
    Method=lambda d: d["method"] + np.where(d["method"] == S["best_model"], " (used in the app)", ""),
    Type=lambda d: d["kind"].str.capitalize(),
    MAE=lambda d: d["mae"].map(lambda v: f"${v:,.0f}"),
    MAPE=lambda d: d["mape"].map(lambda v: f"{v:.0f}%"),
    Within=lambda d: d["within_20"].map(lambda v: f"{v:.0f}%"),
    R2=lambda d: d["r2"].map(lambda v: f"{v:.2f}"),
    CV=lambda d: d["cv_mae"].map(lambda v: "" if pd.isna(v) else f"${v:,.0f}"),
)[["Method", "Type", "MAE", "MAPE", "Within", "R2", "CV"]].rename(columns={
    "MAE": "Typical error ($)", "MAPE": "Typical error (%)", "Within": "Within ±20%",
    "R2": "R²", "CV": "5-fold CV error ($)"})
st.dataframe(table, hide_index=True, width="stretch")
rf = res[res["method"] == "Random forest"].iloc[0]
st.caption(
    f"Baselines need no training. The random forest scored slightly better ({usd(rf['mae'])} vs "
    f"{usd(best['mae'])}), but its saved file is about 20 MB against under 1 MB for gradient "
    "boosting, so the app uses gradient boosting. The cross-validation column is the same error "
    "measured within the training listings, as a check that the test split wasn't lucky.")

# ---- charts ---------------------------------------------------------------------------
pred = pd.DataFrame(S["test_predictions"])
left, right = st.columns(2, gap="large")

with left:
    st.markdown("**Predicted vs actual price** (test listings)")
    hi = float(np.ceil(max(pred["price"].max(), pred["pred"].max()) / 100) * 100)
    f = go.Figure()
    f.add_trace(go.Scatter(x=[0, hi], y=[0, hi], mode="lines", hoverinfo="skip",
                           line=dict(color="rgba(128,128,128,0.6)", width=1.5, dash="dash")))
    f.add_trace(go.Scatter(
        x=pred["price"], y=pred["pred"], mode="markers",
        marker=dict(size=7, color=BLUE, opacity=0.55, line=dict(width=0.5, color="white")),
        customdata=pred[["neighborhood", "bed_bucket"]].values,
        hovertemplate="%{customdata[0]}, %{customdata[1]} bedrooms<br>"
                      "Actual $%{x:,.0f} · predicted $%{y:,.0f}<extra></extra>"))
    f.update_layout(xaxis_title="Actual nightly price", yaxis_title="Predicted nightly price",
                    xaxis=dict(tickformat="$,.0f", range=[0, hi]),
                    yaxis=dict(tickformat="$,.0f", range=[0, hi]))
    chart_layout(f, 420).update_xaxes(showgrid=True, gridcolor="rgba(128,128,128,0.15)")
    st.plotly_chart(f, width="stretch", config={"displayModeBar": False})
    st.caption("Dots on the dashed line are perfect predictions. The model pulls toward the "
               "middle: listings under $150 are usually predicted a little high, and listings "
               "over $500 about 20% low.")

with right:
    st.markdown("**Where the model is more and less accurate**")
    view = st.radio("Break down by", ["Neighborhood", "Bedrooms", "Price range"],
                    horizontal=True, label_visibility="collapsed")
    key = {"Neighborhood": "by_neighborhood", "Bedrooms": "by_bedrooms",
           "Price range": "by_price_band"}[view]
    g = pd.DataFrame(S[key])
    if view == "Neighborhood":
        g = g[g["n"] >= 8].sort_values("mae")
        note = "Neighborhoods with at least 8 test listings."
    elif view == "Bedrooms":
        order = ["Studio", "1", "2", "3", "4+"]
        g = g[g["group"].isin(order)].set_index("group").loc[order].reset_index()
        g["group"] = g["group"].replace({"1": "1 bedroom", "2": "2 bedrooms", "3": "3 bedrooms",
                                         "4+": "4+ bedrooms"})
        g = g.iloc[::-1]
        note = ""
    else:
        g = g.iloc[::-1]
        note = ""
    f = go.Figure()
    for col, name, color in [("base_mae", "Old method", OLD_COLOR), ("mae", "Price model", BLUE)]:
        f.add_trace(go.Bar(
            y=g["group"], x=g[col], name=name, orientation="h", marker_color=color,
            marker_line_width=0, customdata=g[["n"]].values,
            hovertemplate=f"<b>%{{y}}</b><br>{name}: typical error $%{{x:,.0f}}<br>"
                          "%{customdata[0]} test listings<extra></extra>"))
    f.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08,
                    xaxis_title="Typical error per night ($)", xaxis_tickformat="$,.0f",
                    legend=dict(orientation="h", y=1.08, x=0, title=None, traceorder="reversed"))
    chart_layout(f, 420 if view == "Neighborhood" else 300).update_layout(showlegend=True)
    st.plotly_chart(f, width="stretch", config={"displayModeBar": False})
    st.caption((note + " " if note else "") +
               "Errors are larger in dollars for pricier homes; in percent they're similar.")

# ---- what drives the prediction -------------------------------------------------------
st.markdown("#### What the model relies on")
LABELS = {"bathrooms": "Bathrooms", "shared_bath": "Shared bathroom", "accommodates": "Guests it sleeps",
          "neighborhood": "Neighborhood", "bedrooms": "Bedrooms", "lat": "Latitude (north-south)",
          "lon": "Longitude (east-west)", "review_scores_rating": "Review rating",
          "nbhd_value_per_sqft": "Neighborhood home value per sq ft", "room_type": "Room type",
          "number_of_reviews": "Number of reviews", "property_group": "Property type",
          "minimum_nights": "Minimum nights"}
imp = pd.DataFrame(S["importance"])
imp = imp[imp["importance"] > 0].sort_values("importance")
imp["label"] = imp["feature"].map(LABELS)
imp["share"] = imp["importance"] / imp["importance"].sum()
f = go.Figure(go.Bar(x=imp["share"], y=imp["label"], orientation="h", marker_color=BLUE,
                     marker_line_width=0,
                     hovertemplate="%{y}: %{x:.0%} of the model's accuracy<extra></extra>"))
f.update_layout(xaxis_tickformat=".0%", xaxis_title="Share of the accuracy that depends on it",
                bargap=0.3)
c1, c2 = st.columns([3, 2], gap="large")
c1.plotly_chart(chart_layout(f, 380), width="stretch", config={"displayModeBar": False})
c2.markdown(
    "Measured by shuffling one input at a time on the test listings and seeing how much worse "
    "the predictions get (permutation importance).\n\n"
    "Size inputs (bathrooms, guests, bedrooms) and location carry most of the weight. "
    "The neighborhood's home value per square foot, from the property assessments, is one "
    "of the inputs: the two datasets work together here, not only side by side.")

# ---- method and limits ------------------------------------------------------------------
with st.expander("How the model was built"):
    lo, hi_p = S["price_range"]
    st.markdown(f"""
1. **Listings:** {S['n_listings']:,} short-term listings (minimum stay under 28 nights) with a price.
   The top and bottom 1% of prices were removed (below ${lo:,.0f} or above ${hi_p:,.0f}),
   leaving {S['n_used']:,}.
2. **Fair test:** {S['n_test']} listings (20%) were held out before training and used only to
   score the methods. The other {S['n_train']:,} were used to train and tune.
3. **Training:** each model predicts the log of the price, so a few very expensive listings
   don't dominate, and the result is converted back to dollars. Settings were tuned with
   5-fold cross-validation on the training listings.
4. **Final model:** gradient boosting, retrained on all {S['n_used']:,} listings and saved to
   `models/price_model.joblib`. The training script is `etl/train_model.py`.
""")
    st.markdown("The model's inputs are pulled from the app's SQL views:")
    st.code(S["feature_sql"], language="sql")

st.markdown("#### Limitations")
st.markdown("""
- **Asking prices, not paid prices.** Inside Airbnb records the listed nightly price.
- **One snapshot.** September 2026 only, so seasonal pricing isn't captured.
- **Short-term stays only.** Monthly rentals (28+ nights) are priced differently and were left out.
- **The top of the market is harder.** Listings above $500 a night have the largest errors.
""")
