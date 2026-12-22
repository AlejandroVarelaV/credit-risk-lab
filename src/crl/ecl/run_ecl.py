"""ECL by stage and scenario, probability-weighted ECL, the non-linearity gap, prepayment sensitivity and the PD term structure of an average loan.

  python -m crl.memwatch ecl_run -- python -m crl.ecl.run_ecl --profile real      -> data/ecl/ecl_results.json, data/ecl/ecl_loans.parquet

Stage 1: 12-month ECL (year 1). Stage 2: lifetime ECL. Stage 3: EAD x LGD (no discounting of the recovery period). The severely adverse LGD is scaled by
the smallest factor k >= 1 for which the default-weighted mean LGD of the portfolio (stage 1 year 1, stage 2 every year, stage 3 loans) reaches the
observed downturn LGD (Phase 3, default-weighted, 2008-2010 defaults).
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd

from crl import config
from crl.ecl import engine, inputs, lgd_roll
from crl.ecl.portfolio import ecl_dir

SCENARIOS = ["baseline", "adverse", "severely_adverse"]


def ecl_parts(rows: pd.DataFrame, lgd: np.ndarray, lgd3: np.ndarray, A: np.ndarray) -> dict:
    """ECL totals: stage 1 (12 months), stage 2 (lifetime), stage 3, and the lifetime ECL of every loan outside stage 3."""
    s1, s2, s3 = (rows["stage"].to_numpy() == s for s in (1, 2, 3))
    per_year = np.nan_to_num(lgd, nan=0.0) * A
    out = {"stage1": float(per_year[s1, 0].sum()), "stage2": float(per_year[s2].sum()), "stage3": float((rows.loc[s3, "ead"].to_numpy() * lgd3).sum()),
           "stage1_lifetime": float(per_year[s1].sum())}
    out["total"] = out["stage1"] + out["stage2"] + out["stage3"]
    out["lifetime_all"] = out["stage1_lifetime"] + out["stage2"] + out["stage3"]
    return out


def stage_loans(rows: pd.DataFrame) -> dict:
    return {str(s): {"loans": int((rows["stage"] == s).sum()), "ead": float(rows.loc[rows["stage"] == s, "ead"].sum())} for s in (1, 2, 3)}


def main(profile: str) -> None:
    t_start = time.time()
    params = config.load_params(profile)
    p = params["ecl"]
    t0 = config.ym_to_idx(p["report_date"])
    base_year = int(p["report_date"][:4])
    rows = inputs.portfolio(profile)
    cur, sat, frame = inputs.curves(profile), inputs.satellite(profile), inputs.scenario_frame()
    models = lgd_roll.load_models(profile)
    static = lgd_roll.static_frame(rows, params)
    live = (rows["stage"] != 3).to_numpy()
    r12 = rows[live].reset_index(drop=True)
    st12 = static[live].reset_index(drop=True)
    s3rows, s3static = rows[~live].reset_index(drop=True), static[~live].reset_index(drop=True)
    years = np.ceil(r12["n_months"].to_numpy() / 12).astype("int64").clip(1, engine.YEARS)
    target = json.loads((config.data_root(profile) / "lgd" / "results.json").read_text())["downturn"]["decomposition"]["dw"]["lgd_down"]
    res = {"profile": profile, "report_date": p["report_date"], "target_downturn_lgd": target, "stage_loans": stage_loans(rows),
           "weights": p["weights"], "scenarios": {}}
    base = {}
    for name in SCENARIOS:
        path = engine.Path(frame, name)
        m, m_lr = engine.macro_terms(path, sat, base_year, p["reversion_years"])
        t1 = time.time()
        W, A, H = engine.masses(r12["z"].to_numpy(), r12["ead"].to_numpy(), r12["rate_m"].to_numpy(), r12["n_months"].to_numpy(), r12["band"].to_numpy(),
                                m, cur["gamma"], cur["prepay"], engine.YEARS)
        lgd = lgd_roll.lgd_matrix(r12, st12, path, models, t0, years)
        lgd3 = lgd_roll.stage3_lgd(s3rows, s3static, path, models, t0)
        print(f"{name}: engine+LGD {time.time() - t1:.0f}s", flush=True)
        base[name] = {"path": path, "m": m, "m_lr": m_lr, "W": W, "A": A, "H": H, "lgd": lgd, "lgd3": lgd3}
    # severely adverse LGD scale
    sev = base["severely_adverse"]
    s1, s2 = (r12["stage"].to_numpy() == s for s in (1, 2))
    lg = np.concatenate([sev["lgd"][s1, 0], np.nan_to_num(sev["lgd"][s2]).ravel(), sev["lgd3"]])
    wt = np.concatenate([sev["W"][s1, 0], sev["W"][s2].ravel(), np.ones(len(sev["lgd3"]))])
    k = engine.scale_to_target(lg, wt, target)
    res["severe_scale"] = {"k": k, "mean_before": float((wt * lg).sum() / wt.sum()),
                           "mean_after": float((wt * np.minimum(1.0, k * lg)).sum() / wt.sum())}
    sev["lgd_raw"], sev["lgd3_raw"] = sev["lgd"], sev["lgd3"]
    sev["lgd"] = np.minimum(1.0, k * sev["lgd"])
    sev["lgd3"] = np.minimum(1.0, k * sev["lgd3"])
    loans = pd.DataFrame({"loan_id": rows["loan_id"], "stage": rows["stage"], "ead": rows["ead"]})
    for name, b in base.items():
        parts = scenario_parts(r12, s3rows, b)
        mean_lgd = {"stage1": float((b["W"][s1, 0] * b["lgd"][s1, 0]).sum() / b["W"][s1, 0].sum()),
                    "stage2": float((b["W"][s2] * np.nan_to_num(b["lgd"][s2])).sum() / b["W"][s2].sum()), "stage3": float(b["lgd3"].mean())}
        res["scenarios"][name] = {"ecl": parts, "mean_lgd": mean_lgd, "m": [float(x) for x in b["m"][:8]], "m_lr": b["m_lr"],
                                  "expected_defaults_12m": float(b["H"][:, 0].sum())}
    w = p["weights"]
    for key in ("stage1", "stage2", "stage3", "total", "lifetime_all", "stage1_lifetime"):
        res.setdefault("weighted", {})[key] = float(sum(w[n] * res["scenarios"][n]["ecl"][key] for n in SCENARIOS))
    res["weighted"]["non_linearity_gap"] = res["weighted"]["total"] - res["scenarios"]["baseline"]["ecl"]["total"]
    res["weighted"]["lifetime_gap"] = res["weighted"]["lifetime_all"] - res["scenarios"]["baseline"]["ecl"]["lifetime_all"]
    # prepayment sensitivity (the same LGD, the prepayment curve scaled)
    res["prepayment"] = {}
    for scale in (0.5, 1.0, 1.5):
        tot = {"total": 0.0, "lifetime_all": 0.0}
        per = {}
        for name in SCENARIOS:
            b = base[name]
            _, A, _ = engine.masses(r12["z"].to_numpy(), r12["ead"].to_numpy(), r12["rate_m"].to_numpy(), r12["n_months"].to_numpy(), r12["band"].to_numpy(),
                                    b["m"], cur["gamma"], cur["prepay"], engine.YEARS, scale=scale)
            parts = scenario_parts(r12, s3rows, b, A)
            per[name] = parts
            for key in tot:
                tot[key] += w[name] * parts[key]
        res["prepayment"][str(scale)] = {"weighted": tot, "scenarios": per}
    # sensitivity: the raw (calendar-year-mixed) seasoning curve instead of the year-adjusted one; same LGD, prepayment and macro terms
    raw_gamma = np.log(cur["raw_hazard"] / (1 - cur["raw_hazard"]))
    tot, per = {"total": 0.0, "lifetime_all": 0.0}, {}
    for name in SCENARIOS:
        b = base[name]
        _, A, _ = engine.masses(r12["z"].to_numpy(), r12["ead"].to_numpy(), r12["rate_m"].to_numpy(), r12["n_months"].to_numpy(), r12["band"].to_numpy(),
                                b["m"], raw_gamma, cur["prepay"], engine.YEARS)
        per[name] = scenario_parts(r12, s3rows, b, A)
        for key in tot:
            tot[key] += w[name] * per[name][key]
    res["seasoning_raw"] = {"weighted": tot, "scenarios": per}
    # sensitivity (not the headline): the satellite intercept refitted on the 2014-2017 snapshots; same slopes, LGD and curves
    sens_const = json.loads((ecl_dir(profile) / "satellite.json").read_text())["intercept_sensitivity"]["const"]
    sat2 = {**sat, "coef": {**sat["coef"], "const": sens_const}}
    res["sensitivity"] = intercept_sensitivity(r12, s3rows, base, cur, sat2, frame, base_year, p, target)
    res["sensitivity"]["const"], res["sensitivity"]["const_headline"] = sens_const, sat["coef"]["const"]
    sens_h = res["sensitivity"].pop("_pd1")
    # PD term structure of the baseline, stage 1 loans
    b = base["baseline"]
    s1rows = r12["stage"].to_numpy() == 1
    j = np.arange(10)
    zbar = float(r12.loc[s1rows, "z"].mean())
    res["term_structure"] = {"years": (j + 1).tolist(), "macro_term": [float(x) for x in b["m"][:10]], "m_lr": b["m_lr"],
                             "odds_multiplier": [float(np.exp(x)) for x in b["m"][:10]],
                             "average_loan_macro_only": [float(1 / (1 + np.exp(-(zbar + x)))) for x in b["m"][:10]],
                             "mean_annual_pd": [float(b["H"][s1rows, k_][r12.loc[s1rows, "n_months"].to_numpy() > 12 * k_].mean()) for k_ in j],
                             "mean_marginal_mass": [float(b["W"][s1rows, k_].mean()) for k_ in j],
                             "long_run_pd_average_loan": float(1 / (1 + np.exp(-(zbar + b["m_lr"])))), "long_run_multiplier": float(np.exp(b["m_lr"]))}
    for name, b in base.items():      # loan-level results for the backtest and the dashboard checks (git-ignored)
        out = np.full(len(rows), np.nan)
        out[live] = b["H"][:, 0]
        loans[f"pd1_{name}"] = out
        l1 = np.full(len(rows), np.nan)
        l1[live] = b["lgd"][:, 0]
        l1[~live] = b["lgd3"]
        loans[f"lgd1_{name}"] = l1
    out = np.full(len(rows), np.nan)
    out[live] = sens_h
    loans["pd1_baseline_sens"] = out
    loans["pd_long_run"] = rows["pd_now"]
    loans.to_parquet(ecl_dir(profile) / "ecl_loans.parquet", index=False)
    res["seconds"] = time.time() - t_start
    (ecl_dir(profile) / "ecl_results.json").write_text(json.dumps(res, indent=1))
    print(f"ecl[{profile}]: weighted ECL {res['weighted']['total'] / 1e6:,.1f} m, k={k:.3f}, {res['seconds']:.0f}s")


def intercept_sensitivity(r12, s3rows, base, cur, sat2, frame, base_year, p, target) -> dict:
    """Weighted ECL and the year-1 PDs of the baseline with another satellite intercept. The severe scale is recomputed on the new default weights."""
    new = {}
    for name in SCENARIOS:
        b = base[name]
        m, m_lr = engine.macro_terms(b["path"], sat2, base_year, p["reversion_years"])
        W, A, H = engine.masses(r12["z"].to_numpy(), r12["ead"].to_numpy(), r12["rate_m"].to_numpy(), r12["n_months"].to_numpy(), r12["band"].to_numpy(),
                                m, cur["gamma"], cur["prepay"], engine.YEARS)
        new[name] = {"m": m, "m_lr": m_lr, "W": W, "A": A, "H": H, "lgd": b.get("lgd_raw", b["lgd"]), "lgd3": b.get("lgd3_raw", b["lgd3"])}
    sev = new["severely_adverse"]
    s1, s2 = (r12["stage"].to_numpy() == s for s in (1, 2))
    lg = np.concatenate([sev["lgd"][s1, 0], np.nan_to_num(sev["lgd"][s2]).ravel(), sev["lgd3"]])
    wt = np.concatenate([sev["W"][s1, 0], sev["W"][s2].ravel(), np.ones(len(sev["lgd3"]))])
    k = engine.scale_to_target(lg, wt, target)
    sev["lgd"], sev["lgd3"] = np.minimum(1.0, k * sev["lgd"]), np.minimum(1.0, k * sev["lgd3"])
    out = {"severe_scale": k, "scenarios": {}, "expected_defaults_12m": {}}
    for name, b in new.items():
        out["scenarios"][name] = scenario_parts(r12, s3rows, b)
        out["expected_defaults_12m"][name] = float(b["H"][:, 0].sum())
    keys = ("stage1", "stage2", "stage3", "total", "lifetime_all")
    out["weighted"] = {key: float(sum(p["weights"][n] * out["scenarios"][n][key] for n in SCENARIOS)) for key in keys}
    out["multiplier"] = float(np.exp(new["baseline"]["m_lr"]))
    out["_pd1"] = new["baseline"]["H"][:, 0]
    return out


def scenario_parts(r12: pd.DataFrame, s3rows: pd.DataFrame, b: dict, A: np.ndarray | None = None) -> dict:
    rows = pd.concat([r12[["stage", "ead"]], s3rows[["stage", "ead"]]], ignore_index=True)
    A = b["A"] if A is None else A
    lgd = np.vstack([b["lgd"], np.full((len(s3rows), engine.YEARS), np.nan, dtype="float32")])
    A_all = np.vstack([A, np.zeros((len(s3rows), engine.YEARS))])
    lgd3 = b["lgd3"]
    return ecl_parts(rows, lgd, lgd3, A_all)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
