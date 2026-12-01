import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import db
import ui

RANDOM_PR_AUC = 0.0013
SETS = {"A raw": "A · raw", "B +behavior": "B · + behavior", "C +behavior +context": "C · + context"}

FEATURE_SQL = """
SELECT feature, yes_txn, yes_fraud, no_txn, no_fraud FROM (
  SELECT 1 AS o, 'New merchant for this customer' AS feature,
         COUNT(*) FILTER (WHERE is_new_merchant = 1) AS yes_txn,
         SUM(is_fraud) FILTER (WHERE is_new_merchant = 1) AS yes_fraud,
         COUNT(*) FILTER (WHERE is_new_merchant = 0) AS no_txn,
         SUM(is_fraud) FILTER (WHERE is_new_merchant = 0) AS no_fraud
  FROM dwh.fact_transaction
  UNION ALL
  SELECT 2, 'Amount z-score ≥ 3 (vs z < 1)',
         COUNT(*) FILTER (WHERE amount_zscore >= 3), SUM(is_fraud) FILTER (WHERE amount_zscore >= 3),
         COUNT(*) FILTER (WHERE amount_zscore < 1), SUM(is_fraud) FILTER (WHERE amount_zscore < 1)
  FROM dwh.fact_transaction
  UNION ALL
  SELECT 3, 'New city for this customer',
         COUNT(*) FILTER (WHERE is_new_city = 1), SUM(is_fraud) FILTER (WHERE is_new_city = 1),
         COUNT(*) FILTER (WHERE is_new_city = 0), SUM(is_fraud) FILTER (WHERE is_new_city = 0)
  FROM dwh.fact_transaction
  UNION ALL
  SELECT 4, '5+ transactions in the previous 24 h',
         COUNT(*) FILTER (WHERE txn_count_24h >= 5), SUM(is_fraud) FILTER (WHERE txn_count_24h >= 5),
         COUNT(*) FILTER (WHERE txn_count_24h < 5), SUM(is_fraud) FILTER (WHERE txn_count_24h < 5)
  FROM dwh.fact_transaction
) x ORDER BY o
"""


def image(name, caption):
    if db.exists("reports", "mining", name):
        st.image(db.project_path("reports", "mining", name), caption=caption, use_container_width=True)


def headline(summary, ev):
    xgb = summary[summary.Model == "XGBoost tuned"].set_index("Features")
    a, c = xgb.loc["A raw"], xgb.loc["C +behavior +context"]
    lo, hi = ev["bootstrap"]["ratio_ci"]
    cols = st.columns(4)
    cols[0].metric("PR-AUC, raw features (A)", f"{a['PR-AUC mean']:.4f}", help="Random guessing scores 0.0013")
    cols[1].metric("PR-AUC, warehouse features (C)", f"{c['PR-AUC mean']:.3f} ± {c['PR-AUC sd']:.3f}",
                   f"{c['PR-AUC mean'] / a['PR-AUC mean']:,.0f}× better")
    cols[2].metric("95% confidence interval of the gain", f"{lo:,.0f}× – {hi:,.0f}×", "bootstrap, p < 0.005")
    cols[3].metric("Frauds in the top 1,000 alerts", f"{c['Precision@1000 mean'] * 1000:,.0f}",
                   f"vs {a['Precision@1000 mean'] * 1000:,.0f} with raw features")


def pr_auc_chart(summary):
    df = summary[summary.Model.isin(["XGBoost tuned", "LogReg"])].copy()
    df["Feature set"] = df.Features.map(SETS)
    df["Model"] = df.Model.replace({"XGBoost tuned": "XGBoost (tuned)", "LogReg": "Logistic regression"})
    fig = px.bar(df, x="Feature set", y="PR-AUC mean", error_y="PR-AUC sd", color="Model", barmode="group",
                 log_y=True, height=380, text="PR-AUC mean",
                 color_discrete_map={"XGBoost (tuned)": ui.PURPLE, "Logistic regression": ui.PURPLE_LIGHT},
                 title="Same models and split; only the features change (dotted line = random, 0.0013)")
    fig.update_traces(texttemplate="%{text:.3f}", textposition="outside")
    fig.add_hline(y=RANDOM_PR_AUC, line_dash="dot", line_color=ui.FRAUD)
    fig.update_layout(yaxis_title="PR-AUC (log scale, mean of 5 seeds)", xaxis_title=None, legend_title=None)
    st.plotly_chart(fig, use_container_width=True)


