import time

import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq
from sklearn.metrics import average_precision_score, roc_auc_score

SEED = 42
RAW = ["amount", "hour", "ch_online", "ch_chip"]
BEHAVIOR = ["amount_zscore", "zscore_missing", "minutes_since_last_txn", "txn_count_24h",
            "is_new_merchant", "is_new_city", "distance_from_home_km", "distance_missing", "log_prior_txn"]
ERR = ["err_bad_pin", "err_insufficient_balance", "err_technical_glitch", "err_bad_card_number",
       "err_bad_cvv", "err_bad_expiration", "err_bad_zipcode"]
FACT_COLS = ["date_key", "time_key", "customer_sk", "channel_key", "merchant_sk", "location_sk", "error_key",
             "amount", "is_foreign", "prior_txn_count", "amount_zscore", "minutes_since_last_txn",
             "txn_count_24h", "is_new_merchant", "is_new_city", "distance_from_home_km", "is_fraud"]


def lookup(keys, table, key, value, dtype):
    arr = np.zeros(int(table[key].max()) + 1, dtype=dtype)
    arr[table[key].to_numpy()] = table[value].to_numpy()
    return arr[keys]


def read_fact(dwh):
    t = pq.read_table(f"{dwh}/fact_transaction", columns=FACT_COLS)
    t = t.set_column(t.schema.get_field_index("amount"), "amount", pc.cast(t["amount"], "float64"))
    df = t.to_pandas()
    for c in ["is_foreign", "is_new_merchant", "is_new_city", "is_fraud"]:
        df[c] = df[c].astype(np.int8)
    return df


def load(dwh):
    f = read_fact(dwh)
    ch = pd.read_parquet(f"{dwh}/dim_channel")
    mer = pd.read_parquet(f"{dwh}/dim_merchant", columns=["merchant_sk", "mcc_category"])
    loc = pd.read_parquet(f"{dwh}/dim_location", columns=["location_sk", "state_or_country"])
    err = pd.read_parquet(f"{dwh}/dim_error", columns=["error_key"] + ERR)

    keys = f["channel_key"].to_numpy()
    names = dict(zip(ch.channel_key, ch.channel_name))
    online = [k for k, v in names.items() if v == "Online"][0]
    chip = [k for k, v in names.items() if v == "Chip"][0]
    f["year"] = (f["date_key"] // 10000).astype(np.int16)
    f["hour"] = (f["time_key"] // 100).astype(np.int8)
    f["ch_online"] = (keys == online).astype(np.int8)
    f["ch_chip"] = (keys == chip).astype(np.int8)
    f["zscore_missing"] = f["amount_zscore"].isna().astype(np.int8)
    f["amount_zscore"] = f["amount_zscore"].fillna(0).clip(-10, 50).astype(np.float32)
    f["distance_missing"] = f["distance_from_home_km"].isna().astype(np.int8)
    f["distance_from_home_km"] = f["distance_from_home_km"].fillna(0).astype(np.float32)
    f["minutes_since_last_txn"] = f["minutes_since_last_txn"].fillna(f["minutes_since_last_txn"].max())
    f["log_prior_txn"] = np.log1p(f["prior_txn_count"]).astype(np.float32)
    for c in ERR:
        f[c] = lookup(f["error_key"].to_numpy(), err, "error_key", c, np.int8)

    cats = sorted(mer["mcc_category"].dropna().unique())
    mer["cat_code"] = mer["mcc_category"].map({c: i for i, c in enumerate(cats)}).fillna(-1).astype(np.int16)
    code = lookup(f["merchant_sk"].to_numpy(), mer, "merchant_sk", "cat_code", np.int16)
    cat_cols = []
    for i, c in enumerate(cats):
        col = f"cat_{c}"
        f[col] = (code == i).astype(np.int8)
        cat_cols.append(col)
    loc["is_italy"] = (loc["state_or_country"] == "ITALY").astype(np.int8)
    f["is_italy"] = lookup(f["location_sk"].to_numpy(), loc, "location_sk", "is_italy", np.int8)
    f["mcc_category"] = pd.Categorical.from_codes(np.where(code < 0, -1, code), categories=cats)
    context = ["is_foreign"] + ERR + cat_cols
    return f, context


def feature_sets(context):
    return {"A raw": RAW, "B +behavior": RAW + BEHAVIOR, "C +behavior +context": RAW + BEHAVIOR + context}


def split(df, neg_frac=0.10, seed=SEED):
    train = df[df["year"].between(2015, 2017)]
    test = df[df["year"].between(2018, 2019)].reset_index(drop=True)
    rng = np.random.default_rng(seed)
    keep = (train["is_fraud"] == 1).to_numpy() | (rng.random(len(train)) < neg_frac)
    return train[keep].reset_index(drop=True), test


def top_k(y, s, k=1000):
    idx = np.argsort(-s)[:k]
    hits = y[idx].sum()
    return hits / k, hits / max(y.sum(), 1)


def evaluate(y, s, italy=None):
    p, r = top_k(y, s)
    out = {"PR-AUC": average_precision_score(y, s), "ROC-AUC": roc_auc_score(y, s),
           "Precision@1000": p, "Recall@1000": r}
    if italy is not None:
        keep = italy == 0
        out["PR-AUC (no Italy)"] = average_precision_score(y[keep], s[keep])
    return out


class Timer:
    def __enter__(self):
        self.t = time.perf_counter()
        return self

    def __exit__(self, *a):
        self.s = time.perf_counter() - self.t
