import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

from conftest import DWH

pytestmark = pytest.mark.skipif(not (DWH / "fact_transaction").exists(), reason="warehouse parquet not found")

FACT = ["transaction_id", "date_key", "time_key", "customer_sk", "card_sk", "merchant_sk", "location_sk",
        "channel_key", "error_key", "prior_txn_count", "amount_zscore", "minutes_since_last_txn",
        "txn_count_24h", "is_new_merchant", "is_fraud"]


def dim(name):
    return pd.read_parquet(DWH / name)


@pytest.fixture(scope="module")
def fact():
    return pq.read_table(DWH / "fact_transaction", columns=FACT).to_pandas()


@pytest.fixture(scope="module")
def customers():
    return dim("dim_customer")


def date_int(s):
    return np.array([d.year * 10000 + d.month * 100 + d.day for d in s])


def test_fact_volume_and_window(fact):
    assert len(fact) == 8_579_189
    years = fact.date_key // 10000
    assert years.min() == 2015 and years.max() == 2019
    assert int(fact.is_fraud.sum()) == 11_693


def test_degenerate_key_unique(fact):
    assert fact.transaction_id.is_unique


@pytest.mark.parametrize("fk,table,pk", [
    ("date_key", "dim_date", "date_key"), ("time_key", "dim_time", "time_key"),
    ("customer_sk", "dim_customer", "customer_sk"), ("card_sk", "dim_card", "card_sk"),
    ("merchant_sk", "dim_merchant", "merchant_sk"), ("location_sk", "dim_location", "location_sk"),
    ("channel_key", "dim_channel", "channel_key"), ("error_key", "dim_error", "error_key")])
def test_every_foreign_key_resolves(fact, fk, table, pk):
    keys = dim(table)[pk]
    assert keys.is_unique
    assert fact[fk].notna().all()
    assert fact[fk].isin(keys).all()


@pytest.mark.parametrize("table,entity", [("dim_customer", ["user_id"]), ("dim_card", ["user_id", "card_index"])])
def test_scd2_versions_contiguous_one_current(table, entity):
    d = dim(table).sort_values(entity + ["version"])
    assert (d.groupby(entity).is_current.sum() == 1).all()
    nxt = d.groupby(entity).effective_from.shift(-1)
    pairs = [(a, b) for a, b in zip(d.effective_to, nxt) if b is not None and not pd.isna(b)]
    assert pairs and all((b - a).days == 1 for a, b in pairs)


@pytest.mark.parametrize("sk,table", [("customer_sk", "dim_customer"), ("card_sk", "dim_card")])
def test_point_in_time_join(fact, sk, table):
    d = dim(table)
    lo = pd.Series(date_int(d.effective_from), index=d[sk])
    hi = pd.Series(date_int(d.effective_to), index=d[sk])
    keys = fact[sk].to_numpy()
    assert ((fact.date_key.to_numpy() >= lo.loc[keys].to_numpy()) &
            (fact.date_key.to_numpy() <= hi.loc[keys].to_numpy())).all()


def test_spend_tier_by_year_has_three_bands(customers):
    tiers = set(customers.spend_tier)
    assert {"Low", "Medium", "High"} <= tiers


@pytest.fixture(scope="module")
def sample_users(fact, customers):
    users = customers.set_index("customer_sk").user_id
    merch = dim("dim_merchant").set_index("merchant_sk").merchant_id
    f = fact.copy()
    f["user_id"] = users.loc[f.customer_sk].to_numpy()
    rng = np.random.default_rng(7)
    pick = rng.choice(f.user_id.unique(), 40, replace=False)
    s = f[f.user_id.isin(pick)].copy()
    s["merchant_id"] = merch.loc[s.merchant_sk].to_numpy()
    s["ts"] = (pd.to_datetime(s.date_key.astype(str), format="%Y%m%d")
               + pd.to_timedelta(s.time_key // 100, unit="h") + pd.to_timedelta(s.time_key % 100, unit="m"))
    return s.sort_values(["user_id", "ts", "prior_txn_count"]).reset_index(drop=True)


def test_prior_count_grows_by_one(sample_users):
    d = sample_users.groupby("user_id").prior_txn_count.diff().dropna()
    assert (d == 1).all()


def test_txn_count_24h_recomputed(sample_users):
    s = sample_users[sample_users.ts >= "2015-01-02"]
    for uid, g in sample_users.groupby("user_id"):
        t = g.ts.to_numpy()
        lo = np.searchsorted(t, t - np.timedelta64(86400, "s"), side="left")
        hi = np.searchsorted(t, t - np.timedelta64(1, "s"), side="right")
        expect = pd.Series(hi - lo, index=g.index)
        idx = s.index.intersection(g.index)
        assert (expect.loc[idx] == g.txn_count_24h.loc[idx]).all(), uid


def test_minutes_since_last_recomputed(sample_users):
    for _, g in sample_users.groupby("user_id"):
        diff = (g.ts.diff().dt.total_seconds() // 60).iloc[1:]
        assert (diff.astype(int).to_numpy() == g.minutes_since_last_txn.iloc[1:].to_numpy()).all()


def test_new_merchant_flag_consistent_with_history(sample_users):
    for _, g in sample_users.groupby("user_id"):
        first_seen = g.groupby("merchant_id").ts.transform("min")
        seen_before = g.ts > first_seen
        assert (g.is_new_merchant[seen_before] == 0).all()


def test_zscore_missing_without_history(sample_users):
    assert sample_users.loc[sample_users.prior_txn_count < 5, "amount_zscore"].isna().all()


def test_no_feature_is_a_copy_of_the_label():
    from common import load, feature_sets
    df, ctx = load(str(DWH))
    cols = feature_sets(ctx)["C +behavior +context"]
    y = df.is_fraud.to_numpy(np.float32)
    corr = {c: abs(np.corrcoef(df[c].to_numpy(np.float32), y)[0, 1]) for c in cols}
    assert max(corr.values()) < 0.5, sorted(corr.items(), key=lambda kv: kv[1])[-3:]
    merchant_cols = " ".join(dim("dim_merchant").columns)
    assert "fraud" not in merchant_cols
