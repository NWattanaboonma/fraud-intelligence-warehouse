import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN, HDBSCAN, AgglomerativeClustering, KMeans, MiniBatchKMeans
from sklearn.metrics import (adjusted_rand_score, calinski_harabasz_score, davies_bouldin_score,
                             silhouette_score)
from sklearn.mixture import GaussianMixture
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

from common import SEED, load

KS = range(2, 9)
SIL_SAMPLE = 10000
SEEDS = [42, 7, 123, 2024, 99]
PROFILE = ["amount", "hour", "ch_online", "ch_chip", "is_new_merchant", "is_new_city",
           "distance_from_home_km", "is_foreign", "is_italy", "prior_txn_count", "txn_count_24h"]


def cluster_features(d):
    return pd.DataFrame({
        "log_amount": np.log1p(d["amount"].abs().to_numpy()),
        "hour_sin": np.sin(2 * np.pi * d["hour"].to_numpy() / 24),
        "hour_cos": np.cos(2 * np.pi * d["hour"].to_numpy() / 24),
        "online": d["ch_online"].to_numpy(),
        "chip": d["ch_chip"].to_numpy(),
        "new_merchant": d["is_new_merchant"].to_numpy(),
        "new_city": d["is_new_city"].to_numpy(),
        "log_distance": np.log1p(d["distance_from_home_km"].to_numpy()),
        "foreign": d["is_foreign"].to_numpy(),
        "log_prior_txn": d["log_prior_txn"].to_numpy(),
        "log_gap_min": np.log1p(d["minutes_since_last_txn"].to_numpy(np.float64)),
        "txn_count_24h": d["txn_count_24h"].to_numpy(),
    }).astype(np.float32)


def silhouette(Z, labels, seed=SEED):
    mask = labels >= 0
    if len(set(labels[mask])) < 2:
        return np.nan
    n = min(SIL_SAMPLE, mask.sum())
    return float(silhouette_score(Z[mask], labels[mask], sample_size=n, random_state=seed))


def select_k(Z):
    rows = []
    for k in KS:
        km = KMeans(k, n_init=10, random_state=SEED).fit(Z)
        rows.append({"k": k, "silhouette": silhouette(Z, km.labels_),
                     "davies_bouldin": davies_bouldin_score(Z, km.labels_),
                     "calinski_harabasz": calinski_harabasz_score(Z, km.labels_), "inertia": km.inertia_})
    return pd.DataFrame(rows)


def stability(Z, k):
    runs = [KMeans(k, n_init=1, random_state=s).fit_predict(Z) for s in SEEDS]
    return float(np.mean([adjusted_rand_score(runs[i], runs[j])
                          for i in range(len(runs)) for j in range(i + 1, len(runs))]))


def dbscan_eps(Z, min_samples):
    d, _ = NearestNeighbors(n_neighbors=min_samples).fit(Z).kneighbors(Z)
    return float(np.quantile(d[:, -1], 0.95))


def compare_methods(Z, k):
    min_samples = 2 * Z.shape[1]
    methods = {
        "K-Means": lambda: KMeans(k, n_init=10, random_state=SEED).fit_predict(Z),
        "MiniBatch K-Means": lambda: MiniBatchKMeans(k, n_init=10, batch_size=4096, random_state=SEED).fit_predict(Z),
        "Gaussian Mixture": lambda: GaussianMixture(k, covariance_type="full", random_state=SEED).fit(Z).predict(Z),
        "Agglomerative (Ward)": lambda: AgglomerativeClustering(k, linkage="ward").fit_predict(Z),
        "DBSCAN": lambda: DBSCAN(eps=dbscan_eps(Z, min_samples), min_samples=min_samples).fit_predict(Z),
        "HDBSCAN": lambda: HDBSCAN(min_cluster_size=100, min_samples=min_samples).fit_predict(Z),
    }
    rows, labels = [], {}
    for name, run in methods.items():
        t = time.perf_counter()
        lab = run()
        sec = time.perf_counter() - t
        found = sorted(set(lab) - {-1})
        mask = lab >= 0
        rows.append({"method": name, "clusters": len(found), "noise_pct": 100 * (lab < 0).mean(),
                     "largest_pct": 100 * max(np.bincount(lab[mask])) / len(lab) if found else np.nan,
                     "silhouette": silhouette(Z, lab),
                     "davies_bouldin": davies_bouldin_score(Z[mask], lab[mask]) if len(found) > 1 else np.nan,
                     "runtime_s": sec})
        labels[name] = lab
        print(rows[-1], flush=True)
    res = pd.DataFrame(rows)
    res["ari_vs_kmeans"] = [adjusted_rand_score(labels["K-Means"], labels[m]) for m in res["method"]]
    return res, labels


def profile(fr, labels):
    d = fr[PROFILE].copy()
    d["cluster"] = labels
    g = d.groupby("cluster")
    out = g.mean()
    out["n"] = g.size()
    out["share_pct"] = 100 * out["n"] / len(d)
    years = pd.crosstab(labels, fr["year"].to_numpy())
    years.columns = [f"y{c}" for c in years.columns]
    cats = fr.assign(cluster=labels).groupby("cluster")["mcc_category"].agg(lambda s: s.value_counts().index[0])
    return out.join(years).assign(top_category=cats)


