"""Model code on generated data: the fixture has too few LGD episodes to fit anything."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crl import config
from crl.lgd import model, validate

PARAMS = config.load_params("real")
CANDIDATES = PARAMS["lgd"]["candidates"]


def generated(n: int = 4000, seed: int = 7) -> pd.DataFrame:
    """Losses are likelier and deeper at high updated LTV; every other feature is noise."""
    rng = np.random.default_rng(seed)
    cats = model.levels(PARAMS)
    df = pd.DataFrame({c: rng.normal(size=n) for c in CANDIDATES if c not in model.CATEGORICAL})
    df["updated_ltv"] = rng.uniform(30, 180, n)
    df["modified_before_default"] = rng.integers(0, 2, n).astype(float)
    for c in model.CATEGORICAL:
        df[c] = rng.choice(cats[c][:3] if c == "state" else cats[c][:2], n)
    p_loss = 1 / (1 + np.exp(-(df["updated_ltv"] - 100) / 20))
    loss = rng.random(n) < p_loss
    df["raw"] = np.where(loss, np.clip(df["updated_ltv"] / 250 + rng.normal(0, 0.1, n), 0.01, 1.2), 0.0)
    df["lgd"] = df["raw"].clip(0, 1)
    df["split"] = rng.choice(["dev_train", "dev_holdout", "oot"], n, p=[0.6, 0.15, 0.25])
    df["year"] = np.where(df["split"] == "oot", 2015, 2009)
    df["category"] = "liquidated"
    df["ebal"] = 100000.0
    df["loan_id"] = [f"g{i // 2}" for i in range(n)]
    return df


def test_recovers_the_planted_driver_with_the_expected_signs():
    fitted, preds = model.fit_all(model.frame(generated(), PARAMS), PARAMS)
    for stage, sign in (("loss", -1), ("severity", 1)):
        fit = fitted[stage]["fit"]
        assert "updated_ltv" in fit["variables"]
        assert all(fit["coef"][v] * sign > 0 for v in fit["variables"])
    assert preds["el"].between(0, 1).all()
    np.testing.assert_allclose(preds["el"], preds["p_loss"] * preds["severity"])
    assert preds.groupby("bucket")["el"].mean().loc[5] > preds.groupby("bucket")["el"].mean().loc[0]


def test_out_of_time_rows_do_not_move_the_fit():
    df = generated()
    moved = df.copy()
    oot = moved["split"] == "oot"
    moved.loc[oot, ["raw", "lgd"]] = 0.0
    a, _ = model.fit_all(model.frame(df, PARAMS), PARAMS)
    b, _ = model.fit_all(model.frame(moved, PARAMS), PARAMS)
    assert a["loss"]["fit"]["coef"] == b["loss"]["fit"]["coef"]
    assert a["severity"]["fit"]["coef"] == b["severity"]["fit"]["coef"]
    assert a["benchmark"] == b["benchmark"]


def test_an_undeclared_category_fails_loudly():
    df = generated(200)
    df.loc[0, "occupancy"] = "X"
    with pytest.raises(ValueError, match="occupancy"):
        model.frame(df, PARAMS)


def test_a_declared_level_unseen_in_training_is_placed_and_recorded():
    fitted, _ = model.fit_all(model.frame(generated(), PARAMS), PARAMS)
    spec = fitted["loss"]["specs"]["state"]
    declared = model.levels(PARAMS)["state"]
    assert set(spec["unseen_in_training"]) == set(declared[3:])
    assert {c for b in spec["bins"] for c in b["cats"]} == set(declared)


def test_validation_on_generated_data():
    params = {**PARAMS, "lgd": {**PARAMS["lgd"], "bootstrap_resamples": 20}}
    df = model.frame(generated(), params)
    df.loc[df["split"] != "oot", "year"] = np.where(df.loc[df["split"] != "oot", "updated_ltv"] > 100, 2009, 2011)
    _, preds = model.fit_all(df, params)
    res = validate.results(df, preds, params)
    for split in validate.SPLITS:
        m = res["metrics"][split]["two_stage"]
        assert m["auc"]["ci"][0] <= m["auc"]["v"] <= m["auc"]["ci"][1]
        assert m["auc"]["v"] > 0.7
    d = res["downturn"]["decomposition"]["dw"]
    assert d["from_cure"] + d["from_severity"] == pytest.approx(d["difference"])
    down = preds[preds["year"].isin([2008, 2009, 2010])]
    assert d["lgd_down"] == pytest.approx(down["lgd"].mean())


def test_a_bucket_under_30_loans_is_blanked_with_a_second_one():
    rows = pd.DataFrame({"loan_idx": range(200), "bucket": [0] * 10 + [1] * 40 + [2] * 150, "lgd": 0.2, "el": 0.2, "bench_el": 0.2, "ebal": 1.0})
    out = validate.by_bucket(rows, 3, 5, 1)
    assert [out[b]["two_stage"]["dw"]["predicted"]["v"] is None for b in "012"] == [True, True, False]
