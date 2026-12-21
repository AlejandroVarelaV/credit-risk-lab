"""Realised LGD: hand-written expected values for signs, floor, cap, discounting, the balance rules, the sample and publication."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from crl import config, publish
from crl.lgd import cashflow, realised, report_text, sample
from crl.lgd.build import extract

NAN = float("nan")
P = config.load_params("fixture")["lgd"]


def one(ead=100000.0, removal=100000.0, nsp=-60000.0, mi=NAN, non_mi=NAN, expenses=5000.0, rate=6.0, months=0, addon=0.0):
    return float(cashflow.raw_lgd(ead, removal, nsp, mi, non_mi, expenses, rate, months, addon))


def test_signs_recoveries_reduce_and_expenses_raise_the_loss():
    assert one() == pytest.approx((100000 - 60000 + 5000) / 100000)
    assert one(mi=-10000, non_mi=-1000) == pytest.approx(0.34)


def test_a_field_with_the_other_sign_is_kept_as_filed():
    assert one(mi=2000) == pytest.approx(0.47)          # lowers the recovery
    assert one(expenses=-5000) == pytest.approx(0.35)   # lowers the loss


def test_discounting_by_hand():
    # 12% a year is 1% a month: two months
    assert one(rate=12.0, months=2) == pytest.approx((100000 - 60000 / 1.0201 + 5000 / 1.0201) / 100000)
    assert one(rate=12.0, months=0) == one()
    # the add-on of 5 points: 17% a year
    assert one(rate=12.0, months=2, addon=5.0) == pytest.approx(1 - 55000 / (1 + 0.17 / 12) ** 2 / 100000)
    assert one(rate=12.0, months=2, addon=5.0) > one(rate=12.0, months=2)


def test_floor_and_cap():
    raw = np.array([one(nsp=-120000), one(expenses=80000), one()])
    assert raw == pytest.approx([-0.15, 1.2, 0.45])
    assert cashflow.floored(raw) == pytest.approx([0.0, 1.2, 0.45])
    assert cashflow.target(raw) == pytest.approx([0.0, 1.0, 0.45])


def test_balance_paid_down_counts_as_a_recovery_and_capitalised_excess_does_not():
    assert one(removal=90000) == pytest.approx(0.35)
    assert one(removal=130000) == one()
    assert one(removal=90000, rate=12.0, months=2) == pytest.approx(1 - 65000 / 1.0201 / 100000)


def test_a_missing_required_component_fails():
    for kw in ({"nsp": NAN}, {"expenses": NAN}, {"removal": NAN}, {"rate": NAN}, {"ead": 0.0}):
        with pytest.raises(ValueError):
            one(**kw)


@pytest.mark.parametrize("outcome,status,expected", [
    ("cured", "not_applicable", "cured"), ("prepaid", "not_applicable", "prepaid"), ("liquidated", "observed", "liquidated"),
    ("liquidated", "true_zero", "liquidated"), ("liquidated", "too_recent", "excl_too_recent"),
    ("liquidated", "suspect_zero", "excl_suspect_zero"), ("liquidated", "missing_components", "excl_missing_components"),
    ("cured", "defect", "excl_defect"), ("liquidated", "defect", "excl_defect"), ("censored", "not_applicable", "excl_censored"),
    ("unresolved", "not_applicable", "excl_unresolved"),
])
def test_sample_category(outcome, status, expected):
    assert sample.category(outcome, status) == expected


@pytest.mark.parametrize("outcome,status", [("sold", "observed"), ("liquidated", "new_status"), ("cured", "observed")])
def test_unknown_category_fails(outcome, status):
    with pytest.raises(ValueError):
        sample.category(outcome, status)


def test_splits():
    loans = [f"X{i}" for i in range(500)]
    sides = {sample.split(dt.date(2009, 1, 1), i, P) for i in loans}
    assert sides == {"dev_train", "dev_holdout"}
    assert all(sample.split(dt.date(2009, 1, 1), i, P) == sample.split(dt.date(2012, 12, 1), i, P) for i in loans)
    assert sample.split(dt.date(2006, 12, 1), "X", P) == "before_dev"
    assert sample.split(dt.date(2013, 1, 1), "X", P) == sample.split(dt.date(2013, 12, 1), "X", P) == "gap"
    assert sample.split(dt.date(2014, 1, 1), "X", P) == sample.split(dt.date(2018, 12, 1), "X", P) == "oot"
    with pytest.raises(ValueError):
        sample.split(dt.date(2019, 1, 1), "X", P)


@pytest.fixture(scope="module")
def rows(fx):
    extract("fixture", fx)
    return realised.load("fixture", fx)


# hand-written from fixture/cases.py; 1.005 is one month at 6% a year
EXPECTED = {
    # capitalised: first default 201003 (balance 200000 * (1 - 0.0025 * 48) = 176000) of a merged chain liquidated 201106, 15 months;
    # removal UPB 180000 is 4000 above the balance and is ignored. Recoveries 150000 + 20000 + 500, expenses 12000.
    "redefault7": 1 - (170500 - 12000) / 1.005**15 / 176000,
    # paid down: default 201403 (balance 200000 * (1 - 0.0025 * 96) = 152000), liquidated 201405; removal UPB 150000, so 2000 was paid
    # down and counts as a recovery on top of 100000 + 25000 + 1000; expenses 8000.
    "zb03": 1 - (126000 + 2000 - 8000) / 1.005**2 / 152000,
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_fixture_case_lgd(rows, ids, name):
    got = rows[(rows["loan_id"] == ids[name]) & (rows["category"] == "liquidated")]
    assert list(got["raw"]) == [pytest.approx(EXPECTED[name])]


def test_cured_and_prepaid_are_zero_and_excluded_have_no_lgd(rows, ids):
    for name, cat in (("cure3", "cured"), ("prepay_in_default", "prepaid")):
        r = rows[rows["loan_id"] == ids[name]]
        assert list(r["category"]) == [cat] and list(r["lgd"]) == [0.0]
    r = rows[~rows["category"].isin(sample.INCLUDED)]
    assert len(r) and r["lgd"].isna().all()


def test_publication_of_the_fixture_keeps_the_rule(rows):
    pub = realised.publication(rows, config.load_params("fixture")["max_episodes_per_loan"], P)
    assert publish.check(pub) == []
    for k, v in pub["ead"].items():
        assert v is None or pub["cells"][k]["m"] is None
    for y in pub["stats"]["by_year"]:
        assert pub["loans"].get(f"sample.y.{y}", pub["cells"][f"sample.y.{y}"]["v"] or publish.MIN_CELL) >= publish.MIN_CELL


def test_the_equations_linking_to_phase_1_add_up(rows):
    """Built for real data only (the fixture has no Phase 1 publication), so their sums are checked here."""
    c = realised.cells_of(rows, config.load_params("fixture")["max_episodes_per_loan"], P, link=True)
    assert "lgd.liquidated.loss" in c.values and len(c.relations) > 50
    for total, parts in c.relations:
        assert c.values[total] == sum(c.values[p] for p in parts), total


def test_a_hidden_amount_cannot_be_derived_from_totals():
    values = {"t": 100.0, "a": 10.0, "b": 40.0, "c": 50.0, "z": 0.0}
    hidden = publish.amounts_hidden(values, {"a", "z"}, [["t", ["a", "b", "c", "z"]]])
    assert "a" in hidden and len(hidden) == 2 and "z" not in hidden


def test_what_phase_1_published_cannot_be_subtracted_from_the_lgd_file():
    """Every LGD count Phase 1 shows must be inside lgd_realised.json, tied by an equation, so that its check sees both publications."""
    reports = config.ROOT / "reports" / "json"
    old = json.loads((reports / "phase1_checks.json").read_text())["cells"]
    new = json.loads((reports / "lgd_realised.json").read_text())
    linked = {c for total, parts in new["relations"] for c in (total, *parts)}
    same = {c: c for c in ["lgd.liquidated.loss", "lgd.liquidated.defect", "lgd.other.defect", *[f"out.{o}" for o in realised.OUTCOMES]]}
    same["out.liquidated"] = "lgd.liquidated.all"     # Phase 1 name of the same count
    for cid, before in same.items():
        if old[before]["m"] is None:
            assert cid in linked and new["cells"][cid]["v"] == old[before]["v"], cid
    for y in realised.LINK_YEARS:
        for o in ("liquidated", "prepaid", "cured", "censored_unresolved"):
            assert f"dis.{y}.all.{o}" in linked
    assert publish.check(new) == []


def test_severity_by_insurance_keeps_missing_apart_and_blanks_small_cells():
    liq = pd.DataFrame({"mi_pct": [0.0] * 60 + [25.0] * 40 + [np.nan] * 5, "updated_ltv": [50.0] * 30 + [90.0] * 30 + [90.0] * 45,
                        "lgd": 0.4, "ebal": 1.0, "loan_id": [f"g{i}" for i in range(105)]})
    out = realised.mi_severity(liq, [60, 80, 100, 120, 140])
    assert out["unknown"][2] is None and out["yes"][2]["mean"] == pytest.approx(0.4)
    assert sum(v is None for v in (out["no"][0], out["no"][2])) == 1     # one small cell alone: a second one is blanked with it
    assert list(realised.mi_group(liq["mi_pct"])[[0, 60, 100]]) == ["no", "yes", "unknown"]


@pytest.mark.parametrize(("none", "insured", "expected"), [
    ([0.3, 0.4, 0.5], [0.2, 0.2, 0.2], "consistent with mortgage insurance recoveries offsetting LTV"),
    ([0.4, 0.5, 0.49], [0.3, 0.3, 0.3], "only in part"),
    ([0.5, 0.52, 0.5], [0.4, 0.4, 0.39], "does not show it offsetting"),
    ([0.3, 0.4, 0.5], [0.2, 0.3, 0.4], "does not show it offsetting"),
])
def test_the_insurance_sentence_follows_the_table(none, insured, expected):
    severity = {"no": [{"mean": v} for v in none], "yes": [{"mean": v} for v in insured]}
    assert expected in report_text.mi_reading(severity, ["low", "mid", "high"])


def test_a_bucket_missing_in_one_group_still_counts_for_the_other():
    severity = {"no": [{"mean": 0.3}, {"mean": 0.5}, {"mean": 0.5}], "yes": [None, {"mean": 0.3}, {"mean": 0.3}]}
    text = report_text.mi_reading(severity, ["low", "mid", "high"])
    assert "30.0% (low) to 50.0%" in text and "No insured mean is shown for low" in text
