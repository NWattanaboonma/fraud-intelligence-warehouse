import streamlit as st

import db

st.set_page_config(page_title="Fraud Intelligence Warehouse", page_icon="🛡️", layout="wide")

pages = [
    st.Page("views/pipeline.py", title="Pipeline & Warehouse", icon="🏗️", default=True),
    st.Page("views/olap.py", title="OLAP & Benchmark", icon="📊"),
    st.Page("views/customer.py", title="Customer Lens", icon="🔎"),
    st.Page("views/mining.py", title="Mining Results", icon="🤖"),
    st.Page("views/detect.py", title="Detect Fraud", icon="🚨"),
    st.Page("views/insights.py", title="Insights", icon="💡"),
    st.Page("views/system.py", title="System Check", icon="✅"),
]
nav = st.navigation(pages)

with st.sidebar:
    st.markdown("### Fraud Intelligence Warehouse")
    st.caption("ITCS544 · Nuttipong Wattanaboonma · Fateme Bashiri")
    ok, text = db.status()
    if ok:
        st.success(f"Live: {text}", icon="🟢")
    else:
        st.error(f"Database not reachable: {text}", icon="🔴")
    if st.button("Clear cache", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

nav.run()
