import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from cluster import cluster_features, profile
from common import SEED, evaluate, feature_sets, load, split
from figures import name_clusters

TOP_PER_DAY = 50
SHOW = ["date", "time", "customer_sk", "amount", "mcc_category", "channel", "place", "score", "rank",
        "reason_1", "reason_2", "reason_3", "pattern", "is_fraud"]


def describe(col, v):
    if col == "amount":
        return f"amount ${v:,.0f}"
    if col == "hour":
        return f"at {int(v):02d}:00"
    if col == "ch_online":
        return "online purchase" if v else "in-person purchase"
    if col == "ch_chip":
        return "chip transaction" if v else "not a chip transaction"
    if col == "amount_zscore":
        return f"amount {v:+.1f} sd from usual"
    if col == "minutes_since_last_txn":
        return f"{v:,.0f} min since last purchase"
    if col == "txn_count_24h":
        return f"{int(v)} purchases in last 24 h"
    if col == "is_new_merchant":
        return "first time at this merchant" if v else "known merchant"
    if col == "is_new_city":
        return "first time in this city" if v else "usual city"
    if col == "distance_from_home_km":
        return f"{v:,.0f} km from home"
    if col == "log_prior_txn":
        return f"{np.expm1(v):,.0f} past purchases"
    if col == "is_foreign":
        return "foreign merchant" if v else "domestic merchant"
    if col in ("zscore_missing", "distance_missing"):
        return "no history to compare" if v else "has history"
    if col.startswith("err_"):
        return f"error: {col[4:].replace('_', ' ')}" if v else f"no {col[4:].replace('_', ' ')} error"
    if col.startswith("cat_"):
        return f"category {col[4:]}" if v else f"not {col[4:]}"
    return col


def train(df, cols, params):
    tr, te = split(df)
    y = tr["is_fraud"].to_numpy()
    model = xgb.XGBClassifier(subsample=0.8, colsample_bytree=0.8, tree_method="hist", random_state=SEED,
                              scale_pos_weight=(y == 0).sum() / y.sum(), n_jobs=-1, **params)
    model.fit(tr[cols].to_numpy(np.float32), y)
    return model, te


def top_per_day(te, scores, n=TOP_PER_DAY):
    t = pd.DataFrame({"date_key": te["date_key"].to_numpy(), "score": scores})
    t["rank"] = t.groupby("date_key")["score"].rank(method="first", ascending=False).astype(int)
    return t[t["rank"] <= n]


def reasons(model, X, cols, k=3):
    contrib = model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)[:, :-1]
    order = np.argsort(-contrib, axis=1)[:, :k]
    dist, missing, online = (cols.index(c) for c in ("distance_from_home_km", "distance_missing", "ch_online"))
    out = []
    for i, row in enumerate(order):
        words = []
        for j in row:
            if contrib[i, j] <= 0:
                words.append("")
            elif j == dist and X[i, missing] == 1:
                words.append("online, no merchant location" if X[i, online] else "merchant outside the US")
            else:
                words.append(describe(cols[j], X[i, j]))
        out.append(words)
    return out


def fraud_patterns(df):
    fr = df[df["is_fraud"] == 1].reset_index(drop=True)
    scaler = StandardScaler().fit(cluster_features(fr))
    km = KMeans(3, n_init=10, random_state=SEED).fit(scaler.transform(cluster_features(fr)))
    names = name_clusters(profile(fr, km.labels_))
    return lambda d: [names[c].split(" ", 1)[1].replace(" (Italy)", "") for c in km.predict(scaler.transform(cluster_features(d)))]


def budget_curve(top, y_all):
    rows = []
    total = int(y_all.sum())
    days = top["date_key"].nunique()
    for k in range(1, TOP_PER_DAY + 1):
        hit = int(top.loc[top["rank"] <= k, "is_fraud"].sum())
        rows.append({"alerts_per_day": k, "alerts": k * days, "caught": hit, "frauds": total,
                     "recall": hit / total, "precision": hit / (k * days)})
    return pd.DataFrame(rows)


def place_names(dwh, location_sk):
    loc = pd.read_parquet(f"{dwh}/dim_location", columns=["location_sk", "city", "state_or_country"])
    m = loc.set_index("location_sk")
    return (m["city"].reindex(location_sk).fillna("").astype(str) + ", "
            + m["state_or_country"].reindex(location_sk).fillna("").astype(str)).to_numpy()


def main(dwh, out, params_path):
    out.mkdir(parents=True, exist_ok=True)
    params = json.load(open(params_path))
    df, ctx = load(dwh)
    cols = feature_sets(ctx)["C +behavior +context"]
    model, te = train(df, cols, params)
    X = te[cols].to_numpy(np.float32)
    scores = model.predict_proba(X)[:, 1]
    top = top_per_day(te, scores)
    rows = te.loc[top.index].copy()
    rows["score"], rows["rank"] = top["score"].to_numpy(), top["rank"].to_numpy()
    r = reasons(model, X[top.index.to_numpy()], cols)
    rows["reason_1"], rows["reason_2"], rows["reason_3"] = zip(*r)
    rows["pattern"] = fraud_patterns(df)(rows)
    rows["date"] = pd.to_datetime(rows["date_key"].astype(str)).dt.strftime("%Y-%m-%d")
    rows["time"] = rows["time_key"].map(lambda t: f"{t // 100:02d}:{t % 100:02d}")
    rows["channel"] = np.select([rows["ch_online"] == 1, rows["ch_chip"] == 1], ["Online", "Chip"], "Swipe")
    rows["place"] = place_names(dwh, rows["location_sk"].to_numpy())
    rows["mcc_category"] = rows["mcc_category"].astype(str)
    rows.sort_values(["date", "rank"])[SHOW].to_csv(out / "alerts.csv", index=False, float_format="%.4f")
    budget_curve(rows, te["is_fraud"].to_numpy()).to_csv(out / "budget_curve.csv", index=False)
    summary = {"train_years": "2015-2017", "test_years": "2018-2019", "test_rows": len(te),
               "test_frauds": int(te["is_fraud"].sum()), "top_per_day": TOP_PER_DAY, "params": params,
               **{k: float(v) for k, v in evaluate(te["is_fraud"].to_numpy(), scores).items()}}
    json.dump(summary, open(out / "summary.json", "w"), indent=2)
    print(summary)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
