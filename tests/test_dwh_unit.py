import datetime as dt
from decimal import Decimal

import pytest
from pyspark.sql import functions as F

USER_COLS = ["user_id", "birth_year", "person_hash", "gender", "city", "state", "zipcode", "latitude",
             "longitude", "yearly_income", "total_debt", "fico_score", "num_credit_cards"]


def users(spark, rows):
    full = [(u, b, "h", "F", "X", "CA", "91750", 34.0, -117.0, 50000.0, 0.0, 700, 2) for u, b in rows]
    return spark.createDataFrame(full, USER_COLS)


def tx_rows(spark, rows):
    return spark.createDataFrame(rows, ["user_id", "year", "amount"]) \
        .withColumn("amount", F.col("amount").cast("decimal(14,2)"))


@pytest.fixture(scope="module")
def customers(spark, build):
    u = users(spark, [(1, 1980), (2, 1980), (3, 1980)])
    t = tx_rows(spark, [(1, 2014, 9000), (2, 2014, 10), (3, 2014, 500),
                        (1, 2015, 10), (2, 2015, 9000), (3, 2015, 500),
                        (1, 2016, 10), (2, 2016, 10), (3, 2016, 500)])
    return build.build_dim_customer(u, t).toPandas()


def test_scd2_first_year_is_new(customers):
    first = customers[customers.version == 1]
    assert set(first.spend_tier) == {"New"}


def test_scd2_tier_uses_previous_year_spend(customers):
    u1 = customers[customers.user_id == 1].sort_values("version")
    assert list(u1.spend_tier) == ["New", "High", "Low"]
    assert u1.iloc[1].effective_from == dt.date(2015, 1, 1)
    assert u1.iloc[1].effective_to == dt.date(2015, 12, 31)


def test_scd2_versions_contiguous_and_one_current(customers):
    for _, g in customers.groupby("user_id"):
        g = g.sort_values("version")
        assert g.is_current.sum() == 1 and g.iloc[-1].effective_to == dt.date(9999, 12, 31)
        assert g.iloc[0].effective_from == dt.date(1900, 1, 1)
        for a, b in zip(g.itertuples(), g.iloc[1:].itertuples()):
            assert b.effective_from == a.effective_to + dt.timedelta(days=1)


def test_scd2_unchanged_years_collapse(customers):
    u3 = customers[customers.user_id == 3]
    assert len(u3) <= 3
    assert customers.customer_sk.is_unique


def test_card_scd2_pin_change(spark, build):
    cols = ["user_id", "card_index", "year_pin_last_changed", "acct_open_date", "card_brand", "card_type",
            "card_number_hash", "has_chip", "cards_issued", "credit_limit", "expires_date"]
    rows = [(1, 0, 2016, dt.date(2010, 5, 1), "Visa", "Debit", "h", 1, 1, Decimal("100.00"), dt.date(2022, 1, 31)),
            (1, 1, 2010, dt.date(2010, 5, 1), "Visa", "Debit", "h", 1, 1, Decimal("100.00"), dt.date(2022, 1, 31))]
    c = build.build_dim_card(spark.createDataFrame(rows, cols)).toPandas()
    changed = c[c.card_index == 0].sort_values("version")
    assert list(changed.pin_status) == ["Original PIN", "PIN Changed"]
    assert changed.iloc[0].effective_to == dt.date(2015, 12, 31)
    assert changed.iloc[1].effective_from == dt.date(2016, 1, 1)
    assert len(c[c.card_index == 1]) == 1 and c[c.card_index == 1].iloc[0].is_current == 1


