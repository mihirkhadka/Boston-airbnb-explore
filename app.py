import streamlit as st

st.set_page_config(page_title="Boston Airbnb & Property Explorer", page_icon="🏙️", layout="wide")

pages = st.navigation([
    st.Page("views/explorer.py", title="Neighborhood Explorer", icon="🗺️", default=True),
    st.Page("views/calculator.py", title="Is It Worth It?", icon="🧮"),
    st.Page("views/sql_explorer.py", title="SQL Explorer", icon="🗄️"),
    st.Page("views/about.py", title="About the data", icon="ℹ️"),
])
st.sidebar.caption("Built by Mihir Khadka · Python, SQL (DuckDB), Streamlit")
pages.run()

