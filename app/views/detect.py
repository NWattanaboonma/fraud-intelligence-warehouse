import datetime as dt

import plotly.graph_objects as go
import streamlit as st

import db
import ui

FIRST, LAST, DEFAULT_DAY = dt.date(2018, 1, 1), dt.date(2019, 12, 31), dt.date(2019, 5, 30)

DAY_SQL = """
SELECT COUNT(*) AS txns, SUM(is_fraud) AS frauds
FROM dwh.fact_transaction WHERE date_key = %s
"""


def load():
    return (db.read_csv("reports", "alerts", "alerts.csv"), db.read_csv("reports", "alerts", "budget_curve.csv"),
            db.read_json("reports", "alerts", "summary.json"))


def controls():
    left, right = st.columns([2, 1])
    k = left.slider("Alerts the fraud team reviews per day", 1, 50, 10)
    day = right.date_input("Day to inspect", DEFAULT_DAY, min_value=FIRST, max_value=LAST)
    return k, day


def overall(curve, summary, k):
    row = curve.set_index("alerts_per_day").loc[k]
    random_caught = row.alerts * summary["test_frauds"] / summary["test_rows"]
    cols = st.columns(4)
    with cols[0]:
        ui.signal("Frauds caught in 2018–2019", f"{row.caught:,.0f} of {row.frauds:,.0f}",
                  f"{row.recall:.0%} of all fraud", hot=True)
    with cols[1]:
        ui.signal("Alerts that are real fraud", f"{row.precision:.0%}", f"{row.alerts:,.0f} alerts in 730 days")
    with cols[2]:
        ui.signal("Random checking, same effort", f"{random_caught:,.0f} frauds",
                  f"{random_caught / row.frauds:.1%} of all fraud")
    with cols[3]:
        ui.signal("Model vs random", f"{row.caught / random_caught:,.0f}×", "more fraud for the same work")


def curve_chart(curve, summary, k):
    rate = summary["test_frauds"] / summary["test_rows"]
    fig = go.Figure()
    fig.add_scatter(x=curve.alerts_per_day, y=curve.recall, name="model", line=dict(color=ui.PURPLE, width=3))
    fig.add_scatter(x=curve.alerts_per_day, y=curve.alerts * rate / curve.frauds, name="random checking",
                    line=dict(color=ui.GREY, dash="dot"))
    pick = curve[curve.alerts_per_day == k]
    fig.add_scatter(x=pick.alerts_per_day, y=pick.recall, mode="markers", showlegend=False,
                    marker=dict(color=ui.FRAUD, size=12))
    fig.update_layout(height=320, xaxis_title="alerts reviewed per day", title="Share of all fraud caught",
                      yaxis=dict(title="recall", tickformat=".0%", range=[0, 1]))
    st.plotly_chart(fig, use_container_width=True)


@st.cache_data(ttl=900, show_spinner=False)
def day_totals(day):
    df = db.query(DAY_SQL, (int(day.strftime("%Y%m%d")),))
    return int(df.txns[0]), int(df.frauds[0] or 0)


def explain(rows):
    pick = st.selectbox("Explain one alert", rows["rank"], format_func=lambda r: f"alert #{r}")
    r = rows[rows["rank"] == pick].iloc[0]
    left, right = st.columns([1, 2])
    left.markdown(f"**#{r['rank']} · {r['time']} · ${r.amount:,.2f}**  \n{r.place} · {r.channel} · "
                  f"{r.mcc_category}  \nrisk **{r.score:.3f}** · {r.actual}")
    right.markdown("**Why the model flagged it** (largest SHAP contributions)\n\n"
                   + "\n".join(f"{i}. {x}" for i, x in enumerate([r.reason_1, r.reason_2, r.reason_3], 1)
                                if isinstance(x, str) and x)
                   + f"\n\nClosest fraud type: **{r.pattern}**")


def day_table(alerts, day, k):
    rows = alerts[(alerts.date == day.isoformat()) & (alerts["rank"] <= k)].copy()
    try:
        txns, frauds = day_totals(day)
        st.markdown(f"**{day:%A %d %B %Y}:** {txns:,} transactions, **{frauds}** frauds. "
                    f"The top {k} alerts caught **{int(rows.is_fraud.sum())}** of them.")
    except Exception:
        st.markdown(f"**{day:%A %d %B %Y}:** the top {k} alerts contain **{int(rows.is_fraud.sum())}** frauds.")
    rows["actual"] = rows.is_fraud.map({1: "🔴 FRAUD", 0: "legitimate"})
    rows["why"] = rows[["reason_1", "reason_2", "reason_3"]].fillna("").agg(
        lambda r: " · ".join(x for x in r if x), axis=1)
    st.dataframe(rows[["rank", "time", "amount", "place", "score", "actual", "pattern", "why"]],
                 hide_index=True, use_container_width=True, height=min(35 * (k + 1) + 3, 600),
                 column_config={"rank": st.column_config.NumberColumn("#", width="small"),
                                "time": st.column_config.TextColumn(width="small"),
                                "amount": st.column_config.NumberColumn(format="$%.2f", width="small"),
                                "place": st.column_config.TextColumn(width="medium"),
                                "score": st.column_config.NumberColumn("risk", format="%.3f", width="small"),
                                "why": st.column_config.TextColumn("top reasons (SHAP)", width="large"),
                                "pattern": st.column_config.TextColumn("closest fraud type", width="medium"),
                                "actual": st.column_config.TextColumn("actual", width="small")})
    explain(rows)


ui.page("Detect fraud",
        "The model scores every 2018–2019 transaction; the fraud team reviews the riskiest few each day. "
        "Labels are hidden from the model and shown here only to check it.")

if not db.exists("reports", "alerts", "alerts.csv"):
    st.info("Alert queue not found. Run `.\\run.ps1 score`.")
    st.stop()

alerts, curve, summary = load()
k, day = controls()
overall(curve, summary, k)
curve_chart(curve, summary, k)
st.subheader("Alert queue")
day_table(alerts, day, k)
st.caption(f"Model: XGBoost trained on {summary['train_years']} (all frauds + 10% of normal rows), "
           f"tested on {summary['test_years']}. Reasons are the features with the largest positive SHAP value "
           "for that transaction. Fraud type = nearest of the three fraud clusters.")
