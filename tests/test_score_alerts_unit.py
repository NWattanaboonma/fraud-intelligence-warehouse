import numpy as np
import pandas as pd
import pytest

from score_alerts import budget_curve, describe, top_per_day


def test_describe_reads_like_a_reason():
    assert describe("is_new_merchant", 1) == "first time at this merchant"
    assert describe("distance_from_home_km", 1234.4) == "1,234 km from home"
    assert describe("hour", 7) == "at 07:00"
    assert describe("cat_Lodging", 1) == "category Lodging"
    assert describe("err_bad_pin", 1) == "error: bad pin"


def test_top_per_day_ranks_inside_each_day():
    te = pd.DataFrame({"date_key": [20180101] * 4 + [20180102] * 3})
    s = np.array([.1, .9, .5, .7, .3, .8, .2])
    top = top_per_day(te, s, n=2)
    assert len(top) == 4
    assert top.loc[top["rank"] == 1, "score"].tolist() == [.9, .8]
    assert set(top.groupby("date_key").size()) == {2}


def test_budget_curve_by_hand():
    rows = pd.DataFrame({"date_key": [1, 1, 2, 2], "rank": [1, 2, 1, 2], "is_fraud": [1, 0, 0, 1]})
    c = budget_curve(rows, np.array([1, 0, 0, 1, 1, 0])).set_index("alerts_per_day")
    assert c.loc[1, "caught"] == 1 and c.loc[1, "recall"] == pytest.approx(1 / 3)
    assert c.loc[2, "precision"] == pytest.approx(2 / 4) and c.loc[2, "recall"] == pytest.approx(2 / 3)
