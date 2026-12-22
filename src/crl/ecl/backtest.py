"""Backtest of the ECL against the 12 months after the reporting date (2019): defaults overall and by grade, and loss on the defaults that resolved.

  python -m crl.memwatch ecl_backtest -- python -m crl.ecl.backtest --profile real     -> data/ecl/backtest.json

Predicted 12-month defaults = the sum of baseline year-1 PDs over stage 1 and 2 loans. Realised = loans of those stages with a default episode (Phase 1
definition, Phase 3 merge rule) that starts in the next 12 months. Realised LGD uses the Phase 3 cash flow formula; an episode that is not resolved
(still open, censored, a defect, liquidated too recently, suspect or missing components) has no realised LGD and is counted apart.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from crl import config
from crl.ecl import portfolio
from crl.ecl.portfolio import ecl_dir
from crl.lgd import cashflow, sample
from crl.pd import scorecard


def realised_lgd(eps: pd.DataFrame) -> pd.DataFrame:
    out = eps.copy()
    out["category"] = [sample.category(o, s) for o, s in zip(out["outcome"], out["loss_status"], strict=True)]
    out["lgd"] = np.where(out["category"].isin(["cured", "prepaid"]), 0.0, np.nan)
    liq = out["category"] == "liquidated"
    x = out[liq]
    columns = ("balance_at_default", "zb_removal_upb", "net_sales_proceeds", "mi_recoveries", "non_mi_recoveries", "total_expenses",
               "interest_rate_at_default", "months_to_resolution")
    args = [x[c].to_numpy("float64") for c in columns]
    out.loc[liq, "lgd"] = cashflow.target(cashflow.raw_lgd(*args))
    return out


def main(profile: str) -> None:
    if not (ecl_dir(profile) / "backtest_defaults.parquet").exists():
        portfolio.build_backtest_mart(profile)
    loans = pd.read_parquet(ecl_dir(profile) / "ecl_loans.parquet")
    eps = pd.read_parquet(ecl_dir(profile) / "backtest_defaults.parquet")
    risk = loans[loans["stage"].isin([1, 2])].reset_index(drop=True)
    # one episode per loan: the first to start (a loan cannot start two merged episodes inside 12 months, but be explicit)
    eps = eps.sort_values(["loan_id", "start_idx"]).drop_duplicates("loan_id")
    eps = realised_lgd(eps)
    eps = eps[eps["loan_id"].isin(risk["loan_id"])]
    risk["defaulted"] = risk["loan_id"].isin(eps["loan_id"])
    sc = json.loads((config.data_root(profile) / "pd" / "scorecard.json").read_text())
    risk["grade"] = scorecard.grade_of(risk["pd_long_run"].to_numpy(), sc["scale"]["edges"]) + 1
    res = {"at_risk_loans": int(len(risk)), "defaults": int(risk["defaulted"].sum()), "predicted_baseline": float(risk["pd1_baseline"].sum()),
           "predicted_adverse": float(risk["pd1_adverse"].sum()), "predicted_severely_adverse": float(risk["pd1_severely_adverse"].sum()),
           "predicted_long_run": float(risk["pd_long_run"].sum()), "predicted_baseline_intercept_2014_2017": float(risk["pd1_baseline_sens"].sum()),
           "grades": []}
    for g, part in risk.groupby("grade"):
        res["grades"].append({"grade": int(g), "loans": int(len(part)), "defaults": int(part["defaulted"].sum()),
                              "predicted_baseline": float(part["pd1_baseline"].sum()), "predicted_long_run": float(part["pd_long_run"].sum()),
                              "predicted_baseline_sens": float(part["pd1_baseline_sens"].sum()), "grade_pd_long_run": float(part["pd_long_run"].mean())})
    d = eps.merge(risk[["loan_id", "lgd1_baseline", "ead", "pd1_baseline"]], on="loan_id", how="left", validate="one_to_one")
    d["resolved"] = d["category"].isin(sample.INCLUDED)
    res["categories"] = {c: int((d["category"] == c).sum()) for c in sample.CATEGORIES if (d["category"] == c).any()}
    res["resolved"] = int(d["resolved"].sum())
    res["unresolved"] = int((~d["resolved"]).sum())
    r = d[d["resolved"]]
    bal = r["balance_at_default"].to_numpy()
    res["lgd"] = {"loans": int(len(r)), "realised_default_weighted": float(r["lgd"].mean()) if len(r) >= 30 else None,
                  "predicted_default_weighted": float(r["lgd1_baseline"].mean()) if len(r) >= 30 else None,
                  "realised_ead_weighted": float(np.average(r["lgd"], weights=bal)) if len(r) >= 30 else None,
                  "predicted_ead_weighted": float(np.average(r["lgd1_baseline"], weights=bal)) if len(r) >= 30 else None,
                  "realised_loss_usd": float((r["lgd"] * bal).sum()), "predicted_loss_same_loans_usd": float((r["lgd1_baseline"] * bal).sum()),
                  "balance_resolved_usd": float(bal.sum()),
                  "balance_unresolved_usd": float(d.loc[~d["resolved"], "balance_at_default"].sum())}
    res["predicted_12m_el_usd"] = float((risk["pd1_baseline"] * risk["lgd1_baseline"] * risk["ead"]).sum())
    res["realised_share_cured_or_prepaid"] = float(d["category"].isin(["cured", "prepaid"]).mean()) if len(d) else None
    (ecl_dir(profile) / "backtest.json").write_text(json.dumps(res, indent=1))
    print(f"backtest[{profile}]: {res['defaults']} defaults, predicted {res['predicted_baseline']:.0f}, "
          f"resolved {res['resolved']}, unresolved {res['unresolved']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
