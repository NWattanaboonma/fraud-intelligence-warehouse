import gc
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from xgboost import XGBClassifier

from common import SEED, evaluate, feature_sets, load

TEST_YEARS = [2018, 2019]
WINDOWS = {
    "expanding (all past years)": lambda y: list(range(2015, y)),
    "last 2 years": lambda y: [y - 2, y - 1],
    "last year only": lambda y: [y - 1],
}
BUDGETS = [3, 10, 27]
NEG_FRAC = 0.10
SEEDS = [42, 7, 123, 2024, 99]


def train_frame(df, years, seed=SEED):
    t = df[df["year"].isin(years)]
    rng = np.random.default_rng(seed)
    keep = (t["is_fraud"] == 1).to_numpy() | (rng.random(len(t)) < NEG_FRAC)
    return t[keep]


def budget_metrics(y, s, days):
    order = np.argsort(-s)
    hits = np.cumsum(y[order])
    out = {}
    for b in BUDGETS:
        k = min(b * days, len(y))
        out[f"recall@{b}/day"] = hits[k - 1] / y.sum()
        out[f"precision@{b}/day"] = hits[k - 1] / k
    return out


def model(params, spw, seed=SEED):
    return XGBClassifier(subsample=0.8, colsample_bytree=0.8, tree_method="hist", scale_pos_weight=spw,
                         random_state=seed, n_jobs=-1, **params)


def fit_one(df, cols, params, years, seed, X_te, te, days):
    tr = train_frame(df, years, seed)
    y_tr = tr["is_fraud"].to_numpy()
    spw = (y_tr == 0).sum() / max(y_tr.sum(), 1)
    t = time.perf_counter()
    m = model(params, spw, seed).fit(tr[cols].to_numpy(np.float32), y_tr)
    fit_s = time.perf_counter() - t
    s = m.predict_proba(X_te)[:, 1]
    y_te = te["is_fraud"].to_numpy()
    italy = te["is_italy"].to_numpy()
    row = {"train_rows": len(tr), "train_frauds": int(y_tr.sum()), "fit_s": fit_s, **evaluate(y_te, s),
           **budget_metrics(y_te, s, days)}
    row["PR-AUC (no Italy)"] = (evaluate(y_te[italy == 0], s[italy == 0])["PR-AUC"]
                                if y_te[italy == 0].sum() else np.nan)
    return row


def run(df, cols, params):
    rows = []
    for ty in TEST_YEARS:
        te = df[df["year"] == ty]
        X_te = te[cols].to_numpy(np.float32)
        days = te["date_key"].nunique()
        for wname, years_of in WINDOWS.items():
            years = years_of(ty)
            for seed in SEEDS:
                rows.append({"test_year": ty, "window": wname, "seed": seed,
                             "train_years": f"{years[0]}-{years[-1]}",
                             **fit_one(df, cols, params, years, seed, X_te, te, days)})
                print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rows[-1].items()}, flush=True)
                gc.collect()
    return pd.DataFrame(rows)


def summarize(res):
    keys = ["PR-AUC", "PR-AUC (no Italy)", "Precision@1000", "recall@3/day", "recall@10/day", "recall@27/day",
            "precision@10/day"]
    g = res.groupby(["test_year", "window"], sort=False)
    out = g[keys].mean().add_suffix(" mean").join(g[["PR-AUC", "recall@10/day"]].std().add_suffix(" sd"))
    return out.join(g[["train_years", "train_frauds"]].first()).reset_index()


def plot(summ, path):
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
    w = 0.25
    for i, wn in enumerate(WINDOWS):
        r = summ[summ["window"] == wn]
        x = np.arange(len(TEST_YEARS)) + (i - 1) * w
        ax[0].bar(x, r["PR-AUC mean"], w, yerr=r["PR-AUC sd"], capsize=3, label=wn)
        ax[1].bar(x, r["recall@10/day mean"], w, yerr=r["recall@10/day sd"], capsize=3, label=wn)
    for a, t in zip(ax, ["PR-AUC on test year (5 seeds)", "Recall with 10 alerts/day (5 seeds)"]):
        a.set_xticks(range(len(TEST_YEARS)), [str(y) for y in TEST_YEARS])
        a.set_title(t)
        a.grid(axis="y", alpha=.3)
    ax[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(dwh, out, params_path):
    out.mkdir(parents=True, exist_ok=True)
    params = json.load(open(params_path))
    df, ctx = load(dwh)
    cols = feature_sets(ctx)["C +behavior +context"]
    df = df[cols + ["year", "date_key", "is_fraud", "is_italy"]].copy()
    gc.collect()
    res = run(df, cols, params)
    res.to_csv(out / "rolling_retrain_runs.csv", index=False)
    summ = summarize(res)
    summ.to_csv(out / "rolling_retrain.csv", index=False)
    plot(summ, out / "rolling_retrain.png")
    print(summ.round(4).to_string())


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
