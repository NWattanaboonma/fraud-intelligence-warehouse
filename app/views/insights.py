import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import db
import ui

WINDOW_ORDER = ["expanding (all past years)", "last 2 years", "last year only"]


def image(folder, name, caption):
    if db.exists("reports", "mining", folder, name):
        st.image(db.project_path("reports", "mining", folder, name), caption=caption, use_container_width=True)


def fraud_types():
    sel = db.read_csv("reports", "mining", "cluster", "cluster_k_selection.csv").set_index("k")
    cmp = db.read_csv("reports", "mining", "cluster", "cluster_method_comparison.csv")
    cols = st.columns(3)
    cols[0].metric("Clusters (K-Means)", "3", f"silhouette {sel.loc[3, 'silhouette']:.3f}, best of k = 2–8",
                   delta_color="off")
    cols[1].metric("Stable across seeds", f"ARI {sel.loc[3, 'stability_ari']:.2f}")
    agree = cmp[cmp.method.isin(["Gaussian Mixture", "Agglomerative (Ward)"])].ari_vs_kmeans.min()
    cols[2].metric("Agreement with GMM and Ward", f"≥ {agree:.0%}")
    prof = db.read_csv("reports", "mining", "cluster", "cluster_profiles_named.csv")
    prof["years"] = prof.apply(lambda r: "2017–19" if r.y2018 + r.y2019 > r.y2015 + r.y2016 else "2015–16", axis=1)
    st.dataframe(prof[["name", "n", "share_pct", "years", "amount", "ch_online", "ch_chip", "is_new_merchant",
                       "is_new_city", "distance_from_home_km", "is_foreign"]],
                 hide_index=True, use_container_width=True,
                 column_config={"name": "fraud type", "n": "frauds",
                                "share_pct": st.column_config.NumberColumn("share", format="%.0f%%"),
                                "amount": st.column_config.NumberColumn("avg amount", format="$%.0f"),
                                "ch_online": st.column_config.NumberColumn("online", format="%.2f"),
                                "ch_chip": st.column_config.NumberColumn("chip", format="%.2f"),
                                "is_new_merchant": st.column_config.NumberColumn("new merchant", format="%.2f"),
                                "is_new_city": st.column_config.NumberColumn("new city", format="%.2f"),
                                "distance_from_home_km": st.column_config.NumberColumn("km from home",
                                                                                       format="%.0f"),
                                "is_foreign": st.column_config.NumberColumn("foreign", format="%.2f")})
    left, right = st.columns(2)
    with left:
        image("cluster", "cluster_by_year.png", "The clusters never saw the year, yet split old and new fraud")
    with right:
        image("cluster", "cluster_centroids.png", "Standardized centroids of the three fraud types")
    with st.expander("Why K-Means with k = 3 (methods compared)"):
        st.dataframe(cmp, hide_index=True, use_container_width=True,
                     column_config={c: st.column_config.NumberColumn(format="%.3f")
                                    for c in ["silhouette", "davies_bouldin", "ari_vs_kmeans", "runtime_s"]}
                     | {c: st.column_config.NumberColumn(format="%.1f") for c in ["noise_pct", "largest_pct"]})
        image("cluster", "cluster_k_selection.png", "Silhouette, Davies-Bouldin and elbow for k = 2–8")


def drift():
    prof = db.read_csv("reports", "mining", "fraud_profile_by_year.csv")
    fig = go.Figure()
    fig.add_bar(x=prof.year, y=prof.frauds, name="frauds", marker_color=ui.PURPLE_LIGHT)
    fig.add_scatter(x=prof.year, y=prof.italy_share, name="share at Italian merchants", yaxis="y2",
                    mode="lines+markers", line=dict(color=ui.FRAUD, width=3))
    fig.add_scatter(x=prof.year, y=prof.online_share, name="share online", yaxis="y2", mode="lines+markers",
                    line=dict(color=ui.PURPLE, width=3))
    fig.add_scatter(x=prof.year, y=prof.new_merchant_share, name="share at a new merchant", yaxis="y2",
                    mode="lines+markers", line=dict(color=ui.GREY, dash="dot"))
    fig.update_layout(height=380, title="In 2017 fraud switches from online to card-present in Italy",
                      xaxis=dict(dtick=1), yaxis=dict(title="frauds"),
                      yaxis2=dict(title="share of frauds", overlaying="y", side="right", tickformat=".0%",
                                  range=[0, 1.05], showgrid=False))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("What stays constant every year: about half of all fraud happens at a merchant the customer "
               "has never used.")


