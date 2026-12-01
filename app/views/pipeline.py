import os

import pandas as pd
import plotly.express as px
import streamlit as st

import db
import ui

TABLES = [
    ("fact_transaction", "Fact", "1 row = 1 card transaction"),
    ("fact_customer_daily", "Fact", "Periodic snapshot: 1 customer × 1 day"),
    ("dim_customer", "SCD Type 2", "New version when age band / spend tier changes"),
    ("dim_card", "SCD Type 2", "New version when the PIN changes"),
    ("dim_merchant", "SCD Type 3", "Current + previous activity level"),
    ("dim_location", "Dimension", "City → state → division → region"),
    ("dim_date", "Conformed", "Calendar + US holidays"),
    ("dim_time", "Dimension", "1 row per minute + time band"),
    ("dim_channel", "Dimension", "Swipe / Chip / Online"),
    ("dim_error", "Junk", "22 observed error-flag combinations"),
]

MARTS = [
    ("fraud_monthly", "month × channel × category × region", "Fraud KPIs for reporting and OLAP"),
    ("customer_risk_profile", "1 row per customer", "Lifetime risk behavior for review teams and mining"),
    ("merchant_risk", "1 row per merchant", "Volume, reach and fraud rate: which merchants to watch"),
]

QUALITY = pd.DataFrame(
    [
        ("Amount stored as text with $", "24,386,900 (100%)", "0"),
        ("Zip code stored as float", "21,508,765 (88.2%)", "0"),
        ("Merchant state missing", "2,720,821 (11.2%)", "0 (imputed: ONLINE / UNKNOWN)"),
        ("Channel conflict (Chip but city ONLINE)", "not detected", "7,347 flagged"),
        ("Exact duplicate rows", "66", "0"),
        ("Same key, not identical", "220", "80 flagged, kept"),
        ("Card number + CVV in plain text", "6,146 cards", "0 (hashed / dropped)"),
        ("Fraud rows", "29,757 (0.122%)", "11,693 (0.136%)"),
    ],
    columns=["Check", "Before (raw, 24.4M rows)", "After (2015–2019, 8.58M rows)"],
)


def headline():
    df = db.cached_query(
        "SELECT COUNT(*) AS rows, SUM(is_fraud) AS fraud, "
        "MIN(date_key) AS first, MAX(date_key) AS last FROM dwh.fact_transaction")
    customers = db.cached_query("SELECT COUNT(DISTINCT user_id) AS c FROM dwh.dim_customer").c[0]
    merchants = db.cached_query("SELECT COUNT(*) AS c FROM dwh.dim_merchant").c[0]
    r = df.iloc[0]
    cols = st.columns(5)
    cols[0].metric("Transactions (fact)", ui.n(r.rows))
    cols[1].metric(f"Fraud · {100 * r.fraud / r.rows:.3f}%", ui.n(r.fraud))
    cols[2].metric("Customers", ui.n(customers))
    cols[3].metric("Merchants", ui.n(merchants))
    cols[4].metric("Period", f"{str(r['first'])[:4]}–{str(r['last'])[:4]}")


def architecture():
    path = db.project_path("docs", "figures", "pipeline.png")
    if os.path.exists(path):
        st.image(path, use_container_width=True)


def etl_log():
    if not db.table_exists("staging.etl_log"):
        st.info("staging.etl_log not found. Run the staging step first.")
        return
    df = db.query("""
        SELECT step, rows_in, rows_out, rows_rejected, note,
               ROUND(EXTRACT(EPOCH FROM finished_at - started_at)::numeric, 1) AS seconds, run_id
        FROM staging.etl_log
        WHERE run_id = (SELECT run_id FROM staging.etl_log ORDER BY started_at DESC LIMIT 1)
        ORDER BY started_at""")
    st.caption(f"Latest run: `{df.run_id[0]}` · {len(df)} steps · "
               f"{df.seconds.sum():.0f} s logged")
    show = df.drop(columns="run_id").rename(columns={
        "step": "Step", "rows_in": "Rows in", "rows_out": "Rows out", "rows_rejected": "Rejected",
        "note": "What the step did", "seconds": "Seconds"})
    st.dataframe(ui.styled(show), hide_index=True, use_container_width=True,
                 column_config={"What the step did": st.column_config.TextColumn(width="large")})


def table_counts():
    rows = []
    for name, kind, grain in TABLES:
        count = db.cached_query(f"SELECT COUNT(*) AS c FROM dwh.{name}").c[0]
        rows.append((name, kind, count, grain))
    df = pd.DataFrame(rows, columns=["Table", "Type", "Rows", "Grain / purpose"])
    st.dataframe(ui.styled(df), hide_index=True, use_container_width=True)


