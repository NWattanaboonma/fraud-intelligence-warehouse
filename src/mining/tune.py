import itertools
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from xgboost import XGBClassifier

from common import SEED, feature_sets, load

DWH, OUT = sys.argv[1], Path(sys.argv[2])
FOLDS = [((2015,), 2016), ((2015, 2016), 2017)]
GRID = {"max_depth": [4, 6, 8], "learning_rate": [0.05, 0.1], "min_child_weight": [1, 10]}
MAX_TREES, PATIENCE = 800, 50


def sample(df, years, neg_frac=0.10, seed=SEED):
    part = df[df.year.isin(years)]
    rng = np.random.default_rng(seed)
    keep = (part.is_fraud == 1).to_numpy() | (rng.random(len(part)) < neg_frac)
    return part[keep]


def model(params, spw, n=MAX_TREES, early=PATIENCE):
    return XGBClassifier(n_estimators=n, subsample=0.8, colsample_bytree=0.8, tree_method="hist",
                         scale_pos_weight=spw, eval_metric=["logloss", "aucpr"],
                         early_stopping_rounds=early, random_state=SEED, n_jobs=-1, **params)


def run_fold(df, cols, train_years, val_year, params):
    tr = sample(df, train_years)
    va = df[df.year == val_year]
    x_tr, y_tr = tr[cols].to_numpy(np.float32), tr.is_fraud.to_numpy()
    x_va, y_va = va[cols].to_numpy(np.float32), va.is_fraud.to_numpy()
    m = model(params, (y_tr == 0).sum() / (y_tr == 1).sum())
    t = time.perf_counter()
    m.fit(x_tr, y_tr, eval_set=[(x_va, y_va)], verbose=False)
    fit_s = time.perf_counter() - t
    s = m.predict_proba(x_va, iteration_range=(0, m.best_iteration + 1))[:, 1]
    return average_precision_score(y_va, s), m.best_iteration + 1, fit_s


def grid_search(df, cols):
    rows = []
    for values in itertools.product(*GRID.values()):
        params = dict(zip(GRID, values))
        for train_years, val_year in FOLDS:
            ap, trees, fit_s = run_fold(df, cols, train_years, val_year, params)
            rows.append({**params, "train": "-".join(map(str, train_years)), "val": val_year,
                         "val_pr_auc": ap, "best_trees": trees, "fit_s": fit_s})
            print(rows[-1], flush=True)
    return pd.DataFrame(rows)


def choose(results):
    keys = list(GRID)
    summary = (results.groupby(keys).agg(mean_pr_auc=("val_pr_auc", "mean"), sd_pr_auc=("val_pr_auc", "std"),
                                         fold1=("val_pr_auc", "first"), fold2=("val_pr_auc", "last"),
                                         trees=("best_trees", "mean"), fit_s=("fit_s", "mean"))
               .reset_index().sort_values("mean_pr_auc", ascending=False))
    best = summary.iloc[0]
    params = {k: (int(best[k]) if k != "learning_rate" else float(best[k])) for k in keys}
    fold1 = results[(results.val == FOLDS[0][1])]
    for k in keys:
        fold1 = fold1[fold1[k] == best[k]]
    params["n_estimators"] = int(fold1.best_trees.iloc[0])
    return summary, params


def loss_curves(df, cols, params):
    tr = sample(df, (2015,))
    va = df[df.year == 2016]
    x_tr, y_tr = tr[cols].to_numpy(np.float32), tr.is_fraud.to_numpy()
    x_va, y_va = va[cols].to_numpy(np.float32), va.is_fraud.to_numpy()
    p = {k: v for k, v in params.items() if k != "n_estimators"}
    m = model(p, (y_tr == 0).sum() / (y_tr == 1).sum(), n=MAX_TREES, early=MAX_TREES)
    m.fit(x_tr, y_tr, eval_set=[(x_tr, y_tr), (x_va, y_va)], verbose=False)
    ev = m.evals_result()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, metric, title in [(axes[0], "logloss", "Log loss (lower is better)"),
                              (axes[1], "aucpr", "PR-AUC (higher is better)")]:
        ax.plot(ev["validation_0"][metric], color="#534AB7", lw=1.6, label="train 2015 (sampled)")
        ax.plot(ev["validation_1"][metric], color="#D85A30", lw=1.6, label="validation 2016 (all rows)")
        ax.axvline(params["n_estimators"], color="#888", ls="--", lw=1, label=f"chosen: {params['n_estimators']} trees")
        ax.set_title(title)
        ax.set_xlabel("boosting round (trees)")
        ax.grid(alpha=0.3)
        ax.legend(frameon=False, fontsize=8)
    fig.suptitle("XGBoost learning curves, feature set C, chosen hyperparameters")
    fig.tight_layout()
    fig.savefig(OUT / "loss_curves.png", dpi=180)
    plt.close(fig)
    pd.DataFrame({"round": range(1, len(ev["validation_0"]["logloss"]) + 1),
                  "train_logloss": ev["validation_0"]["logloss"], "val_logloss": ev["validation_1"]["logloss"],
                  "train_aucpr": ev["validation_0"]["aucpr"], "val_aucpr": ev["validation_1"]["aucpr"]}
                 ).to_csv(OUT / "loss_curves.csv", index=False)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    t = time.time()
    df, ctx = load(DWH)
    cols = feature_sets(ctx)["C +behavior +context"]
    if "--reuse" in sys.argv and (OUT / "cv_folds.csv").exists():
        results = pd.read_csv(OUT / "cv_folds.csv")
    else:
        results = grid_search(df, cols)
        results.to_csv(OUT / "cv_folds.csv", index=False)
    summary, params = choose(results)
    summary.to_csv(OUT / "cv_summary.csv", index=False)
    (OUT / "best_params.json").write_text(json.dumps(params, indent=2))
    loss_curves(df, cols, params)
    print(summary.head(5).to_string(index=False))
    print("best", params, "minutes", round((time.time() - t) / 60, 1))


if __name__ == "__main__":
    main()
