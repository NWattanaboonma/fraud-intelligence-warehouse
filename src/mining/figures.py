import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from cluster import cluster_features, plot_centroids, plot_years, profile
from common import SEED, load

NAMES = {"italy": "C-A Foreign card-present (Italy)", "online": "C-B Domestic online",
         "far": "C-C Domestic in-person, far from home"}


def name_clusters(prof):
    names = {}
    for c, r in prof.iterrows():
        if r["is_foreign"] > 0.5:
            names[c] = NAMES["italy"]
        elif r["ch_online"] > 0.5:
            names[c] = NAMES["online"]
        else:
            names[c] = NAMES["far"]
    return names


def model_plot(summary_csv, path):
    s = pd.read_csv(summary_csv)
    scen = ["domestic: 2015 -> 2016", "main: 2015-17 -> 2018-19", "retrain: 2016-17 -> 2018",
            "retrain: 2017-18 -> 2019"]
    models = ["XGBoost (tuned)", "HistGradientBoosting", "MLP (64-32)"]
    fig, ax = plt.subplots(figsize=(10, 4))
    w = 0.26
    for i, m in enumerate(models):
        r = s[s.model == m].set_index("scenario").loc[scen]
        ax.bar(np.arange(len(scen)) + (i - 1) * w, r.pr_auc_mean, w, yerr=r.pr_auc_sd, capsize=3, label=m)
    ax.set_xticks(range(len(scen)), [x.replace(": ", ":\n") for x in scen], fontsize=8)
    ax.set_ylabel("PR-AUC (mean ± sd, 5 seeds)")
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=.3)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(dwh, out):
    df, _ = load(dwh)
    fr = df[df["is_fraud"] == 1].reset_index(drop=True)
    del df
    X = cluster_features(fr)
    Z = StandardScaler().fit_transform(X)
    lab = KMeans(3, n_init=10, random_state=SEED).fit_predict(Z)
    prof = profile(fr, lab)
    names = name_clusters(prof)
    prof.assign(name=[names[c] for c in prof.index]).to_csv(out / "cluster" / "cluster_profiles_named.csv")
    plot_centroids(Z, list(X.columns), lab, names, out / "cluster" / "cluster_centroids.png")
    plot_years(prof, names, out / "cluster" / "cluster_by_year.png")
    model_plot(out / "drift" / "robustness_summary.csv", out / "drift" / "model_comparison.png")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