def domestic_table():
    d = db.read_csv("reports", "mining", "domestic_h3_runs.csv")
    g = d.groupby("Features", sort=False).agg(pr=("PR-AUC", "mean"), p1000=("Precision@1000", "mean"))
    g.index = g.index.map(SETS)
    st.dataframe(g.rename(columns={"pr": "PR-AUC", "p1000": "fraud share of top 1,000"}),
                 use_container_width=True,
                 column_config={"PR-AUC": st.column_config.NumberColumn(format="%.3f"),
                                "fraud share of top 1,000": st.column_config.NumberColumn(format="%.2f")})


def feature_lift():
    if st.button("▶ Compute live from fact_transaction", type="primary"):
        with st.spinner("Scanning 8.58M rows…"):
            df, ms = db.timed_query(FEATURE_SQL)
        df["fraud % if yes"] = 100 * df.yes_fraud / df.yes_txn
        df["fraud % if no"] = 100 * df.no_fraud / df.no_txn
        df["lift"] = df["fraud % if yes"] / df["fraud % if no"]
        st.session_state["lift"] = (df, ms)
    if "lift" not in st.session_state:
        return
    df, ms = st.session_state["lift"]
    st.caption(f"Computed in {ms:,.0f} ms")
    fig = px.bar(df.sort_values("lift"), x="lift", y="feature", orientation="h", text="lift", height=260)
    fig.update_traces(texttemplate="%{text:.0f}×", marker_color=ui.FRAUD)
    fig.update_layout(xaxis_title="fraud rate if yes ÷ fraud rate if no", yaxis_title=None)
    st.plotly_chart(fig, use_container_width=True)


def tab_h3(summary, ev):
    headline(summary, ev)
    pr_auc_chart(summary)
    left, right = st.columns(2)
    with left:
        st.subheader("Cleanest evidence: 2015 → 2016")
        st.caption("Train on 2015, test on 2016: no Italian fraud in either year, so no shortcut to learn.")
        domestic_table()
        iso = ev["isolation_forest"]
        st.markdown(f"**H2 (no labels):** the tuned Isolation Forest reaches ROC-AUC **{iso['ROC-AUC']:.3f}** "
                    f"but PR-AUC only **{iso['PR-AUC']:.3f}**, and **{iso['PR-AUC (no Italy)']:.4f}** without "
                    "Italy (random level): behavior deviation alone finds broad risk, not precise alerts.")
    with right:
        st.subheader("Why it works: behavior features vs fraud")
        feature_lift()
    image("pr_curve_final.png", "Precision–recall curves on 2018–2019")


def tab_tuning():
    params = db.read_json("reports", "mining", "best_params.json")
    st.markdown(f"**Chosen:** max depth **{params['max_depth']}**, learning rate **{params['learning_rate']}**, "
                f"min child weight **{params['min_child_weight']}**, **{params['n_estimators']}** trees "
                "(early stopping, patience 50).")
    st.caption("Time-series cross-validation: fold 1 trains on 2015 and validates on 2016; fold 2 trains on "
               "2015–16 and validates on 2017. Shuffled folds would leak the future into training.")
    cv = db.read_csv("reports", "mining", "cv_summary.csv")
    st.dataframe(cv[["max_depth", "learning_rate", "min_child_weight", "fold1", "fold2", "trees", "fit_s"]],
                 hide_index=True, use_container_width=True,
                 column_config={"fold1": st.column_config.NumberColumn("PR-AUC fold 1 (2016)", format="%.4f"),
                                "fold2": st.column_config.NumberColumn("PR-AUC fold 2 (2017)", format="%.4f"),
                                "trees": st.column_config.NumberColumn("best trees", format="%.0f"),
                                "fit_s": st.column_config.NumberColumn("fit (s)", format="%.0f")})
    st.info("Every setting scores about 0.0007 on 2017: the fraud pattern changes that year (see Insights → "
            "concept drift), so trees are chosen on fold 1.")
    image("loss_curves.png", "Loss curves: train 2015 vs validation 2016")


