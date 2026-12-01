import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from common import evaluate, feature_sets, load
from compare_models import candidates

SEEDS = [42, 7, 123, 2024, 99]
MODELS = ["XGBoost (tuned)", "HistGradientBoosting", "MLP (64-32)"]
SCENARIOS = {
    "main: 2015-17 -> 2018-19": ([2015, 2016, 2017], [2018, 2019]),
    "domestic: 2015 -> 2016": ([2015], [2016]),
    "retrain: 2016-17 -> 2018": ([2016, 2017], [2018]),
    "retrain: 2017-18 -> 2019": ([2017, 2018], [2019]),
}


def sample(frame, seed, neg_frac=0.10):
    rng = np.random.default_rng(seed)
    return frame[(frame["is_fraud"] == 1).to_numpy() | (rng.random(len(frame)) < neg_frac)]


def with_seed(model, seed):
    est = model.steps[-1][1] if hasattr(model, "steps") else model
    est.set_params(random_state=seed)
    return model


def main(dwh, out, params_path):
    params = json.load(open(params_path))
    path = out / "robustness_runs.csv"
    rows = pd.read_csv(path).to_dict("records") if path.exists() else []
    done = {(r["scenario"], r["model"], r["seed"]) for r in rows}
    df, ctx = load(dwh)
    cols = feature_sets(ctx)["C +behavior +context"]
    df = df[cols + ["year", "is_fraud", "is_italy"]].copy()
    gc.collect()
    for scen, (tr_years, te_years) in SCENARIOS.items():
        te = df[df["year"].isin(te_years)]
        X_te, y_te, italy = te[cols].to_numpy(np.float32), te["is_fraud"].to_numpy(), te["is_italy"].to_numpy()
        pool = df[df["year"].isin(tr_years)]
        for seed in SEEDS:
            tr = sample(pool, seed)
            X_tr, y_tr = tr[cols].to_numpy(np.float32), tr["is_fraud"].to_numpy()
            spw = (y_tr == 0).sum() / y_tr.sum()
            makers = candidates(params, spw)
            for name in MODELS:
                if (scen, name, seed) in done:
                    continue
                t = time.perf_counter()
                m = with_seed(makers[name](), seed).fit(X_tr, y_tr)
                fit_s = time.perf_counter() - t
                s = m.predict_proba(X_te)[:, 1]
                row = {"scenario": scen, "model": name, "seed": seed, **evaluate(y_te, s, italy), "fit_s": fit_s}
                if y_te[italy == 0].sum() == 0:
                    row["PR-AUC (no Italy)"] = np.nan
                rows.append(row)
                pd.DataFrame(rows).to_csv(path, index=False)
                print(scen, name, seed, round(rows[-1]["PR-AUC"], 4), flush=True)
                del m, s
                gc.collect()
        del te, X_te, pool
        gc.collect()
    res = pd.DataFrame(rows)
    summ = res.groupby(["scenario", "model"]).agg(pr_auc_mean=("PR-AUC", "mean"), pr_auc_sd=("PR-AUC", "std"),
                                                  p1000_mean=("Precision@1000", "mean"),
                                                  no_italy_mean=("PR-AUC (no Italy)", "mean"),
                                                  fit_s=("fit_s", "mean")).reset_index()
    summ.to_csv(out / "robustness_summary.csv", index=False)
    print(summ.round(4).to_string())


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
