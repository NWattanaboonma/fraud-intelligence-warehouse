import re

import numpy as np

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import ui

EXAMPLES = {
    "U0764-C1-201901041310-1": "User 764 · 4 Jan 2019 · $1,136 at a foreign merchant (the Q5 day: 88.8× normal)",
    "U1086-C1-201604121042-1": "User 1086 · 12 Apr 2016 · $1,862 at a new merchant in a new US city",
    "U0764-C1-201901052011-1": "User 764 · 5 Jan 2019 · $9.78 grocery purchase (normal, for contrast)",
}

DETAIL_SQL = """
SELECT f.transaction_id, f.amount, f.is_fraud, f.is_foreign, f.is_refund,
       f.prior_txn_count, f.amount_zscore, f.minutes_since_last_txn, f.txn_count_24h,
       f.is_new_merchant, f.is_new_city, f.distance_from_home_km, f.customer_sk, f.date_key, f.time_key,
       d.full_date, t.hour, t.minute, t.time_band, c.channel_name,
       m.merchant_id, m.mcc_description, m.mcc_category,
       m.previous_activity_level, m.current_activity_level,
       l.city AS merchant_city, l.state_or_country AS merchant_state, l.region, l.location_type,
       cu.user_id, cu.version, cu.age_band, cu.spend_tier, cu.effective_from, cu.effective_to,
       cu.city AS home_city, cu.state AS home_state,
       ca.card_index, ca.card_brand, ca.card_type, ca.pin_status, ca.version AS card_version,
       e.error_label
FROM dwh.fact_transaction f
JOIN dwh.dim_date d      ON d.date_key = f.date_key
JOIN dwh.dim_time t      ON t.time_key = f.time_key
JOIN dwh.dim_channel c   ON c.channel_key = f.channel_key
JOIN dwh.dim_merchant m  ON m.merchant_sk = f.merchant_sk
JOIN dwh.dim_location l  ON l.location_sk = f.location_sk
JOIN dwh.dim_customer cu ON cu.customer_sk = f.customer_sk
JOIN dwh.dim_card ca     ON ca.card_sk = f.card_sk
JOIN dwh.dim_error e     ON e.error_key = f.error_key
WHERE f.transaction_id = %s
"""

HISTORY_SQL = """
SELECT f.transaction_id, d.full_date + make_time(t.hour, t.minute, 0) AS ts,
       f.amount, f.is_fraud, f.is_new_merchant, m.merchant_id, m.mcc_category, c.channel_name
FROM dwh.fact_transaction f
JOIN dwh.dim_date d     ON d.date_key = f.date_key
JOIN dwh.dim_time t     ON t.time_key = f.time_key
JOIN dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
JOIN dwh.dim_channel c  ON c.channel_key = f.channel_key
WHERE f.customer_sk IN (SELECT customer_sk FROM dwh.dim_customer WHERE user_id = %s)
  AND f.date_key BETWEEN %s AND %s
ORDER BY ts
"""

VERSIONS_SQL = """
SELECT version, effective_from AS "from", effective_to AS "to", age_band AS age,
       spend_tier AS tier
FROM dwh.dim_customer WHERE user_id = %s ORDER BY version
"""

MERCHANT_VISITS_SQL = """
SELECT COUNT(*) AS visits
FROM dwh.fact_transaction f
JOIN dwh.dim_merchant m ON m.merchant_sk = f.merchant_sk
WHERE f.customer_sk IN (SELECT customer_sk FROM dwh.dim_customer WHERE user_id = %s)
  AND m.merchant_id = %s
  AND (f.date_key, f.time_key) < (%s, %s)
"""


def random_fraud():
    df = db.query("SELECT transaction_id FROM dwh.fact_transaction TABLESAMPLE SYSTEM (2) "
                  "WHERE is_fraud = 1 ORDER BY random() LIMIT 1")
    if not df.empty:
        st.session_state["txn_id"] = df.transaction_id[0]


