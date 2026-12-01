from decimal import Decimal

import pytest

COLS = ["user", "card", "year", "month", "day", "time", "amount", "use_chip", "merchant_name",
        "merchant_city", "merchant_state", "zip", "mcc", "errors", "is_fraud"]


def raw(user, year, amount="$10.00", chip="Swipe Transaction", city="La Verne", state="CA",
        zip_="91750.0", errors=None, fraud="No", time="09:15", merchant="111"):
    return (str(user), "0", str(year), "3", "4", time, amount, chip, merchant, city, state, zip_, "5411",
            errors, fraud)


@pytest.fixture(scope="module")
def cleaned(spark, staging):
    rows = [
        raw(1, 2016),
        raw(1, 2016),
        raw(1, 2016, errors="Bad PIN"),
        raw(2, 2016, chip="Online Transaction", city="ONLINE", state=None, zip_=None),
        raw(3, 2016, chip="Chip Transaction", city="ONLINE", state=None, zip_=None),
        raw(4, 2016, city="Rome", state="Italy", zip_=None, fraud="Yes"),
        raw(5, 2016, zip_="501.0", errors="Bad PIN,Bad CVV", amount="$1,234.50"),
        raw(6, 2020),
        raw(7, 2013),
        raw(8, 2014),
        raw(9, 2016, amount="$-77.00", time="9:05"),
    ]
    df = spark.createDataFrame(rows, COLS)
    log = staging.EtlLog("test")
    out = staging.clean_transactions(df, log)
    return {r["user_id"]: r for r in out.collect()}, log, out.count()


def test_money_strips_dollar_and_comma(spark, staging):
    df = spark.createDataFrame([("$1,234.50",), ("$-77.00",)], ["amount"])
    assert [r[0] for r in df.select(staging.money("amount")).collect()] == [Decimal("1234.50"), Decimal("-77.00")]


def test_year_window_keeps_history_and_drops_2013_2020(cleaned):
    rows, _, _ = cleaned
    assert 6 not in rows and 7 not in rows
    assert rows[8]["is_history"] == 1
    assert rows[2]["is_history"] == 0


def test_exact_duplicate_removed_and_logged(cleaned):
    _, log, n = cleaned
    steps = {r[1]: r for r in log.rows}
    assert steps["tx_filter_years"][2] == 11 and steps["tx_filter_years"][3] == 9
    assert steps["tx_drop_exact_duplicates"][4] == 1
    assert n == 8


def test_near_duplicate_flagged_not_deleted(spark, staging):
    df = spark.createDataFrame([raw(1, 2016), raw(1, 2016, errors="Bad PIN")], COLS)
    out = staging.clean_transactions(df, staging.EtlLog("t")).collect()
    assert len(out) == 2 and all(r["is_possible_dup"] == 1 for r in out)


def test_missing_state_imputed_by_cause(cleaned):
    rows, _, _ = cleaned
    assert rows[2]["merchant_state"] == "ONLINE"
    assert rows[3]["merchant_state"] == "ONLINE"
    assert rows[1]["merchant_state"] == "CA"


def test_channel_conflict_flagged(cleaned):
    rows, _, _ = cleaned
    assert rows[3]["is_channel_conflict"] == 1
    assert rows[2]["is_channel_conflict"] == 0


def test_foreign_merchant_flag(cleaned):
    rows, _, _ = cleaned
    assert rows[4]["is_foreign"] == 1 and rows[1]["is_foreign"] == 0


def test_zip_float_fixed_and_padded(cleaned):
    rows, _, _ = cleaned
    assert rows[1]["merchant_zip"] == "91750"
    assert rows[5]["merchant_zip"] == "00501"
    assert rows[2]["merchant_zip"] is None


def test_error_field_split_into_flags(cleaned):
    rows, _, _ = cleaned
    assert rows[5]["err_bad_pin"] == 1 and rows[5]["err_bad_cvv"] == 1 and rows[5]["err_bad_zipcode"] == 0


def test_label_amount_timestamp_types(cleaned):
    rows, _, _ = cleaned
    assert rows[4]["is_fraud"] == 1 and rows[1]["is_fraud"] == 0
    assert rows[5]["amount"] == Decimal("1234.50")
    assert rows[9]["is_refund"] == 1
    assert rows[9]["txn_ts"].strftime("%Y-%m-%d %H:%M") == "2016-03-04 09:05"
