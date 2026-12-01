import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from common import SEED, evaluate, feature_sets, load, split


def candidates(params, spw):
    return {
        "XGBoost (tuned)": lambda: XGBClassifier(subsample=0.8, colsample_bytree=0.8, tree_method="hist",
                                                 scale_pos_weight=spw, random_state=SEED, n_jobs=-1, **params),
        "Random Forest": lambda: RandomForestClassifier(n_estimators=300, min_samples_leaf=20, max_features="sqrt",
                                                        class_weight="balanced_subsample", n_jobs=-1,
                                                        random_state=SEED),
        "HistGradientBoosting": lambda: HistGradientBoostingClassifier(max_iter=params["n_estimators"],
                                                                      learning_rate=params["learning_rate"],
                                                                      max_depth=params["max_depth"],
                                                                      class_weight="balanced",
                                                                      early_stopping=False, random_state=SEED),
        "MLP (64-32)": lambda: make_pipeline(StandardScaler(), MLPClassifier((64, 32), max_iter=30,
                                                                             early_stopping=True,
                                                                             random_state=SEED)),
    }


def latency(m, X, n=1000):
    t = time.perf_counter()
    m.predict_proba(X[:n])
    return 1000 * (time.perf_counter() - t) / n


def main(dwh, out, params_path):
    params = json.load(open(params_path))
    df, ctx = load(dwh)
    cols = feature_sets(ctx)["C +behavior +context"]
    tr, te = split(df)
    del df
    gc.collect()
    X_tr, y_tr = tr[cols].to_numpy(np.float32), tr["is_fraud"].to_numpy()
    X_te, y_te, italy = te[cols].to_numpy(np.float32), te["is_fraud"].to_numpy(), te["is_italy"].to_numpy()
    del tr, te
    gc.collect()
    spw = (y_tr == 0).sum() / y_tr.sum()
    rows = []
    for name, make in candidates(params, spw).items():
        t = time.perf_counter()
        m = make().fit(X_tr, y_tr)
        fit_s = time.perf_counter() - t
        t = time.perf_counter()
        s = m.predict_proba(X_te)[:, 1]
        rows.append({"model": name, **evaluate(y_te, s, italy), "fit_s": fit_s,
                     "score_s": time.perf_counter() - t, "ms_per_txn_batch1000": latency(m, X_te)})
        print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rows[-1].items()}, flush=True)
        pd.DataFrame(rows).to_csv(out / "model_comparison.csv", index=False)
        del m, s
        gc.collect()


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
