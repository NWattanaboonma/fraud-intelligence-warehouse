import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score
from sklearn.tree import DecisionTreeClassifier, export_text

from common import SEED, evaluate, feature_sets, load, split

DWH, OUT = sys.argv[1], Path(sys.argv[2])
NEG_FRACS = [0.025, 0.05, 0.10, 0.20, 0.40]


def model(params, spw):
    return xgb.XGBClassifier(subsample=0.8, colsample_bytree=0.8, tree_method="hist", scale_pos_weight=spw,
                             random_state=SEED, n_jobs=-1, **params)


def scalability(df, cols, params, te):
    rows = []
    x_te, y_te = te[cols].to_numpy(np.float32), te.is_fraud.to_numpy()
    for frac in NEG_FRACS:
        tr, _ = split(df, neg_frac=frac)
        y = tr.is_fraud.to_numpy()
        m = model(params, (y == 0).sum() / (y == 1).sum())
        t = time.perf_counter()
        m.fit(tr[cols].to_numpy(np.float32), y)
        fit_s = time.perf_counter() - t
        t = time.perf_counter()
        s = m.predict_proba(x_te)[:, 1]
        score_s = time.perf_counter() - t
        rows.append({"neg_frac": frac, "train_rows": len(tr), "fit_s": fit_s, "score_s": score_s,
                     "test_rows_per_s": len(te) / score_s, "PR-AUC": average_precision_score(y_te, s)})
        print(rows[-1], flush=True)
    res = pd.DataFrame(rows)
    fig, ax1 = plt.subplots(figsize=(6.6, 4.2))
    ax1.plot(res.train_rows / 1e6, res.fit_s, "o-", color="#534AB7", label="training time (s)")
    ax1.set_xlabel("training rows (millions)")
    ax1.set_ylabel("training time (s)", color="#534AB7")
    ax2 = ax1.twinx()
    ax2.plot(res.train_rows / 1e6, res["PR-AUC"], "s--", color="#D85A30", label="test PR-AUC")
    ax2.set_ylabel("test PR-AUC", color="#D85A30")
    ax1.grid(alpha=0.3)
    ax1.set_title("Scalability vs data volume (XGBoost tuned, set C)")
    fig.tight_layout()
    fig.savefig(OUT / "scalability.png", dpi=180)
    plt.close(fig)
    return res


def latency(df, cols, params, te):
    tr, _ = split(df)
    y = tr.is_fraud.to_numpy()
    m = model(params, (y == 0).sum() / (y == 1).sum()).fit(tr[cols].to_numpy(np.float32), y)
    x = te[cols].to_numpy(np.float32)
    single = []
    for i in range(500):
        t = time.perf_counter()
        m.predict_proba(x[i:i + 1])
        single.append((time.perf_counter() - t) * 1000)
    batch = []
    for i in range(20):
        t = time.perf_counter()
        m.predict_proba(x[i * 1000:(i + 1) * 1000])
        batch.append((time.perf_counter() - t) * 1000)
    t = time.perf_counter()
    m.predict_proba(x)
    full_s = time.perf_counter() - t
    return m, {"single_ms_median": float(np.median(single)), "single_ms_p95": float(np.percentile(single, 95)),
               "batch1000_ms_median": float(np.median(batch)), "full_test_s": full_s,
               "full_test_rows_per_s": len(x) / full_s}