def tab_alerts(ev):
    c = ev["confusion"]
    st.markdown(f"Threshold **{c['threshold']:.3f}**, chosen by best F1 on 2016 and then fixed for 2018–2019.")
    cols = st.columns(4)
    cols[0].metric("Caught (TP)", ui.n(c["TP"]))
    cols[1].metric("False alarms (FP)", ui.n(c["FP"]))
    cols[2].metric("Missed (FN)", ui.n(c["FN"]))
    cols[3].metric("Alerts per day", f"{c['alerts_per_day']:.1f}")
    st.markdown(f"Precision **{c['precision']:.0%}**, recall **{c['recall']:.0%}**. A score threshold set on old "
                "data misses most of the new fraud type; a fixed number of alerts per day does not have this "
                "problem — try it on the **Detect** page.")
    image("confusion_matrix.png", "Confusion matrix at the fixed threshold")


def tab_scale():
    lat = db.read_json("reports", "mining", "latency.json")
    cols = st.columns(3)
    cols[0].metric("One transaction", f"{lat['single_ms_median']:.2f} ms", f"p95 {lat['single_ms_p95']:.2f} ms",
                   delta_color="off")
    cols[1].metric("Batch of 1,000", f"{lat['batch1000_ms_median']:.1f} ms")
    cols[2].metric("Full test set", f"{lat['full_test_rows_per_s']:,.0f} rows/s")
    sc = db.read_csv("reports", "mining", "scalability.csv")
    fig = go.Figure()
    fig.add_bar(x=sc.train_rows, y=sc.fit_s, name="fit time (s)", marker_color=ui.PURPLE_LIGHT)
    fig.add_scatter(x=sc.train_rows, y=sc["PR-AUC"], name="PR-AUC", yaxis="y2", mode="lines+markers",
                    line=dict(color=ui.FRAUD))
    fig.update_layout(height=360, xaxis=dict(title="training rows", type="log"),
                      yaxis=dict(title="fit time (s)"),
                      yaxis2=dict(title="PR-AUC", overlaying="y", side="right", showgrid=False),
                      title="More normal rows in training cost time but do not improve accuracy")
    st.plotly_chart(fig, use_container_width=True)


def tab_explain():
    left, right = st.columns(2)
    with left:
        shap = db.read_csv("reports", "mining", "shap_importance.csv").rename(columns={"Unnamed: 0": "feature"})
        fig = px.bar(shap.head(10).iloc[::-1], x="mean_abs_shap", y="feature", orientation="h", height=380,
                     title="Top 10 features by mean |SHAP|")
        fig.update_traces(marker_color=ui.PURPLE)
        fig.update_layout(xaxis_title="mean |SHAP value|", yaxis_title=None)
        st.plotly_chart(fig, use_container_width=True)
    with right:
        image("shap_summary.png", "SHAP summary: direction and size of each feature's effect")
    st.subheader("Business rules on 2018–2019")
    rules = db.read_csv("reports", "mining", "business_rules.csv")
    st.dataframe(rules, hide_index=True, use_container_width=True,
                 column_config={"precision": st.column_config.NumberColumn(format="%.3f"),
                                "recall": st.column_config.NumberColumn(format="%.3f"),
                                "lift": st.column_config.NumberColumn(format="%.0f×"),
                                "precision_no_italy": st.column_config.NumberColumn(format="%.4f")})
    if db.exists("reports", "mining", "surrogate_tree.txt"):
        with st.expander("Depth-3 surrogate decision tree"):
            st.code(db.read_text("reports", "mining", "surrogate_tree.txt"), language=None)


ui.page("Mining results",
        "Final evaluation on the held-out 2018–2019 period: 3,445,547 transactions, 4,578 frauds, 5 seeds each.")

if not db.exists("reports", "mining", "results_summary.csv"):
    st.info("Mining results not found. Run `.\\run.ps1 mining`.")
    st.stop()

summary = db.read_csv("reports", "mining", "results_summary.csv")
final_eval = db.read_json("reports", "mining", "final_eval.json")
h3, tuning, alerts, scale, explain = st.tabs(["H3: features", "Tuning & validation", "Threshold & errors",
                                              "Scale & speed", "Why it flags"])
with h3:
    tab_h3(summary, final_eval)
with tuning:
    tab_tuning()
with alerts:
    tab_alerts(final_eval)
with scale:
    tab_scale()
with explain:
    tab_explain()