def pick_transaction():
    st.session_state.setdefault("txn_id", next(iter(EXAMPLES)))
    c1, c2, c3 = st.columns([2.4, 1.6, 1])
    choice = c1.selectbox("Example", list(EXAMPLES), format_func=EXAMPLES.get)
    typed = c2.text_input("…or paste a transaction_id", placeholder="U0764-C1-201901041310-1")
    c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c3.button("🎲 Random fraud", use_container_width=True):
        random_fraud()
    elif typed.strip():
        st.session_state["txn_id"] = typed.strip()
    elif choice != st.session_state.get("last_choice"):
        st.session_state["txn_id"] = choice
    st.session_state["last_choice"] = choice
    return st.session_state["txn_id"]


def header(t):
    when = f"{t.full_date} {int(t.hour):02d}:{int(t.minute):02d}"
    where = ("Online" if t.location_type == "Online"
             else f"{t.merchant_city}, {t.merchant_state}")
    st.markdown(
        f'<div style="font-size:2rem;font-weight:700;margin:4px 0 2px">${t.amount:,.2f} &nbsp; '
        f'{ui.badge(t.is_fraud)}</div>', unsafe_allow_html=True)
    st.markdown(
        f"`{t.transaction_id}` · {when} ({t.time_band}) · **{t.channel_name}** · "
        f"{t.mcc_description} ({t.mcc_category}) · {where} · errors: {t.error_label}")


def fmt_minutes(m):
    if pd.isna(m):
        return "first ever"
    m = int(m)
    if m < 60:
        return f"{m} min"
    if m < 60 * 48:
        return f"{m / 60:.1f} h"
    return f"{m / 1440:.0f} days"


def signals(t):
    cols = st.columns(6)
    with cols[0]:
        z = t.amount_zscore
        ui.signal("Amount vs own history", "n/a" if pd.isna(z) else f"{z:+.1f} σ",
                  f"z-score over {int(t.prior_txn_count):,} earlier transactions",
                  hot=not pd.isna(z) and z >= 3)
    with cols[1]:
        ui.signal("New merchant for this customer", "Yes" if t.is_new_merchant else "No",
                  "39× higher fraud rate when Yes", hot=bool(t.is_new_merchant))
    with cols[2]:
        ui.signal("New city for this customer", "Yes" if t.is_new_city else "No",
                  "online purchases count as No", hot=bool(t.is_new_city))
    with cols[3]:
        ui.signal("Transactions in last 24 h", f"{int(t.txn_count_24h)}",
                  "before this one", hot=t.txn_count_24h >= 5)
    with cols[4]:
        ui.signal("Since previous transaction", fmt_minutes(t.minutes_since_last_txn), "")
    with cols[5]:
        km = t.distance_from_home_km
        ui.signal("Distance from home", "no US zip" if pd.isna(km) else f"{km:,.0f} km",
                  f"home: {t.home_city}, {t.home_state}", hot=pd.isna(km) or km > 500)


def history_chart(t, hist):
    past = hist[hist.transaction_id != t.transaction_id]
    fig = go.Figure()
    legit = past[past.is_fraud == 0]
    fraud = past[past.is_fraud == 1]
    fig.add_scatter(x=legit.ts, y=legit.amount, mode="markers", name="earlier · legitimate",
                    marker=dict(color=ui.PURPLE_LIGHT, size=7, line=dict(color=ui.PURPLE, width=0.5)),
                    customdata=legit[["mcc_category", "channel_name"]],
                    hovertemplate="%{x}<br>$%{y:,.2f}<br>%{customdata[0]} · %{customdata[1]}<extra></extra>")
    if not fraud.empty:
        fig.add_scatter(x=fraud.ts, y=fraud.amount, mode="markers", name="earlier · fraud",
                        marker=dict(color=ui.FRAUD, size=8, symbol="x"))
    if not past.empty:
        usual = past.amount.median()
        fig.add_scatter(x=[past.ts.min(), past.ts.max()], y=[usual, usual], mode="lines",
                        name=f"usual (median ${usual:,.0f})",
                        line=dict(color=ui.GREY, dash="dot", width=1.5), hoverinfo="skip")
    ts = pd.Timestamp(t.full_date) + pd.Timedelta(hours=int(t.hour), minutes=int(t.minute))
    fig.add_scatter(x=[ts], y=[max(t.amount, 0.5)], mode="markers", name="this transaction",
                    marker=dict(color=ui.FRAUD if t.is_fraud else ui.GREEN, size=22, symbol="star",
                                line=dict(color="white", width=1.5)))
    values = pd.concat([past.amount, pd.Series([t.amount])]).clip(lower=0.5)
    fig.update_yaxes(type="log", range=[np.log10(values.min() * 0.6), np.log10(values.max() * 2.5)])
    fig.update_layout(height=400, yaxis_title="amount ($, log scale)",
                      xaxis_title=None, title="This customer's last 90 days, then this transaction")
    st.plotly_chart(fig, use_container_width=True)


