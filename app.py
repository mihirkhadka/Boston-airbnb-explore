import streamlit as st

from common import ROOT, footer

st.set_page_config(page_title="Boston Airbnb & Property Explorer", page_icon="🏙️", layout="wide")

PAGES = [
    st.Page("views/home.py", title="Home", icon="🏠", default=True),
    st.Page("views/explorer.py", title="Neighborhood Explorer", icon="🗺️"),
    st.Page("views/calculator.py", title="Is It Worth It?", icon="🧮"),
    st.Page("views/price_model.py", title="Price model", icon="🤖"),
    st.Page("views/sql_explorer.py", title="SQL Explorer", icon="🗄️"),
    st.Page("views/about.py", title="About the data", icon="ℹ️"),
]
# The Hosts page appears only when its file is in the repo
if (ROOT / "views" / "hosts.py").exists():
    PAGES.insert(4, st.Page("views/hosts.py", title="Who Runs the Listings", icon="🏢"))
pages = st.navigation(PAGES)
st.sidebar.caption("Built by Mihir Khadka · Python, SQL (DuckDB), scikit-learn, Streamlit")
pages.run()
footer()


