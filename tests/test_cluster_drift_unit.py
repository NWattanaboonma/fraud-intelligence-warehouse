import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import make_blobs

from cluster import cluster_features, compare_methods, risk_segments, select_k, stability
from drift import TEST_YEARS, WINDOWS, budget_metrics, train_frame


def synthetic(n, rng, online=0, distance=0.0, fraud_rate=0.0):
    return pd.DataFrame({
        "amount": rng.gamma(2, 30, n), "hour": rng.integers(0, 24, n), "ch_online": np.full(n, online, np.int8),
        "ch_chip": np.full(n, 1 - online, np.int8), "is_new_merchant": (rng.random(n) < .1).astype(np.int8),
        "is_new_city": np.zeros(n, np.int8), "distance_from_home_km": np.full(n, distance, np.float32),
        "is_foreign": np.zeros(n, np.int8), "log_prior_txn": rng.uniform(3, 8, n).astype(np.float32),
        "minutes_since_last_txn": rng.uniform(1, 5000, n), "txn_count_24h": rng.integers(0, 6, n),
        "is_fraud": (rng.random(n) < fraud_rate).astype(np.int8)})


def test_cluster_features_shape_and_cyclic_hour():
    d = synthetic(100, np.random.default_rng(0))
    d.loc[0, "hour"], d.loc[1, "hour"] = 0, 23
    X = cluster_features(d)
    assert X.shape == (100, 12) and not X.isna().any().any()
    gap = np.hypot(X.hour_sin[0] - X.hour_sin[1], X.hour_cos[0] - X.hour_cos[1])
    assert gap < 0.3


def test_select_k_recovers_true_number_of_groups():
    Z, _ = make_blobs(3000, n_features=5, centers=3, cluster_std=0.5, random_state=0)
    sel = select_k(Z)
    assert sel.loc[sel.silhouette.idxmax(), "k"] == 3


def test_stability_is_high_for_clean_groups():
    Z, _ = make_blobs(2000, n_features=4, centers=3, cluster_std=0.4, random_state=1)
    assert stability(Z, 3) > 0.95


def test_compare_methods_reports_every_algorithm():
    Z, _ = make_blobs(1500, n_features=4, centers=3, cluster_std=0.4, random_state=2)
    res, labels = compare_methods(Z, 3)
    assert set(res.method) == {"K-Means", "MiniBatch K-Means", "Gaussian Mixture", "Agglomerative (Ward)",
                               "DBSCAN", "HDBSCAN"}
    assert res.set_index("method").loc["K-Means", "silhouette"] > 0.7
    assert all(len(v) == len(Z) for v in labels.values())


def test_risk_segments_find_the_high_fraud_group():
    rng = np.random.default_rng(3)
    df = pd.concat([synthetic(20000, rng, online=1, distance=0, fraud_rate=0.05),
                    synthetic(80000, rng, online=0, distance=300, fraud_rate=0.0)], ignore_index=True)
    seg, _ = risk_segments(df, 2, sample=20000, chunk=30000)
    top = seg.iloc[0]
    assert top.online > 0.99 and top.share_fraud_pct > 99 and top.lift > 4
    assert seg.n.sum() == len(df)


def test_train_frame_uses_only_requested_years_and_keeps_frauds():
    rng = np.random.default_rng(4)
    n = 40000
    df = pd.DataFrame({"year": rng.integers(2015, 2020, n), "is_fraud": (rng.random(n) < 0.01).astype(int)})
    t = train_frame(df, [2016, 2017])
    assert set(t.year) <= {2016, 2017}
    assert t.is_fraud.sum() == df[df.year.isin([2016, 2017])].is_fraud.sum()


def test_windows_never_use_the_test_year_or_later():
    for ty in TEST_YEARS:
        for years_of in WINDOWS.values():
            assert max(years_of(ty)) < ty
    assert WINDOWS["last year only"](2019) == [2018]


def test_budget_metrics_by_hand():
    y = np.array([1, 0, 1, 0, 0, 0, 1, 0, 0, 0])
    s = np.array([.9, .8, .7, .6, .5, .4, .3, .2, .1, .0])
    m = budget_metrics(y, s, days=1)
    assert m["recall@3/day"] == pytest.approx(2 / 3) and m["precision@3/day"] == pytest.approx(2 / 3)
    assert m["recall@10/day"] == pytest.approx(1.0) and m["precision@10/day"] == pytest.approx(0.3)
