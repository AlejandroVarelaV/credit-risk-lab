"""Phase 3 two-stage LGD applied to the portfolio, with each loan's balance, updated LTV and house price features rolled forward.

A default in model year j is taken to happen in the middle of that year (month 12 (j - 1) + 6, or the last month before maturity). At that date:
  ebal                      contractual annuity balance
  updated_ltv               updated LTV at the reporting date x (balance / balance now) / (index then-lagged / index now-lagged)
  hpi_12m_change_*          12-month change of the national index (the scenario path is national; every state gets the same percentage changes)
  months_since_first_payment  age at the reporting date + months to the default
The index used at month idx is that of the quarter before (one quarter lag, as in the Phase 3 panel); after the last scenario quarter it stays flat.
Stage 3 loans: the model at the start of the open episode, with the balance and updated LTV of the reporting date (house prices moved to that date).
An undeclared category fails (crl.lgd.model.frame rules); a state outside the declared lists fails.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from crl import config
from crl.ecl.engine import YEARS, Path, balance_before
from crl.lgd import model


def load_models(profile: str) -> dict:
    return json.loads((config.data_root(profile) / "lgd" / "model.json").read_text())


def static_frame(rows: pd.DataFrame, params: dict) -> pd.DataFrame:
    """The loan-level LGD inputs that do not move, with every declared category checked and the foreclosure regime derived from the state."""
    lgd = params["lgd"]
    out = pd.DataFrame({"fico": rows["fico"], "orig_ltv": rows["ltv"], "mi_pct": rows["mi_pct"], "orig_rate": rows["orig_rate_check"],
                        "orig_spread": rows["orig_spread"], "occupancy": rows["occupancy"].astype("object"),
                        "purpose": rows["purpose"].astype("object"), "property_type": rows["property_type"].astype("object"),
                        "state": rows["state"].astype("object"), "modified_before_default": rows["modified_flag"].astype("float64")}).reset_index(drop=True)
    judicial, territories = set(lgd["judicial_states"]), set(lgd["unclassified_territories"])
    states = set(params["macro"]["states"])
    unknown = ~out["state"].isin(states | territories)
    if bool(unknown.any()):
        raise ValueError(f"{int(unknown.sum())} loans hold a state code that config/params.yml does not declare")
    out["foreclosure_regime"] = np.where(out["state"].isin(judicial), "judicial", np.where(out["state"].isin(territories), "unclassified", "power_of_sale"))
    for col, allowed in model.levels(params).items():
        values = out[col].astype("object")
        bad = int((values.notna() & ~values.isin(allowed)).sum())
        if bad:
            raise ValueError(f"{col}: {bad} loans hold a category that config/params.yml does not declare")
    for col in ("fico", "orig_ltv", "mi_pct", "orig_rate", "orig_spread"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    return out


def predict(models: dict, frame: pd.DataFrame, chunk: int = 400_000) -> np.ndarray:
    """Expected LGD = P(loss) x severity, in chunks."""
    out = np.empty(len(frame))
    for s in range(0, len(frame), chunk):
        part = frame.iloc[s:s + chunk]
        out[s:s + chunk] = model.score(models["loss"], part) * model.score(models["severity"], part)
    return out


def lgd_matrix(rows: pd.DataFrame, static: pd.DataFrame, path: Path, models: dict, t0: int, years: np.ndarray, chunk: int = 150_000) -> np.ndarray:
    """(loans, YEARS) expected LGD for the years each loan needs (`years`: count per loan); NaN beyond."""
    N = len(rows)
    b0, n = rows["ead"].to_numpy("float64"), rows["n_months"].to_numpy("float64")
    rm = rows["rate_m"].to_numpy("float64")
    upd0, msfp0 = rows["updated_ltv"].to_numpy("float64"), rows["months_since_first_payment"].to_numpy("float64")
    out = np.full((N, YEARS), np.nan, dtype="float32")
    q0 = t0 // 3 - 1
    h0 = float(path.level(np.array([q0]))[0])
    done = 0
    while done < N:
        stop, total = done, 0
        while stop < N and total + years[stop] <= chunk:
            total += years[stop]
            stop += 1
        stop = max(stop, done + 1)
        ny = years[done:stop]
        loan = np.repeat(np.arange(done, stop), ny)
        j = np.arange(ny.sum()) - np.repeat(np.cumsum(ny) - ny, ny)
        tau = np.minimum(12 * j + 6, np.maximum(n[loan] - 1, 0))
        bal = balance_before(b0[loan], rm[loan], n[loan], tau)
        qref = ((t0 + tau) // 3 - 1).astype("int64")
        h, h4 = path.level(qref), path.level(qref - 4)
        frame = static.iloc[loan].reset_index(drop=True)
        frame["ebal"] = bal
        frame["updated_ltv"] = upd0[loan] * (bal / b0[loan]) / (h / h0)
        frame["months_since_first_payment"] = msfp0[loan] + tau
        frame["hpi_12m_change_state"] = frame["hpi_12m_change_national"] = h / h4 - 1
        out[loan, j] = predict(models, frame).astype("float32")
        done = stop
    return out


def stage3_lgd(rows: pd.DataFrame, static: pd.DataFrame, path: Path, models: dict, t0: int) -> np.ndarray:
    """LGD of loans in an open default episode: features of the episode start, balance and house prices of the reporting date."""
    frame = static.reset_index(drop=True).copy()
    frame["ebal"] = rows["ead"].to_numpy("float64")
    frame["updated_ltv"] = rows["updated_ltv"].to_numpy("float64")
    frame["months_since_first_payment"] = (rows["months_since_first_payment"] - (t0 - rows["open_start_idx"])).to_numpy("float64")
    q0 = np.array([t0 // 3 - 1])
    change = float(path.level(q0)[0] / path.level(q0 - 4)[0] - 1)
    frame["hpi_12m_change_state"] = frame["hpi_12m_change_national"] = change
    return predict(models, frame)
