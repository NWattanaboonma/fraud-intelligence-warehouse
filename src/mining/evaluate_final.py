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
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from common import BEHAVIOR, SEED, evaluate, feature_sets, load, split

DWH, OUT = sys.argv[1], Path(sys.argv[2])
SEEDS = [42, 7, 123, 2024, 99]
BOOT = 200


def xgb(params, spw, seed=SEED):
    return XGBClassifier(subsample=0.8, colsample_bytree=0.8, tree_method="hist", scale_pos_weight=spw,
                         random_state=seed, n_jobs=-1, **params)


def logreg():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced",
                                                              random_state=SEED))


_X = {}


def matrix(frame, cols, key=None):
    if key is None:
        return frame[cols].to_numpy(np.float32)
    if key not in _X:
        _X[key] = frame[cols].to_numpy(np.float32)
    return _X[key]


def fit_score(m, tr, te, cols, te_key=None):
    y = tr.is_fraud.to_numpy()
    t = time.perf_counter()
    m.fit(matrix(tr, cols), y)
    fit_s = time.perf_counter() - t
    t = time.perf_counter()
    s = m.predict_proba(matrix(te, cols, te_key))[:, 1]
    gc.collect()
    return s, fit_s, time.perf_counter() - t


def seed_study(df, sets, params, te):
    path = OUT / "seed_runs.csv"
    rows = pd.read_csv(path).to_dict("records") if path.exists() else []
    done = {(r["seed"], r["Features"], r["Model"]) for r in rows}
    y, italy = te.is_fraud.to_numpy(), te.is_italy.to_numpy()
    for seed in SEEDS:
        tr, _ = split(df, seed=seed)
        spw = (tr.is_fraud == 0).sum() / (tr.is_fraud == 1).sum()
        for name, cols in sets.items():
            for mname in ("LogReg", "XGBoost tuned"):
                npy = OUT / f"scores_{name.split()[0]}_{mname.split()[0]}.npy"
                if (seed, name, mname) in done and (seed != SEED or npy.exists()):
                    continue
                m = logreg() if mname == "LogReg" else xgb(params, spw, seed)
                s, fit_s, score_s = fit_score(m, tr, te, cols, te_key=name)
                rows.append({"seed": seed, "Features": name, "Model": mname, **evaluate(y, s, italy),
                             "fit_s": fit_s, "score_s": score_s})
                pd.DataFrame(rows).to_csv(path, index=False)
                print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rows[-1].items()}, flush=True)
                if seed == SEED:
                    np.save(npy, s.astype(np.float32))
        del tr
        gc.collect()
    keep = {(n, m): np.load(OUT / f"scores_{n.split()[0]}_{m.split()[0]}.npy")
            for n in sets for m in ("LogReg", "XGBoost tuned")}
    return pd.DataFrame(rows).drop_duplicates(["seed", "Features", "Model"], keep="last"), keep


def domestic_h3(df, sets, params):
    rows = []
    te = df[df.year == 2016]
    y = te.is_fraud.to_numpy()
    for seed in SEEDS:
        part = df[df.year == 2015]
        rng = np.random.default_rng(seed)
        tr = part[(part.is_fraud == 1).to_numpy() | (rng.random(len(part)) < 0.10)]
        spw = (tr.is_fraud == 0).sum() / (tr.is_fraud == 1).sum()
        for name, cols in sets.items():
            s, fit_s, _ = fit_score(xgb(params, spw, seed), tr, te, cols)
            rows.append({"seed": seed, "Features": name, **evaluate(y, s)})
            print("domestic", rows[-1]["Features"], round(rows[-1]["PR-AUC"], 4), flush=True)
    return pd.DataFrame(rows)


def fraud_profile(df):
    f = df[df.is_fraud == 1]
    return (f.groupby("year").agg(frauds=("is_fraud", "size"), italy_share=("is_italy", "mean"),
                                  new_merchant_share=("is_new_merchant", "mean"), online_share=("ch_online", "mean"))
            .join(df.groupby("year").agg(rows=("is_fraud", "size"), fraud_rate=("is_fraud", "mean"),
                                         italy_rows=("is_italy", "sum")))
            .reset_index())


def summarize(runs):
    num = ["PR-AUC", "ROC-AUC", "Precision@1000", "Recall@1000", "PR-AUC (no Italy)", "fit_s", "score_s"]
    g = runs.groupby(["Features", "Model"])[num]
    out = g.mean().add_suffix(" mean").join(g.std().add_suffix(" sd")).reset_index()
    return out


def bootstrap(y, s_a, s_c, n=BOOT):
    rng = np.random.default_rng(SEED)
    pos, neg = np.flatnonzero(y == 1), np.flatnonzero(y == 0)
    a, c = [], []
    for _ in range(n):
        idx = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))])
        a.append(average_precision_score(y[idx], s_a[idx]))
        c.append(average_precision_score(y[idx], s_c[idx]))
    a, c = np.array(a), np.array(c)
    q = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
    return {"A_ci": q(a), "C_ci": q(c), "diff_ci": q(c - a), "ratio_ci": q(c / a),
            "p_C_not_better": float((c <= a).mean())}


def threshold_from_validation(df, cols, params):
    tr = df[df.year == 2015]
    rng = np.random.default_rng(SEED)
    tr = tr[(tr.is_fraud == 1).to_numpy() | (rng.random(len(tr)) < 0.10)]
    va = df[df.year == 2016]
    spw = (tr.is_fraud == 0).sum() / (tr.is_fraud == 1).sum()
    s, _, _ = fit_score(xgb(params, spw), tr, va, cols)
    p, r, t = precision_recall_curve(va.is_fraud.to_numpy(), s)
    f1 = 2 * p * r / np.maximum(p + r, 1e-12)
    i = int(np.nanargmax(f1[:-1]))
    return float(t[i]), {"val_precision": float(p[i]), "val_recall": float(r[i]), "val_f1": float(f1[i])}


