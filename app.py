import streamlit as st

from common import footer

st.set_page_config(page_title="Boston Airbnb & Property Explorer", page_icon="🏙️", layout="wide")

pages = st.navigation([
    st.Page("views/home.py", title="Home", icon="🏠", default=True),
    st.Page("views/explorer.py", title="Neighborhood Explorer", icon="🗺️"),
    st.Page("views/calculator.py", title="Is It Worth It?", icon="🧮"),
    st.Page("views/hosts.py", title="Who Runs the Listings", icon="🏢"),
    st.Page("views/sql_explorer.py", title="SQL Explorer", icon="🗄️"),
    st.Page("views/about.py", title="About the data", icon="ℹ️"),
])
st.sidebar.caption("Built by Mihir Khadka · Python, SQL (DuckDB), Streamlit")
pages.run()
footer()