def shap_values(m, te, cols):
    rng = np.random.default_rng(SEED)
    fraud = np.flatnonzero(te.is_fraud.to_numpy() == 1)
    legit = rng.choice(np.flatnonzero(te.is_fraud.to_numpy() == 0), 20_000, replace=False)
    idx = np.concatenate([fraud, legit])
    x = te.iloc[idx][cols].astype(np.float32)
    contrib = m.get_booster().predict(xgb.DMatrix(x.to_numpy(), feature_names=cols), pred_contribs=True)
    sv = pd.DataFrame(contrib[:, :-1], columns=cols)
    imp = sv.abs().mean().sort_values(ascending=False)
    imp.to_csv(OUT / "shap_importance.csv", header=["mean_abs_shap"])
    top = list(imp.index[:12])
    fig, ax = plt.subplots(figsize=(7.4, 5.2))
    for k, c in enumerate(reversed(top)):
        v = sv[c].to_numpy()
        f = x[c].to_numpy()
        lo, hi = np.percentile(f, 2), np.percentile(f, 98)
        col = np.clip((f - lo) / (hi - lo if hi > lo else 1), 0, 1)
        jitter = rng.normal(0, 0.12, len(v))
        sub = rng.choice(len(v), min(6000, len(v)), replace=False)
        ax.scatter(v[sub], k + jitter[sub], c=col[sub], cmap="coolwarm", s=4, alpha=0.6, linewidths=0)
    ax.set_yticks(range(len(top)), list(reversed(top)))
    ax.axvline(0, color="#888", lw=0.8)
    ax.set_xlabel("SHAP value (impact on fraud log-odds)")
    ax.set_title("SHAP summary, test sample (all frauds + 20k legit)\nred = high feature value, blue = low")
    fig.tight_layout()
    fig.savefig(OUT / "shap_summary.png", dpi=180)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6.6, 4.6))
    ax.barh(list(reversed(top)), list(reversed(imp[top].to_numpy())), color="#534AB7")
    ax.set_xlabel("mean |SHAP value|")
    ax.set_title("Global feature importance (SHAP)")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "shap_importance.png", dpi=180)
    plt.close(fig)
    return imp


def rule_stats(mask, y):
    alerts = int(mask.sum())
    tp = int(y[mask].sum())
    return {"alerts": alerts, "frauds_caught": tp, "precision": tp / max(alerts, 1),
            "recall": tp / max(int(y.sum()), 1), "lift": (tp / max(alerts, 1)) / y.mean()}


def rules(df, te, cols):
    tr, _ = split(df)
    tree = DecisionTreeClassifier(max_depth=3, min_samples_leaf=300, class_weight="balanced", random_state=SEED)
    tree.fit(tr[cols].to_numpy(np.float32), tr.is_fraud.to_numpy())
    text = export_text(tree, feature_names=cols, decimals=2)
    (OUT / "surrogate_tree.txt").write_text(text)
    y = te.is_fraud.to_numpy()
    leaves = tree.apply(te[cols].to_numpy(np.float32))
    leaf_rows = []
    for leaf in np.unique(leaves):
        leaf_rows.append({"leaf": int(leaf), **rule_stats(leaves == leaf, y)})
    hand = {
        "new merchant AND no US zip (online/foreign)": (te.is_new_merchant == 1) & (te.distance_missing == 1),
        "new merchant AND amount z-score >= 3": (te.is_new_merchant == 1) & (te.amount_zscore >= 3),
        "new merchant AND new city": (te.is_new_merchant == 1) & (te.is_new_city == 1),
        "foreign merchant": te.is_foreign == 1,
        "new merchant (any)": te.is_new_merchant == 1,
        "online channel": te.ch_online == 1,
    }
    hand_rows = [{"rule": k, **rule_stats(v.to_numpy(), y)} for k, v in hand.items()]
    no_it = te.is_italy.to_numpy() == 0
    for r, (k, v) in zip(hand_rows, hand.items()):
        r["precision_no_italy"] = rule_stats(v.to_numpy()[no_it], y[no_it])["precision"]
    return pd.DataFrame(leaf_rows).sort_values("precision", ascending=False), pd.DataFrame(hand_rows), text


def main():
    t0 = time.time()
    params = json.loads((OUT / "best_params.json").read_text())
    df, ctx = load(DWH)
    cols = feature_sets(ctx)["C +behavior +context"]
    _, te = split(df)
    scal = scalability(df, cols, params, te)
    scal.to_csv(OUT / "scalability.csv", index=False)
    m, lat = latency(df, cols, params, te)
    imp = shap_values(m, te, cols)
    leaves, hand, text = rules(df, te, cols)
    leaves.to_csv(OUT / "tree_leaves.csv", index=False)
    hand.to_csv(OUT / "business_rules.csv", index=False)
    (OUT / "latency.json").write_text(json.dumps(lat, indent=2))
    print(scal.to_string(index=False))
    print(json.dumps(lat, indent=2))
    print(imp.head(10).to_string())
    print(text)
    print(leaves.to_string(index=False))
    print(hand.to_string(index=False))
    print("minutes", round((time.time() - t0) / 60, 1))


if __name__ == "__main__":
    main()
