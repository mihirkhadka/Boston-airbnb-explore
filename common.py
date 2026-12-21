"""Shared data loading, formatting and colors for every page."""
from pathlib import Path

import pandas as pd
import streamlit as st

DATA = Path(__file__).resolve().parent / "data"

# Reference palette: one blue ramp for magnitude, orange to highlight a selection
BLUE_RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
BLUE = "#257de0"
HIGHLIGHT = "#f47230"
MUTED = "#b6d5f8"

ROOM_TYPES = ["Entire home/apt", "Private room", "Shared room", "Hotel room"]
BED_BUCKETS = ["0", "1", "2", "3", "4+"]
BED_LABELS = {"0": "Studio", "1": "1 bedroom", "2": "2 bedrooms", "3": "3 bedrooms", "4+": "4+ bedrooms"}


@st.cache_data
def load():
    listings = pd.read_csv(DATA / "listings.csv", dtype={"zipcode": str})
    listings["bed_bucket"] = (listings["bedrooms"].clip(upper=4).astype("Int64").astype(str)
                              .replace({"4": "4+", "<NA>": "unknown"}))
    prop = pd.read_csv(DATA / "property_summary.csv", dtype={"bed_bucket": str})
    nb = pd.read_csv(DATA / "neighborhoods.csv")
    return listings, prop, nb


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
