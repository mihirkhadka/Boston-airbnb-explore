"""Shared database, SQL loading, formatting and colors for every page.

Data flow
---------
data/listings.csv + data/homes.parquet  (cleaned rows from etl/build_data.py)
        │  loaded into DuckDB
        ▼
sql/app_views.sql          builds listings_v, homes_v, property_summary, neighborhood_stats
        │
        ▼
every page queries those tables; sql/business_questions.sql runs on the SQL Explorer page
"""
import json
import re
import tempfile
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SQL = ROOT / "sql"
MODELS = ROOT / "models"

# Reference palette: one blue ramp for magnitude, orange to highlight a selection
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
BLUE = "#257de0"
HIGHLIGHT = "#f47230"
MUTED = "#b6d5f8"

# Your links: fill these in and they appear on the home page and in the footer.
# Leave a value empty ("") to hide it.
LINKS = {
    "GitHub": "",      # e.g. "https://github.com/<your-username>/<your-repo>"
    "LinkedIn": "",    # e.g. "https://www.linkedin.com/in/<your-profile>"
}

ROOM_TYPES = ["Entire home/apt", "Private room", "Shared room", "Hotel room"]
BED_BUCKETS = ["0", "1", "2", "3", "4+"]
BED_LABELS = {"0": "Studio", "1": "1 bedroom", "2": "2 bedrooms", "3": "3 bedrooms", "4+": "4+ bedrooms"}


def parse_sql_file(path):
    """Split a .sql file into blocks marked '-- name: x'.
    Returns {name: {"title", "description", "sql"}}."""
    blocks = {}
    parts = re.split(r"^-- name:\s*(\S+)\s*$", path.read_text(), flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2]):
        lines = body.strip("\n").splitlines()
        title, desc, i = "", [], 0
        while i < len(lines) and lines[i].startswith("--"):
            text = lines[i][2:].strip()
            if text.startswith("title:"):
                title = text[len("title:"):].strip()
            elif text:
                desc.append(text)
            i += 1
        sql = "\n".join(lines[i:]).strip()
        sql = re.split(r"\n\s*\n-- =+", sql)[0].strip()   # drop any trailing section banner
        blocks[name] = {"title": title, "description": " ".join(desc), "sql": sql}
    return blocks


@st.cache_resource
def db():
    """Build the database once per server, then hand out a locked-down connection:
    read_only               nothing typed into the SQL Explorer can change or drop tables
    enable_external_access  queries can't read files on the server (e.g. read_csv('/etc/...'))
    lock_configuration      queries can't switch those settings back on"""
    path = Path(tempfile.gettempdir()) / "boston_airbnb.duckdb"
    path.unlink(missing_ok=True)
    build = duckdb.connect(str(path))
    build.execute("CREATE TABLE listings AS SELECT * FROM read_csv_auto(?)", [str(DATA / "listings.csv")])
    build.execute("CREATE TABLE homes AS SELECT * FROM read_parquet(?)", [str(DATA / "homes.parquet")])
    for block in parse_sql_file(SQL / "app_views.sql").values():
        build.execute(block["sql"])
    build.close()
    return duckdb.connect(str(path), read_only=True,
                          config={"memory_limit": "512MB", "threads": 2,
                                  "enable_external_access": False,
                                  "lock_configuration": True})


def query(sql, params=None):
    """Run SQL on its own cursor (safe across Streamlit sessions) and return a DataFrame."""
    return db().cursor().execute(sql, params or []).df()


@st.cache_data
def load():
    listings = query("SELECT * FROM listings_v")
    prop = query("SELECT * FROM property_summary")
    nb = query("SELECT * FROM neighborhood_stats")
    return listings, prop, nb


@st.cache_resource
def price_model():
    """The saved nightly price model and its test results (etl/train_model.py).
    Returns None if the model files or scikit-learn are missing, so every page
    keeps working without the model."""
    try:
        import joblib
        bundle = joblib.load(MODELS / "price_model.joblib")
        bundle["scores"] = json.loads((MODELS / "model_scores.json").read_text())
        return bundle
    except Exception:
        return None


def property_group(home_type):
    """Map an assessment home type to the model's listing property groups."""
    return "House" if home_type == "Single-family" else "Apartment or condo"


def predict_prices(rows):
    """Predicted nightly prices (dollars) for a DataFrame of model inputs.
    Missing inputs are filled with typical short-term listing values."""
    import numpy as np
    m = price_model()
    X = pd.DataFrame(rows).copy()
    typical = m["scores"]["typical_inputs"]
    for col in ("minimum_nights", "number_of_reviews", "review_scores_rating"):
        if col not in X:
            X[col] = typical[col]
    X["shared_bath"] = X.get("shared_bath", 0)
    for c in m["categorical"]:
        X[c] = pd.Categorical(X[c], categories=m["categories"][c])
    return np.exp(m["model"].predict(X[m["features"]]))


def show_sql(block_name, label="View the SQL behind this page"):
    """Expander that shows one named block from sql/app_views.sql."""
    block = parse_sql_file(SQL / "app_views.sql")[block_name]
    with st.expander(label):
        st.caption(block["description"])
        st.code(block["sql"], language="sql")


def usd(x, decimals=0):
    if pd.isna(x):
        return "n/a"
    if abs(x) >= 1_000_000:
        return f"${x / 1_000_000:.2f}M"
    return f"${x:,.{decimals}f}"


def pct(x, decimals=0):
    return "n/a" if pd.isna(x) else f"{x * 100:.{decimals}f}%"


def chart_layout(fig, height=360):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=8, b=8),
                      hoverlabel=dict(bgcolor="white"), showlegend=False)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)")
    return fig


def footer():
    """Data credit and author line at the bottom of every page."""
    links = " · ".join(f"[{name}]({url})" for name, url in LINKS.items() if url)
    st.divider()
    st.caption("Data: [Inside Airbnb](https://insideairbnb.com/get-the-data/) Boston listings, "
               "September 2026 (CC BY 4.0) · City of Boston FY2026 Property Assessment · "
               "Built by Mihir Khadka" + (f" · {links}" if links else ""))
