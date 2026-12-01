import xml.etree.ElementTree as ET

import pandas as pd
import streamlit as st

import db
import ui

GROUPS = {"test_staging_unit": "ETL staging (unit, real PySpark code)",
          "test_dwh_unit": "Star schema + behavior features (unit, real PySpark code)",
          "test_mining_unit": "Mining helpers (unit)",
          "test_cluster_drift_unit": "Clustering + retraining (unit)",
          "test_score_alerts_unit": "Alert queue (unit)",
          "test_model_sanity": "Model sanity (shuffled labels, beats random)",
          "test_real_dwh": "Checks on the real 8.58M-row warehouse"}


@st.cache_data(show_spinner=False)
def test_results(path):
    suite = ET.parse(path).getroot().find("testsuite")
    rows = []
    for case in suite.iter("testcase"):
        status = "failed" if case.find("failure") is not None or case.find("error") is not None else (
            "skipped" if case.find("skipped") is not None else "passed")
        rows.append({"file": case.get("classname").split(".")[-1], "test": case.get("name"), "status": status,
                     "seconds": float(case.get("time", 0))})
    return pd.DataFrame(rows), suite.attrib


def tests():
    path = db.project_path("reports", "mining", "tests_junit_docker.xml")
    if not db.exists("reports", "mining", "tests_junit_docker.xml"):
        st.info("No test report yet. Run `.\\run.ps1 test`.")
        return
    df, meta = test_results(path)
    passed = int((df.status == "passed").sum())
    cols = st.columns(3)
    cols[0].metric("Tests passed", f"{passed} / {len(df)}")
    cols[1].metric("Run time", f"{float(meta['time']):.0f} s")
    cols[2].metric("Last run", meta.get("timestamp", "")[:16].replace("T", " ") + " UTC")
    by = df.groupby("file").agg(tests=("test", "size"), passed=("status", lambda s: (s == "passed").sum()))
    by.index = by.index.map(lambda f: GROUPS.get(f, f))
    st.dataframe(by, use_container_width=True)
    with st.expander("Every test"):
        st.dataframe(df, hide_index=True, use_container_width=True)


def run_log():
    if not db.exists("reports", "run.log"):
        st.caption("No run log yet: it appears after the first `.\\run.ps1` task.")
        return
    lines = db.read_text("reports", "run.log").strip().splitlines()
    st.code("\n".join(lines[-25:]), language=None)


ui.page("System check", "Evidence that the system is correct and reproducible: automated tests run inside the "
                        "project's Docker containers, and every task runs from one script.")

st.subheader("Automated tests")
tests()
st.subheader("How to reproduce")
st.code(".\\run.ps1 setup      # start Docker, install packages\n"
        ".\\run.ps1 pipeline   # audit -> staging -> star schema -> OLAP benchmark\n"
        ".\\run.ps1 mining     # tuning, evaluation, clustering, drift, model comparison\n"
        ".\\run.ps1 score      # alert queue for the Detect page\n"
        ".\\run.ps1 test       # all tests in Docker", language="powershell")
st.subheader("Latest runs (reports/run.log)")
run_log()