def plot_k(sel, path):
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.6))
    for a, col, title in zip(ax, ["silhouette", "davies_bouldin", "inertia"],
                             ["Silhouette (higher better)", "Davies-Bouldin (lower better)", "Inertia (elbow)"]):
        a.plot(sel["k"], sel[col], marker="o", color="#2a6f97")
        a.set_title(title)
        a.set_xlabel("k")
        a.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_centroids(Z, cols, labels, names, path):
    c = pd.DataFrame(Z, columns=cols).groupby(labels).mean()
    fig, ax = plt.subplots(figsize=(11, 3.2))
    im = ax.imshow(c.to_numpy(), cmap="RdBu_r", vmin=-2, vmax=2, aspect="auto")
    ax.set_xticks(range(len(cols)), cols, rotation=35, ha="right")
    ax.set_yticks(range(len(c)), [names[i] for i in c.index])
    for i in range(c.shape[0]):
        for j in range(c.shape[1]):
            ax.text(j, i, f"{c.iat[i, j]:.1f}", ha="center", va="center", fontsize=7)
    fig.colorbar(im, ax=ax, label="standardized centroid")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_years(prof, names, path):
    ycols = [c for c in prof.columns if c.startswith("y20")]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    bottom = np.zeros(len(ycols))
    for cl in prof.index:
        v = prof.loc[cl, ycols].to_numpy(float)
        ax.bar([c[1:] for c in ycols], v, bottom=bottom, label=names[cl])
        bottom += v
    ax.set_ylabel("fraud transactions")
    ax.legend(fontsize=8)
    ax.set_title("Fraud clusters by year (clustering never saw the year)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def risk_segments(df, k, sample=500_000, chunk=1_000_000):
    rng = np.random.default_rng(SEED)
    idx = np.sort(rng.choice(len(df), sample, replace=False))
    scaler = StandardScaler().fit(cluster_features(df.iloc[idx]))
    km = MiniBatchKMeans(k, n_init=10, batch_size=8192, random_state=SEED)
    km.fit(scaler.transform(cluster_features(df.iloc[idx])))
    lab = np.empty(len(df), np.int16)
    for s in range(0, len(df), chunk):
        lab[s:s + chunk] = km.predict(scaler.transform(cluster_features(df.iloc[s:s + chunk])))
    y = df["is_fraud"].to_numpy()
    base = y.mean()
    seg = pd.DataFrame({"cluster": lab, "y": y, "online": df["ch_online"].to_numpy(),
                        "new_merchant": df["is_new_merchant"].to_numpy(),
                        "distance_km": df["distance_from_home_km"].to_numpy(),
                        "foreign": df["is_foreign"].to_numpy(), "amount": df["amount"].to_numpy()})
    g = seg.groupby("cluster")
    out = g.agg(n=("y", "size"), frauds=("y", "sum"), fraud_rate=("y", "mean"), online=("online", "mean"),
                new_merchant=("new_merchant", "mean"), distance_km=("distance_km", "mean"),
                foreign=("foreign", "mean"), amount=("amount", "mean"))
    out["lift"] = out["fraud_rate"] / base
    out["share_txn_pct"] = 100 * out["n"] / len(df)
    out["share_fraud_pct"] = 100 * out["frauds"] / y.sum()
    return out.sort_values("lift", ascending=False), silhouette(scaler.transform(cluster_features(df.iloc[idx])),
                                                                 km.predict(scaler.transform(cluster_features(df.iloc[idx]))))


def main(dwh, out):
    out.mkdir(parents=True, exist_ok=True)
    df, _ = load(dwh)
    fr = df[df["is_fraud"] == 1].reset_index(drop=True)
    X = cluster_features(fr)
    Z = StandardScaler().fit_transform(X)

    sel = select_k(Z)
    sel["stability_ari"] = [stability(Z, k) for k in sel["k"]]
    sel.to_csv(out / "cluster_k_selection.csv", index=False)
    plot_k(sel, out / "cluster_k_selection.png")
    print(sel.round(3).to_string(), flush=True)

    best = int(sel.loc[sel["silhouette"].idxmax(), "k"])
    k = int(sys.argv[3]) if len(sys.argv) > 3 else best
    for kk in sorted({best, k}):
        alt = KMeans(kk, n_init=10, random_state=SEED).fit_predict(Z)
        profile(fr, alt).to_csv(out / f"cluster_profiles_k{kk}.csv")
    cmp, labels = compare_methods(Z, k)
    cmp.to_csv(out / "cluster_method_comparison.csv", index=False)

    lab = labels["K-Means"]
    prof = profile(fr, lab)
    print(prof.round(2).to_string(), flush=True)
    names = {c: f"C{c}" for c in prof.index}
    plot_centroids(Z, list(X.columns), lab, names, out / "cluster_centroids.png")
    plot_years(prof, names, out / "cluster_by_year.png")

    seg_rows = []
    for kk in (4, 6, 8):
        seg, sil = risk_segments(df, kk)
        seg.to_csv(out / f"risk_segments_k{kk}.csv")
        seg_rows.append({"k": kk, "silhouette": sil, "max_lift": seg["lift"].max(),
                         "top_segment_fraud_share_pct": seg["share_fraud_pct"].iloc[0],
                         "top_segment_txn_share_pct": seg["share_txn_pct"].iloc[0]})
        print(kk, seg.round(4).to_string(), flush=True)
    pd.DataFrame(seg_rows).to_csv(out / "risk_segments_summary.csv", index=False)
    json.dump({"k": k, "n_frauds": len(fr)}, open(out / "cluster_meta.json", "w"))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