def confusion(y, s, thr, name):
    pred = (s >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred).ravel()
    fig, ax = plt.subplots(figsize=(5.2, 4.4))
    m = np.array([[tn, fp], [fn, tp]])
    ax.imshow(np.log10(m + 1), cmap="Purples")
    labels = [["True negative", "False positive"], ["False negative", "True positive"]]
    for i in range(2):
        for j in range(2):
            ax.text(j, i, f"{labels[i][j]}\n{m[i, j]:,}", ha="center", va="center",
                    color="white" if (i, j) == (0, 0) else "#26215C", fontsize=11)
    ax.set_xticks([0, 1], ["predicted legit", "predicted fraud"])
    ax.set_yticks([0, 1], ["actual legit", "actual fraud"])
    ax.set_title(f"Confusion matrix, test 2018-19\n{name}, threshold {thr:.3f} (chosen on 2016)")
    fig.tight_layout()
    fig.savefig(OUT / "confusion_matrix.png", dpi=180)
    plt.close(fig)
    return {"threshold": thr, "TN": int(tn), "FP": int(fp), "FN": int(fn), "TP": int(tp),
            "precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1),
            "alerts_per_day": (tp + fp) / 730}


def isolation_forest(df, te):
    rows = []
    va = df[df.year == 2016]
    fit_pool = df[df.year == 2015][BEHAVIOR].sample(n=300_000, random_state=SEED).to_numpy(np.float32)
    for n_est in (100, 300):
        for ms in (256, 2048):
            iso = IsolationForest(n_estimators=n_est, max_samples=ms, random_state=SEED, n_jobs=-1).fit(fit_pool)
            s = -iso.score_samples(va[BEHAVIOR].to_numpy(np.float32))
            rows.append({"n_estimators": n_est, "max_samples": ms,
                         "val_pr_auc": average_precision_score(va.is_fraud, s)})
            print(rows[-1], flush=True)
    grid = pd.DataFrame(rows).sort_values("val_pr_auc", ascending=False)
    best = grid.iloc[0]
    pool = df[df.year.between(2015, 2017)][BEHAVIOR].sample(n=500_000, random_state=SEED).to_numpy(np.float32)
    iso = IsolationForest(n_estimators=int(best.n_estimators), max_samples=int(best.max_samples),
                          random_state=SEED, n_jobs=-1).fit(pool)
    s = -iso.score_samples(te[BEHAVIOR].to_numpy(np.float32))
    return grid, evaluate(te.is_fraud.to_numpy(), s, te.is_italy.to_numpy()), s


def pr_plot(y, scores):
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    colors = {"A raw": "#888780", "B +behavior": "#378ADD", "C +behavior +context": "#D85A30",
              "Isolation Forest (H2)": "#1D9E75"}
    for name, s in scores.items():
        p, r, _ = precision_recall_curve(y, s)
        ax.plot(r, p, lw=1.6, color=colors[name], label=f"{name} (PR-AUC {average_precision_score(y, s):.3f})")
    ax.axhline(y.mean(), ls="--", color="#B4B2A9", lw=1, label=f"random ({y.mean():.4f})")
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.set_title("Precision-recall on test 2018-19 (tuned XGBoost)")
    ax.legend(frameon=False, fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "pr_curve_final.png", dpi=180)
    plt.close(fig)


def main():
    t0 = time.time()
    params = json.loads((OUT / "best_params.json").read_text())
    df, ctx = load(DWH)
    sets = feature_sets(ctx)
    _, te = split(df)
    y = te.is_fraud.to_numpy()

    fraud_profile(df).to_csv(OUT / "fraud_profile_by_year.csv", index=False)
    if not (OUT / "domestic_h3_runs.csv").exists():
        domestic_h3(df, sets, params).to_csv(OUT / "domestic_h3_runs.csv", index=False)
    runs, scores = seed_study(df, sets, params, te)
    summary = summarize(runs)
    summary.to_csv(OUT / "results_summary.csv", index=False)

    boot = bootstrap(y, scores[("A raw", "XGBoost tuned")], scores[("C +behavior +context", "XGBoost tuned")])
    thr, val = threshold_from_validation(df, sets["C +behavior +context"], params)
    cm = confusion(y, scores[("C +behavior +context", "XGBoost tuned")], thr, "XGBoost tuned, set C")
    iso_grid, iso_eval, iso_s = isolation_forest(df, te)
    iso_grid.to_csv(OUT / "isolation_forest_grid.csv", index=False)
    pr_plot(y, {"A raw": scores[("A raw", "XGBoost tuned")], "B +behavior": scores[("B +behavior", "XGBoost tuned")],
                "C +behavior +context": scores[("C +behavior +context", "XGBoost tuned")],
                "Isolation Forest (H2)": iso_s})
    np.save(OUT / "scores_C.npy", scores[("C +behavior +context", "XGBoost tuned")])
    report = {"params": params, "bootstrap": boot, "threshold_validation": val, "confusion": cm,
              "isolation_forest": iso_eval, "test_rows": int(len(te)), "test_fraud": int(y.sum()),
              "minutes": round((time.time() - t0) / 60, 1)}
    (OUT / "final_eval.json").write_text(json.dumps(report, indent=2, default=float))
    print(summary.to_string(index=False))
    print(json.dumps(report, indent=2, default=float))


if __name__ == "__main__":
    main()
