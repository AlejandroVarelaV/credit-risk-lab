"""Which episodes enter LGD estimation, and in which split. Pure functions of (outcome, loss_status, default date, loan id)."""
from __future__ import annotations

import datetime as dt

from crl.pd.extract import is_holdout_loan

INCLUDED = ["cured", "prepaid", "liquidated"]
EXCLUDED = ["excl_defect", "excl_too_recent", "excl_suspect_zero", "excl_missing_components", "excl_censored", "excl_unresolved",
            "excl_no_balance_or_rate"]
CATEGORIES = INCLUDED + EXCLUDED
SPLITS = ["dev_train", "dev_holdout", "oot", "gap", "before_dev"]
_NO_LOSS_STATUS = {"cured": "cured", "prepaid": "prepaid", "censored": "excl_censored", "unresolved": "excl_unresolved"}
_LIQUIDATED = {"observed": "liquidated", "true_zero": "liquidated", "too_recent": "excl_too_recent",
               "suspect_zero": "excl_suspect_zero", "missing_components": "excl_missing_components"}


def category(outcome: str, loss_status: str) -> str:
    """A defect excludes the episode whatever its outcome. An unknown value fails; it never falls into another group."""
    if outcome not in {*_NO_LOSS_STATUS, "liquidated"}:
        raise ValueError("unknown outcome in the LGD mart")
    if loss_status == "defect":
        return "excl_defect"
    if outcome == "liquidated" and loss_status in _LIQUIDATED:
        return _LIQUIDATED[loss_status]
    if outcome != "liquidated" and loss_status == "not_applicable":
        return _NO_LOSS_STATUS[outcome]
    raise ValueError("unknown combination of outcome and loss_status in the LGD mart")


def split(default_date: dt.date, loan_id: str, p: dict) -> str:
    """A loan is on one side of the development holdout for all its episodes."""
    d = default_date.isoformat()
    if p["dev_first_default"] <= d <= p["dev_last_default"]:
        return "dev_holdout" if is_holdout_loan(loan_id, p["seed"], p["holdout_share"]) else "dev_train"
    if p["oot_first_default"] <= d <= p["oot_last_default"]:
        return "oot"
    if d < p["dev_first_default"]:
        return "before_dev"
    if p["dev_last_default"] < d < p["oot_first_default"]:
        return "gap"
    raise ValueError("a default start month is after the out-of-time window")
