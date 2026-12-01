import gc
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from common import evaluate, feature_sets, load
from compare_models import candidates
from robust import SCENARIOS, SEEDS, sample, with_seed

USE = ["main: 2015-17 -> 2018-19", "retrain: 2016-17 -> 2018", "retrain: 2017-18 -> 2019"]


def rank_average(*scores):
    return np.mean([rankdata(s) / len(s) for s in scores], axis=0)


def main(dwh, out, params_path):
    params = json.load(open(params_path))
    df, ctx = load(dwh)
    cols = feature_sets(ctx)["C +behavior +context"]
    df = df[cols + ["year", "is_fraud", "is_italy"]].copy()
    gc.collect()
    rows = []
    for scen in USE:
        tr_years, te_years = SCENARIOS[scen]
        te = df[df["year"].isin(te_years)]
        X_te, y_te = te[cols].to_numpy(np.float32), te["is_fraud"].to_numpy()
        pool = df[df["year"].isin(tr_years)]
        for seed in SEEDS:
            tr = sample(pool, seed)
            X_tr, y_tr = tr[cols].to_numpy(np.float32), tr["is_fraud"].to_numpy()
            makers = candidates(params, (y_tr == 0).sum() / y_tr.sum())
            s_x = with_seed(makers["XGBoost (tuned)"](), seed).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]
            s_m = with_seed(makers["MLP (64-32)"](), seed).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]
            for name, s in [("XGBoost", s_x), ("MLP", s_m), ("XGBoost+MLP rank average", rank_average(s_x, s_m))]:
                rows.append({"scenario": scen, "seed": seed, "model": name, **evaluate(y_te, s)})
            print(scen, seed, [round(r["PR-AUC"], 4) for r in rows[-3:]], flush=True)
            pd.DataFrame(rows).to_csv(out / "ensemble_runs.csv", index=False)
            gc.collect()
    res = pd.DataFrame(rows)
    summ = res.groupby(["scenario", "model"])["PR-AUC"].agg(["mean", "std"]).reset_index()
    summ.to_csv(out / "ensemble_summary.csv", index=False)
    print(summ.round(4).to_string())


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
