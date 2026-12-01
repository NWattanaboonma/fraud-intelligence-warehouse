import numpy as np
import pytest
from xgboost import XGBClassifier

from common import SEED, evaluate, feature_sets, load, split
from conftest import DWH

pytestmark = pytest.mark.skipif(not (DWH / "fact_transaction").exists(), reason="warehouse parquet not found")


@pytest.fixture(scope="module")
def data():
    df, ctx = load(str(DWH))
    tr, te = split(df)
    return tr, te, feature_sets(ctx)["C +behavior +context"]


def fit_score(x_tr, y_tr, x_te):
    m = XGBClassifier(n_estimators=150, max_depth=6, learning_rate=0.1, tree_method="hist",
                      scale_pos_weight=(y_tr == 0).sum() / max((y_tr == 1).sum(), 1),
                      random_state=SEED, n_jobs=-1)
    m.fit(x_tr, y_tr)
    return m.predict_proba(x_te)[:, 1]


def test_shuffled_labels_score_near_random(data):
    tr, te, cols = data
    y = np.random.default_rng(SEED).permutation(tr.is_fraud.to_numpy())
    s = fit_score(tr[cols].to_numpy(np.float32), y, te[cols].to_numpy(np.float32))
    base = te.is_fraud.mean()
    assert evaluate(te.is_fraud.to_numpy(), s)["PR-AUC"] < 3 * base


def test_real_labels_beat_random_by_far(data):
    tr, te, cols = data
    s = fit_score(tr[cols].to_numpy(np.float32), tr.is_fraud.to_numpy(), te[cols].to_numpy(np.float32))
    assert evaluate(te.is_fraud.to_numpy(), s)["PR-AUC"] > 50 * te.is_fraud.mean()
