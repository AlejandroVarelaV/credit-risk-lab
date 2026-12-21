"""IFRS 9 staging at a reporting date. Pure functions of the columns of mart_ecl_portfolio and the scorecard PDs.

  Stage 3: in an open default episode (the Phase 1 definition).
  Stage 2: not stage 3, and any of
    - dpd30:     status 01 or 02 (30 to 89 days past due);
    - sicr:      12-month scorecard PD >= sicr_pd_ratio x the PD at the loan's first December snapshot, and at least sicr_pd_increase higher
                 (not applicable when the first December snapshot is the reporting date);
    - probation: an episode cured 0 to probation_months months before the reporting date.
  Stage 1: everything else.

Trigger flags are kept apart, so "alone" and "overlapping" counts come from the same columns. A status that is neither two digits nor RA fails.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TRIGGERS = ("dpd30", "sicr", "probation")
LETTER = {"dpd30": "D", "sicr": "S", "probation": "P"}


def check_status(status: pd.Series) -> None:
    ok = status.astype("string").str.fullmatch(r"[0-9]{2}|RA").fillna(False)
    if not bool(ok.all()):
        raise ValueError(f"{int((~ok).sum())} rows hold a delinquency status that is neither two digits nor RA")


def stage(df: pd.DataFrame, p: dict) -> pd.DataFrame:
    """df needs: status, n_open_episodes, t_idx, last_cure_idx, first_dec_idx, pd_now, pd_first. Returns the trigger flags and the stage."""
    check_status(df["status"])
    if int((df["n_open_episodes"] > 1).sum()):
        raise ValueError("a loan has more than one open default episode at the reporting date")
    out = pd.DataFrame(index=df.index)
    out["stage3"] = df["n_open_episodes"] > 0
    out["dpd30"] = df["status"].astype("string").isin(p["dpd_status_stage2"]).to_numpy()
    has_ref = (df["first_dec_idx"] < df["t_idx"]).to_numpy()
    now, first = df["pd_now"].to_numpy("float64"), df["pd_first"].to_numpy("float64")
    with np.errstate(invalid="ignore"):
        out["sicr"] = has_ref & (now >= p["sicr_pd_ratio"] * first) & (now - first >= p["sicr_pd_increase"])
    since = (df["t_idx"] - df["last_cure_idx"]).to_numpy("float64")
    out["probation"] = (since >= 0) & (since <= p["probation_months"])      # NaN (never cured) compares False
    out["sicr_applicable"] = has_ref
    out["stage"] = np.where(out["stage3"], 3, np.where(out[list(TRIGGERS)].any(axis=1), 2, 1)).astype("int8")
    return out


def trigger_set(flags: pd.DataFrame) -> pd.Series:
    """'D', 'S', 'P', 'DS', ... for stage 2 loans, 'none' otherwise; letters always in the order D, S, P."""
    letters = sum((flags[t].map({True: LETTER[t], False: ""}) for t in TRIGGERS), start=pd.Series("", index=flags.index))
    return letters.where(flags["stage"] == 2, "none")