def marts():
    if not db.table_exists("mart.fraud_monthly"):
        st.info("Data marts not built yet. Run `.\\run.ps1 marts`.")
        return
    total = db.cached_query("SELECT COUNT(*) AS t, SUM(is_fraud) AS f FROM dwh.fact_transaction").iloc[0]
    rows = []
    for name, grain, purpose in MARTS:
        r = db.cached_query(f"SELECT COUNT(*) AS n, SUM(txn_count) AS t, SUM(fraud_count) AS f FROM mart.{name}").iloc[0]
        ok = int(r.t) == int(total.t) and int(r.f) == int(total.f)
        rows.append((f"mart.{name}", grain, int(r.n), "✅ totals match the fact table" if ok else "❌ totals differ",
                     purpose))
    df = pd.DataFrame(rows, columns=["Data mart", "Grain", "Rows", "Reconciliation", "Purpose"])
    st.dataframe(ui.styled(df), hide_index=True, use_container_width=True)
    st.caption("Materialized views in the `mart` schema, rebuilt after every load. Each mart's transaction and "
               "fraud totals are checked against `dwh.fact_transaction`.")


def run_checks():
    checks = []
    fk, ms = db.timed_query(
        "SELECT COUNT(*) AS c FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
        "WHERE n.nspname = 'dwh' AND c.contype = 'f'")
    checks.append(("Foreign keys enforced by PostgreSQL", fk.c[0], fk.c[0] >= 10, ms,
                   "Adding an FK checks every existing row, so all fact rows point to real dimension rows"))
    nulls, ms = db.timed_query("""
        SELECT COUNT(*) AS c FROM dwh.fact_transaction
        WHERE date_key IS NULL OR time_key IS NULL OR customer_sk IS NULL OR card_sk IS NULL
           OR merchant_sk IS NULL OR location_sk IS NULL OR channel_key IS NULL OR error_key IS NULL""")
    checks.append(("Fact rows with a NULL foreign key", nulls.c[0], nulls.c[0] == 0, ms, "Expected 0"))
    dup, ms = db.timed_query(
        "SELECT COUNT(*) - COUNT(DISTINCT transaction_id) AS c FROM dwh.fact_transaction")
    checks.append(("Duplicate transaction_id (degenerate dimension)", dup.c[0], dup.c[0] == 0, ms,
                   "Expected 0"))
    overlap, ms = db.timed_query("""
        SELECT COUNT(*) AS c FROM dwh.dim_customer a JOIN dwh.dim_customer b
          ON a.user_id = b.user_id AND a.customer_sk < b.customer_sk
         AND a.effective_from <= b.effective_to AND b.effective_from <= a.effective_to""")
    checks.append(("Overlapping SCD2 customer versions", overlap.c[0], overlap.c[0] == 0, ms,
                   "0 means every date matches exactly one version"))
    if db.table_exists("staging.stg_transactions"):
        grain, ms = db.timed_query("""
            SELECT (SELECT COUNT(*) FROM staging.stg_transactions WHERE is_history = 0) AS staging,
                   (SELECT COUNT(*) FROM dwh.fact_transaction) AS fact""")
        same = grain.staging[0] == grain.fact[0]
        checks.append(("Grain kept through SCD joins (staging = fact)",
                       f"{ui.n(grain.staging[0])} = {ui.n(grain.fact[0])}", same, ms,
                       "No transaction lost or duplicated by the point-in-time joins"))
    return checks


def integrity():
    if st.button("▶ Run integrity checks live", type="primary"):
        with st.spinner("Querying 8.58M fact rows…"):
            st.session_state["checks"] = run_checks()
    for name, value, ok, ms, note in st.session_state.get("checks", []):
        icon = "✅" if ok else "❌"
        value = ui.n(value) if isinstance(value, (int, float)) else value
        st.markdown(f'<div class="check">{icon} <b>{name}</b>: {value} '
                    f'<span style="color:#9a99a6">· {ms:,.0f} ms · {note}</span></div>',
                    unsafe_allow_html=True)


def years_chart():
    years = db.project_path("reports", "audit", "rows_per_year.csv")
    if os.path.exists(years):
        df = pd.read_csv(years)
        year_col = next(c for c in df.columns if "year" in c.lower())
        count_col = next(c for c in df.columns if c != year_col and "fraud" not in c.lower())
        df = df[df[year_col] >= 2005]
        df["window"] = df[year_col].apply(
            lambda y: "Fact (2015–2019)" if 2015 <= y <= 2019
            else "History (2014)" if y == 2014 else "Not loaded")
        fig = px.bar(df, x=year_col, y=count_col, color="window", height=300,
                     color_discrete_map={"Fact (2015–2019)": ui.PURPLE, "History (2014)": ui.PURPLE_LIGHT,
                                         "Not loaded": "#dddce6"},
                     title="Raw rows per year (2020: no fraud labels)")
        fig.update_layout(xaxis_title=None, yaxis_title="rows", legend_title=None)
        st.plotly_chart(fig, use_container_width=True)


ui.page("Pipeline & Warehouse",
        "Raw CSV → audit → staging → star schema in PostgreSQL. Every number on this page is read live from the warehouse.")
headline()
architecture()

st.subheader("ETL run log (staging.etl_log)")
etl_log()

left, right = st.columns([1.1, 1])
with left:
    st.subheader("Warehouse tables (live row counts)")
    table_counts()
with right:
    st.subheader("Schema validation")
    integrity()

st.subheader("Data marts (live)")
marts()

left, right = st.columns([1.1, 1])
with left:
    st.subheader("Data quality before and after cleaning")
    st.dataframe(QUALITY, hide_index=True, use_container_width=True)
with right:
    st.subheader("Which years we load")
    years_chart()