def retraining():
    rr = db.read_csv("reports", "mining", "drift", "rolling_retrain.csv")
    rr["test year"] = rr.test_year.astype(str)
    left, right = st.columns(2)
    for col, metric, title, fmt in [(left, "PR-AUC mean", "PR-AUC on the next year", ".2f"),
                                    (right, "recall@10/day mean", "Fraud caught with 10 alerts a day", ".0%")]:
        fig = px.bar(rr, x="test year", y=metric, color="window", barmode="group", height=340, text=metric,
                     category_orders={"window": WINDOW_ORDER}, title=title,
                     color_discrete_sequence=[ui.PURPLE_LIGHT, ui.PURPLE, ui.FRAUD])
        fig.update_traces(texttemplate=f"%{{text:{fmt}}}", textposition="outside")
        fig.update_layout(yaxis_title=None, legend_title="trained on", yaxis_tickformat=fmt)
        col.plotly_chart(fig, use_container_width=True)
    st.markdown("Retraining every year is the biggest single gain: **0.327 → 0.740** PR-AUC in 2019. "
                "Training on the last year only scores well in 2018 but forgets the older fraud types "
                "(PR-AUC without Italy falls to random), so **the last 2 years** is the recommended window.")


def models():
    rob = db.read_csv("reports", "mining", "drift", "robustness_summary.csv")
    ens = db.read_csv("reports", "mining", "drift", "ensemble_summary.csv")
    ens = ens[ens.model == "XGBoost+MLP rank average"].rename(columns={"mean": "pr_auc_mean", "std": "pr_auc_sd"})
    ens["model"] = "XGBoost + MLP ensemble"
    keep = ["scenario", "model", "pr_auc_mean", "pr_auc_sd"]
    both = pd.concat([rob[keep], ens[keep]])
    fig = px.bar(both, x="scenario", y="pr_auc_mean", error_y="pr_auc_sd", color="model", barmode="group",
                 height=400, title="PR-AUC by model and scenario (mean ± sd of 5 seeds)",
                 color_discrete_sequence=[ui.GREY, ui.PURPLE_LIGHT, ui.PURPLE, ui.FRAUD],
                 category_orders={"model": ["HistGradientBoosting", "MLP (64-32)", "XGBoost (tuned)",
                                            "XGBoost + MLP ensemble"]})
    fig.update_layout(xaxis_title=None, yaxis_title="PR-AUC", legend_title=None)
    st.plotly_chart(fig, use_container_width=True)
    st.markdown("- **Random Forest:** 0.18 on the main test, 4× slower to train: dropped.\n"
                "- **HistGradientBoosting:** ties XGBoost but scores 3× slower and has no built-in SHAP.\n"
                "- **MLP:** better when the fraud type is new (0.44), but unstable across seeds and worse "
                "after retraining (0.71 vs 0.74).\n"
                "- **Ensemble:** best in every scenario it was tested in.")


def segments():
    seg = db.read_csv("reports", "mining", "cluster", "risk_segments_k8.csv")
    seg["profile"] = seg.apply(lambda r: "foreign" if r.foreign > .5 else ("online" if r.online > .5 else
                               ("new merchant" if r.new_merchant > .5 else "in-person, known merchant")), axis=1)
    st.markdown(f"All **{seg.n.sum():,}** transactions clustered into 8 segments with MiniBatch K-Means. "
                f"The two riskiest segments hold **{seg.share_txn_pct.head(2).sum():.1f}%** of transactions but "
                f"**{seg.share_fraud_pct.head(2).sum():.0f}%** of fraud.")
    st.dataframe(seg[["profile", "share_txn_pct", "share_fraud_pct", "fraud_rate", "lift", "distance_km",
                      "amount"]],
                 hide_index=True, use_container_width=True,
                 column_config={"share_txn_pct": st.column_config.NumberColumn("% of transactions",
                                                                               format="%.2f"),
                                "share_fraud_pct": st.column_config.NumberColumn("% of fraud", format="%.1f"),
                                "fraud_rate": st.column_config.NumberColumn("fraud rate", format="%.4f"),
                                "lift": st.column_config.NumberColumn(format="%.2f×"),
                                "distance_km": st.column_config.NumberColumn("avg km from home", format="%.0f"),
                                "amount": st.column_config.NumberColumn("avg amount", format="$%.0f")})


ui.page("Insights", "What the mining found beyond the headline number: fraud types, drift, retraining and "
                    "why we chose our model.")

if not db.exists("reports", "mining", "cluster", "cluster_profiles_named.csv"):
    st.info("Clustering and drift results not found. Run `.\\run.ps1 mining`.")
    st.stop()

types, change, choice, risk = st.tabs(["Fraud types", "Concept drift & retraining", "Model comparison",
                                       "Risk segments"])
with types:
    fraud_types()
with change:
    drift()
    retraining()
with choice:
    models()
with risk:
    segments()
