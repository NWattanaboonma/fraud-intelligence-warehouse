import numpy as np
import pandas as pd
import pytest

from common import evaluate, lookup, split, top_k


def test_lookup_maps_keys():
    table = pd.DataFrame({"k": [1, 3], "v": [10, 30]})
    assert list(lookup(np.array([3, 1, 3]), table, "k", "v", np.int16)) == [30, 10, 30]


def test_top_k_precision_and_recall():
    y = np.array([1, 0, 1, 0, 0, 1])
    s = np.array([0.9, 0.8, 0.7, 0.1, 0.2, 0.05])
    p, r = top_k(y, s, k=3)
    assert p == pytest.approx(2 / 3) and r == pytest.approx(2 / 3)


def test_evaluate_perfect_and_random():
    y = np.array([0] * 98 + [1] * 2)
    perfect = evaluate(y, y.astype(float))
    assert perfect["PR-AUC"] == pytest.approx(1.0) and perfect["ROC-AUC"] == pytest.approx(1.0)
    rng = np.random.default_rng(0)
    y = (rng.random(200_000) < 0.01).astype(int)
    rand = evaluate(y, rng.random(len(y)))
    assert rand["PR-AUC"] < 0.02 and abs(rand["ROC-AUC"] - 0.5) < 0.02


def test_split_is_temporal_and_keeps_every_fraud():
    rng = np.random.default_rng(1)
    n = 50_000
    df = pd.DataFrame({"year": rng.integers(2015, 2020, n), "is_fraud": (rng.random(n) < 0.01).astype(int)})
    tr, te = split(df, neg_frac=0.1)
    assert tr.year.max() <= 2017 and te.year.min() >= 2018
    assert tr.is_fraud.sum() == df[df.year <= 2017].is_fraud.sum()
    assert len(te) == (df.year >= 2018).sum()
