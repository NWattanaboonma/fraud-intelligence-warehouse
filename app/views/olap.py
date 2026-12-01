import os
import re

import pandas as pd
import plotly.express as px
import streamlit as st

import db
import ui

QUERIES = {
    "Q1": dict(name="Roll-up / Drill-down", file="q1_rollup", mv="q1_rollup_mv",
               question="Fraud rate along the time hierarchy year → quarter → month"),
    "Q2": dict(name="Cube", file="q2_cube", mv="q2_cube_mv",
               question="Fraud rate for every combination of region × merchant category × channel"),
    "Q3": dict(name="Slice & Dice", file="q3_slice_dice", mv=None,
               question="Online, at night, 2018–2019, high-spend customers (SCD2 version) by category"),
    "Q4": dict(name="Pivot", file="q4_pivot", mv=None,
               question="Merchant categories as rows, channels as columns, fraud rate in the cells"),
    "Q5": dict(name="Window function", file="q5_window", mv=None,
               question="Days in 2019 when a customer spent far more than their own 30-day average"),
}


def chart_q1(df):
    monthly = df.dropna(subset=["month"]).copy()
    monthly["period"] = (monthly.year.astype(int).astype(str) + "-"
                         + monthly.month.astype(int).astype(str).str.zfill(2))
    fig = px.line(monthly, x="period", y="fraud_pct", markers=True, height=380,
                  title="Fraud rate (%) per month (drill-down level)")
    yearly = df[df.quarter.isna() & df.year.notna()]
    for _, r in yearly.iterrows():
        fig.add_annotation(x=f"{int(r.year)}-06", y=monthly.fraud_pct.max() * 1.08,
                           text=f"<b>{int(r.year)}</b>: {r.fraud_pct:.3f}%", showarrow=False)
    fig.update_layout(xaxis_title=None, yaxis_title="fraud %")
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Roll-up subtotals per year are annotated on top. Note the dip in 2017.")


def chart_q2(df):
    left, right = st.columns(2)
    channel = df[df.region.isna() & df.mcc_category.isna() & df.channel_name.notna()]
    fig = px.bar(channel.sort_values("fraud_pct"), x="fraud_pct", y="channel_name", orientation="h",
                 text="fraud_pct", height=300, title="Slice of the cube: by channel")
    fig.update_traces(texttemplate="%{text:.2f}%", marker_color=ui.PURPLE)
    fig.update_layout(xaxis_title="fraud %", yaxis_title=None)
    left.plotly_chart(fig, use_container_width=True)
    region = df[df.region.notna() & df.mcc_category.isna() & df.channel_name.isna()]
    fig = px.bar(region.sort_values("fraud_pct"), x="fraud_pct", y="region", orientation="h",
                 text="fraud_pct", height=300, title="Slice of the cube: by region")
    fig.update_traces(texttemplate="%{text:.2f}%", marker_color=ui.FRAUD)
    fig.update_layout(xaxis_title="fraud %", yaxis_title=None)
    right.plotly_chart(fig, use_container_width=True)
    st.caption(f"The CUBE returned {len(df):,} rows: every combination plus all subtotals "
               "(NULL = 'all').")


def chart_q3(df):
    total = int(df.fraud_count.sum())
    fig = px.bar(df.sort_values("txn_count"), x="txn_count", y="mcc_category", orientation="h",
                 height=380, title=f"Online night-time purchases by high spenders: {total} fraud")
    fig.update_traces(marker_color=ui.PURPLE)
    fig.update_layout(xaxis_title="transactions", yaxis_title=None)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("The intuition that fraud happens at night is not supported by this data.")


def chart_q4(df):
    heat = df.set_index("mcc_category")[["swipe_fraud_pct", "chip_fraud_pct", "online_fraud_pct"]]
    heat.columns = ["Swipe", "Chip", "Online"]
    fig = px.imshow(heat, text_auto=".2f", aspect="auto", height=520,
                    color_continuous_scale=["#f6f5fb", ui.PURPLE_LIGHT, ui.PURPLE, ui.FRAUD],
                    title="Fraud rate (%) by category × channel")
    fig.update_layout(xaxis_title=None, yaxis_title=None, coloraxis_showscale=False)
    st.plotly_chart(fig, use_container_width=True)


def chart_q5(df):
    df = df.copy()
    df["label"] = "user " + df.user_id.astype(str) + " · " + df.full_date.astype(str)
    df["day"] = df.fraud_txn_that_day.apply(lambda f: "fraud that day" if f > 0 else "no fraud")
    fig = px.bar(df.sort_values("times_normal"), x="times_normal", y="label", color="day",
                 orientation="h", height=380, text="times_normal",
                 color_discrete_map={"fraud that day": ui.FRAUD, "no fraud": ui.PURPLE_LIGHT},
                 title="Spend ÷ own 30-day average (top 10 days in 2019)")
    fig.update_traces(texttemplate="%{text}×")
    fig.update_layout(xaxis_title="times the customer's normal", yaxis_title=None, legend_title=None)
    st.plotly_chart(fig, use_container_width=True)