def scd_panel(t):
    versions = db.query(VERSIONS_SQL, (int(t.user_id),))
    st.markdown(f"**Customer {int(t.user_id)} · SCD Type 2 versions**")

    def highlight(row):
        on = row.version == t.version
        return [f"background-color: {'#EEEDFE' if on else 'white'}; "
                f"font-weight: {'700' if on else '400'}"] * len(row)

    st.dataframe(versions.style.apply(highlight, axis=1), hide_index=True,
                 use_container_width=True)
    st.markdown(
        f"This transaction ({t.full_date}) joins **version {int(t.version)}** "
        f"({t.effective_from} → {t.effective_to}): age **{t.age_band}**, spend tier **{t.spend_tier}**. "
        "The tier comes from the previous year's spending, so it was known on 1 January.")
    st.markdown(
        f"**Card {int(t.card_index)}** ({t.card_brand} {t.card_type}): SCD2 version "
        f"{int(t.card_version)}, *{t.pin_status}*  \n"
        f"**Merchant** (SCD Type 3): activity {t.previous_activity_level} (2018) → "
        f"{t.current_activity_level} (2019)")


def live_check(t):
    visits = db.query(MERCHANT_VISITS_SQL, (int(t.user_id), int(t.merchant_id), int(t.date_key),
                                            int(t.time_key))).visits[0]
    st.markdown(f"Live re-check: this customer paid merchant `{int(t.merchant_id)}` "
                f"**{int(visits)}** time(s) earlier in the warehouse window. "
                f"Stored flag `is_new_merchant` = **{int(t.is_new_merchant)}**.")


def feature_code():
    src = db.read_text("src", "etl", "02_build_dwh.py")
    m = re.search(r"def add_behavior_features.*?(?=\n\n\ndef |\ndef haversine)", src, re.S)
    if m:
        st.code(m.group(0), language="python")


ui.page("Customer Lens",
        "Our vision: judge each transaction against the same customer's own history, not a global threshold.")

txn_id = pick_transaction()
detail = db.query(DETAIL_SQL, (txn_id,))
if detail.empty:
    st.warning(f"No transaction with id `{txn_id}`.")
    st.stop()
t = detail.iloc[0]

header(t)
signals(t)
st.write("")
start = int((pd.Timestamp(t.full_date) - pd.Timedelta(days=90)).strftime("%Y%m%d"))
hist = db.query(HISTORY_SQL, (int(t.user_id), start, int(t.date_key)))
cutoff = pd.Timestamp(t.full_date) + pd.Timedelta(hours=int(t.hour), minutes=int(t.minute))
hist = hist[pd.to_datetime(hist.ts) <= cutoff]

left, right = st.columns([1.5, 1])
with left:
    history_chart(t, hist)
    live_check(t)
with right:
    scd_panel(t)

with st.expander("How the warehouse computes these features (src/etl/02_build_dwh.py)"):
    feature_code()
    st.markdown("`rowsBetween(Window.unboundedPreceding, -1)` = every earlier row of the same "
                "customer, never the current or a future one, so the features cannot leak the future.")