def test_merchant_scd3_activity_levels(spark, build):
    tx = spark.createDataFrame(
        [(10, 5411, 2019, dt.datetime(2019, 1, 1))] * 12 + [(20, 5411, 2018, dt.datetime(2018, 1, 1))] * 150,
        ["merchant_id", "mcc", "year", "txn_ts"])
    mcc = spark.createDataFrame([(5411, "Grocery", "Food & Grocery")], ["mcc", "mcc_description", "mcc_category"])
    m = {r.merchant_id: r for r in build.build_dim_merchant(tx, mcc).collect()}
    assert (m[10].previous_activity_level, m[10].current_activity_level) == ("Dormant", "Medium")
    assert (m[20].previous_activity_level, m[20].current_activity_level) == ("High", "Dormant")
    assert m[10].activity_level_changed == 1
    assert "fraud" not in " ".join(build.build_dim_merchant(tx, mcc).columns)


def behavior_input(spark, rows):
    cols = ["user_id", "txn_ts", "merchant_id", "amount", "merchant_city", "merchant_state"]
    return spark.createDataFrame(rows, cols).withColumn("amount", F.col("amount").cast("decimal(14,2)"))


T0 = dt.datetime(2016, 3, 1, 8, 0)
SEQ = [
    (1, T0, 100, 10, "A", "CA"),
    (1, T0 + dt.timedelta(hours=1), 100, 12, "A", "CA"),
    (1, T0 + dt.timedelta(hours=2), 200, 11, "B", "CA"),
    (1, T0 + dt.timedelta(hours=25), 100, 9, "A", "CA"),
    (1, T0 + dt.timedelta(hours=50), 100, 10, "A", "CA"),
    (1, T0 + dt.timedelta(hours=60), 300, 500, "C", "ONLINE"),
]


@pytest.fixture(scope="module")
def behavior(spark, build):
    u = users(spark, [(1, 1980)])
    out = build.add_behavior_features(behavior_input(spark, SEQ), u)
    return out.orderBy("ts_sec").toPandas()


def test_prior_count_only_counts_the_past(behavior):
    assert list(behavior.prior_txn_count) == [0, 1, 2, 3, 4, 5]


def test_new_merchant_flag(behavior):
    assert list(behavior.is_new_merchant) == [1, 0, 1, 0, 0, 1]


def test_new_city_online_is_zero(behavior):
    assert list(behavior.is_new_city) == [1, 0, 1, 0, 0, 0]


def test_24h_window_excludes_current_and_includes_boundary(behavior):
    assert list(behavior.txn_count_24h) == [0, 1, 2, 2, 0, 1]


def test_minutes_since_last(behavior):
    assert behavior.minutes_since_last_txn.isna().iloc[0]
    assert list(behavior.minutes_since_last_txn.iloc[1:].astype(int)) == [60, 60, 1380, 1500, 600]


def test_zscore_needs_five_past_transactions(behavior):
    assert behavior.amount_zscore.iloc[:5].isna().all()
    past = [10, 12, 11, 9, 10]
    mean = sum(past) / 5
    sd = (sum((x - mean) ** 2 for x in past) / 4) ** 0.5
    assert abs(behavior.amount_zscore.iloc[5] - round((500 - mean) / sd, 3)) < 1e-6


def test_future_rows_do_not_change_past_features(spark, build):
    u = users(spark, [(1, 1980)])
    later = SEQ + [(1, T0 + dt.timedelta(hours=70), 999, 99999, "Z", "TX")]
    cols = ["prior_txn_count", "amount_zscore", "minutes_since_last_txn", "txn_count_24h",
            "is_new_merchant", "is_new_city"]
    a = build.add_behavior_features(behavior_input(spark, SEQ), u).orderBy("ts_sec").toPandas()[cols]
    b = build.add_behavior_features(behavior_input(spark, later), u).orderBy("ts_sec").toPandas()[cols]
    assert a.equals(b.iloc[: len(a)].reset_index(drop=True))


def test_haversine_one_degree_on_equator(spark, build):
    df = spark.createDataFrame([(0.0, 0.0, 0.0, 1.0)], ["a", "b", "c", "d"])
    km = df.select(build.haversine_km(F.col("a"), F.col("b"), F.col("c"), F.col("d"))).first()[0]
    assert abs(km - 111.2) < 0.2