CHARTS = dict(Q1=chart_q1, Q2=chart_q2, Q3=chart_q3, Q4=chart_q4, Q5=chart_q5)


def parse_benchmark():
    path = db.project_path("reports", "olap", "benchmark.md")
    if not os.path.exists(path):
        return None
    rows = []
    for line in db.read_text("reports", "olap", "benchmark.md").splitlines():
        cells = [c.strip().strip("*") for c in line.strip().strip("|").split("|")]
        if len(cells) == 6 and re.match(r"Q\d", cells[0]):
            ms = [float(c.replace(",", "")) for c in cells[1:4]]
            rows.append([cells[0][:2], cells[0][3:]] + ms + [cells[5]])
    return pd.DataFrame(rows, columns=["Query", "Operation", "A", "B", "C", "C speed-up"])


def benchmark(last_run):
    df = parse_benchmark()
    if df is None or df.empty:
        st.info("reports/olap/benchmark.md not found. Run src/olap/benchmark.py.")
        return
    long = df.melt(id_vars="Query", value_vars=["A", "B", "C"], var_name="design", value_name="ms")
    long["ms"] = long.ms.clip(lower=0.3)
    long["design"] = long.design.map({"A": "A · no keys / indexes", "B": "B · PK + FK + indexes",
                                      "C": "C · partitions + materialized views"})
    fig = px.bar(long, x="Query", y="ms", color="design", barmode="group", log_y=True, height=380,
                 color_discrete_sequence=[ui.PURPLE_LIGHT, ui.GREY, ui.PURPLE],
                 title="Median of 3 runs after 1 warm-up (log scale)")
    fig.update_layout(xaxis_title=None, yaxis_title="ms (log)", legend_title=None)
    left, right = st.columns([1.3, 1])
    left.plotly_chart(fig, use_container_width=True)
    with right:
        if last_run:
            row = df[df.Query == last_run[0]].iloc[0]
            st.info(f"Your live run of **{last_run[0]}**: **{last_run[1]:,.0f} ms**. "
                    f"Benchmark: A {row.A:,.0f} · B {row.B:,.0f} · "
                    f"C {'< 1' if row.C < 1 else f'{row.C:,.0f}'} ms", icon="⏱️")
        table = df.drop(columns="Operation")
        table["C"] = table.C.map(lambda v: "< 1" if v < 1 else f"{v:,.0f}")
        st.dataframe(ui.styled(table, 0), hide_index=True, use_container_width=True)
        st.caption("Source: reports/olap/benchmark.md (latest run of src/olap/benchmark.py)")
    st.markdown("- **Indexes (B)** do not help: every query aggregates most of the fact table, so "
                "PostgreSQL correctly chooses sequential scans. B's real value is integrity (FKs).\n"
                "- **Materialized views (C)** pre-aggregate Q1 and Q2, so they read a few hundred rows "
                "instead of 8.58M. Cost: refresh after every load.\n"
                "- **Partitions** only help Q3, which filters on the partition key (2018–2019).")


def run_selected(key, use_mv):
    q = QUERIES[key]
    file = q["mv"] if use_mv and q["mv"] else q["file"]
    sql = db.read_text("sql", "olap", f"{file}.sql")
    try:
        with st.spinner(f"Running {file}.sql on PostgreSQL…"):
            df, ms = db.timed_query(sql)
    except Exception as exc:
        st.error(f"{file}.sql failed: {str(exc).splitlines()[0]}  \n"
                 "If a materialized view is missing, apply sql/ddl/03_partition_mv.sql first.")
        return
    st.session_state["olap"] = dict(key=key, file=file, df=df, ms=ms)


ui.page("OLAP & Benchmark",
        "The same SQL files used in the benchmark (sql/olap/), executed live on the 8.58M-row fact table.")

key = st.radio("Query", list(QUERIES), horizontal=True,
               format_func=lambda k: f"{k} · {QUERIES[k]['name']}")
q = QUERIES[key]
st.markdown(f"**Question:** {q['question']}")
c1, c2, _ = st.columns([1, 2.4, 2.2])
use_mv = c2.toggle("Design C: read the materialized view", value=False, disabled=q["mv"] is None)
if c1.button("▶ Run live", type="primary", use_container_width=True):
    run_selected(key, use_mv)

result = st.session_state.get("olap")
if result and result["key"] == key:
    st.success(f"`{result['file']}.sql` returned {len(result['df']):,} rows in "
               f"**{result['ms']:,.1f} ms**", icon="⏱️")
    tab_chart, tab_table, tab_sql = st.tabs(["Chart", "Result table", "SQL"])
    with tab_chart:
        CHARTS[key](result["df"])
    with tab_table:
        st.dataframe(result["df"], hide_index=True, use_container_width=True, height=380)
    with tab_sql:
        st.code(db.read_text("sql", "olap", f"{result['file']}.sql"), language="sql")
else:
    with st.expander("SQL", expanded=True):
        st.code(db.read_text("sql", "olap", f"{q['file']}.sql"), language="sql")

st.divider()
st.subheader("Physical design benchmark")
last = st.session_state.get("olap")
benchmark((last["key"], last["ms"]) if last else None)
