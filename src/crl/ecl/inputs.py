"""Loan-level inputs of the ECL engine at the reporting date (data/ecl/, git-ignored): staged portfolio, LGD inputs, curves, satellite, scenarios."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from crl import config
from crl.ecl import scenarios
from crl.ecl.engine import BANDS
from crl.ecl.portfolio import ecl_dir

MART_COLUMNS = ["loan_id", "t_idx", "updated_ltv", "ltv", "fico", "mi_pct", "orig_rate_check", "orig_spread", "occupancy", "purpose",
                "property_type", "state", "modified_flag", "first_pay_idx"]


def portfolio(profile: str) -> pd.DataFrame:
    """Stage 1-3 loans at the reporting date with every column the engine needs."""
    p = config.load_params(profile)["ecl"]
    t0 = config.ym_to_idx(p["report_date"])
    staged = pd.read_parquet(ecl_dir(profile) / "staged.parquet")
    staged = staged[staged["t_idx"] == t0].drop(columns=["orig_rate_check"], errors="ignore")
    mart = pd.read_parquet(ecl_dir(profile) / "mart_ecl_portfolio.parquet", columns=MART_COLUMNS)
    mart = mart[mart["t_idx"] == t0]
    rows = staged.merge(mart, on=["loan_id", "t_idx"], how="left", validate="one_to_one")
    rows = rows.merge(open_starts(profile, t0), on="loan_id", how="left")
    if int((rows["stage"] == 3).sum()) != int(rows.loc[rows["stage"] == 3, "open_start_idx"].notna().sum()):
        raise ValueError("a stage 3 loan has no open episode start")
    rows["rate"] = rows["current_rate"].fillna(rows["orig_rate_check"])
    if rows["rate"].isna().any():
        raise ValueError(f"{int(rows['rate'].isna().sum())} loans have neither a current nor an original rate")
    rows["rate_m"] = rows["rate"] / 100 / 12
    rem = rows["remaining_months"].fillna(rows["orig_term"] - rows["months_since_first_payment"])
    rows["n_months"] = rem.clip(lower=p["min_remaining_months"], upper=12 * p["horizon_cap_years"]).astype("float64")
    rows["band"] = np.minimum(np.maximum(rows["months_since_first_payment"], 0) // 12, BANDS - 1).astype("int64")
    rows["ead"] = rows["ead"].astype("float64")
    rows["z"] = rows["z_now"].astype("float64")
    return rows.sort_values("loan_id").reset_index(drop=True)


def open_starts(profile: str, t0: int) -> pd.DataFrame:
    pth = config.paths(profile)
    con = config.connect(pth["db"], pth["tmp"] / "duck", read_only=True)
    df = con.execute(f"select loan_id, max(start_idx) as open_start_idx from int_default_episodes where start_idx <= {t0} "
                     f"and (end_idx is null or end_idx > {t0}) group by loan_id").df()
    con.close()
    return df


def curves(profile: str) -> dict:
    c = json.loads((ecl_dir(profile) / "curves.json").read_text())
    return {"gamma": np.array(c["year_adjusted"]["log_odds"]), "prepay": np.array([b["prepay"] for b in c["bands"]]),
            "raw_hazard": np.array([b["hazard"] for b in c["bands"]]), "adjusted_hazard": np.array(c["year_adjusted"]["adjusted_hazard"]), "raw": c}


def satellite(profile: str) -> dict:
    return json.loads((ecl_dir(profile) / "satellite.json").read_text())["fit"]


def scenario_frame() -> pd.DataFrame:
    return scenarios.load()[0]
