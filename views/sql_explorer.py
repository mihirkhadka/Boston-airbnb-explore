import re

import duckdb
import streamlit as st

from common import SQL, parse_sql_file, query

st.title("SQL Explorer")
st.caption("Every number in this app comes from SQL. Pick one of the project's business "
           "questions to see the query and run it live, or write your own.")

questions = parse_sql_file(SQL / "business_questions.sql")


def table(df):
    """Show a result with thousands separators on numeric columns."""
    fmt = {c: st.column_config.NumberColumn(format="localized")
           for c in df.select_dtypes("number").columns}
    st.dataframe(df, hide_index=True, width="stretch", column_config=fmt)

# ---- business questions ----------------------------------------------------
labels = {name: f"{name.upper()}. {q['title']}" for name, q in questions.items()}
choice = st.selectbox("Business question", list(questions), format_func=labels.get)
q = questions[choice]

st.markdown(f"#### {q['title']}")
st.markdown(q["description"])
result = query(q["sql"])

tab_result, tab_sql = st.tabs([f"Result ({len(result)} rows)", "SQL"])
with tab_result:
    table(result)
    st.download_button("Download CSV", result.to_csv(index=False).encode(),
                       file_name=f"{choice}_results.csv", mime="text/csv")
with tab_sql:
    st.code(q["sql"], language="sql")

# ---- schema ---------------------------------------------------------------------
st.divider()
st.subheader("Write your own query")
st.caption("Read-only, DuckDB SQL dialect (close to PostgreSQL). Results are capped at 500 rows.")

TABLES = {
    "neighborhood_stats": "One row per neighborhood: listing counts, prices, ratings, home values.",
    "property_summary": "Home values by neighborhood × home type × bedrooms (weighted medians).",
    "listings_v": "One row per Airbnb listing.",
    "homes_v": "One row per home × matched neighborhood, with a weight column.",
}
with st.expander("Tables and columns"):
    for t, desc in TABLES.items():
        cols = query(f"DESCRIBE {t}")[["column_name", "column_type"]]
        st.markdown(f"**`{t}`**: {desc}")
        st.caption(", ".join(f"{c} ({ty.lower()})" for c, ty in cols.itertuples(index=False)))

EXAMPLE = """SELECT neighborhood, n_listings, median_price, median_home_value
FROM neighborhood_stats
WHERE n_listings >= 30
ORDER BY median_price DESC
LIMIT 10"""
user_sql = st.text_area("SQL", EXAMPLE, height=180, label_visibility="collapsed")

if st.button("Run query", type="primary"):
    sql = user_sql.strip().rstrip(";").strip()
    if ";" in sql:
        st.error("Run one statement at a time.")
    elif not re.match(r"(?is)^\s*(select|with)\b", sql):
        st.error("Only SELECT queries (including WITH ... SELECT) are allowed.")
    else:
        try:
            out = query(f"SELECT * FROM ({sql}) AS user_query LIMIT 500")
            table(out)
            st.caption(f"{len(out)} rows")
        except duckdb.Error as e:
            st.error(f"{type(e).__name__}: {str(e).splitlines()[0]}")
