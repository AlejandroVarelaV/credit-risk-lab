"""Macro link (satellite model): loan-level logistic regression on December snapshots with the scorecard log-odds as a FIXED OFFSET.

  logit P(default_12m = 1) = scorecard_logit + a + b_u * (12-month change in the national unemployment rate, percentage points)
                                              + b_h * (12-month change of the state house price index, percentage points)

The covariates are the changes DURING the default window, snapshot December Y to December Y+1, measured as the engine applies the scenarios: the change of
the fourth-quarter mean of the unemployment rate (percentage points) and of the fourth-quarter state house price index (percent; the national index where a
state has no series), Q4 of Y to Q4 of Y+1. Fit and use therefore match. The earlier specification (changes of the 12 months BEFORE the snapshot, Phase 1
publication lags, columns *_lag) is refitted alongside and reported as `previous`.
Fitted on the development snapshots (2005-12 to 2012-12), standard errors clustered by loan; validated on 2014-12 to 2018-12 without refitting.
Sensitivity (not the headline): the intercept alone refitted on the 2014-2017 snapshots, whose labels end by 2018-12 and were known at the reporting date.
A coefficient with the wrong sign stops the phase: the result is written and the run exits non-zero.

  python -m crl.ecl.satellite --profile real      -> data/ecl/satellite_rows.parquet (loan level, ignored) and data/ecl/satellite.json
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.special import expit

from crl import config
from crl.ecl import pd_score
from crl.ecl.portfolio import ecl_dir
from crl.pd.extract import out_path

COVARIATES = ["unrate_change_12m", "hpi_change_12m_state"]
LAGGED = [f"{c}_lag" for c in COVARIATES]


def rows_path(profile: str):
    return ecl_dir(profile) / "satellite_rows.parquet"


def extract(profile: str) -> None:
    p = config.load_params(profile)
    pdp = p["pd"]
    pth = config.paths(profile)
    con = config.connect(pth["db"], pth["tmp"] / "duck", read_only=True)
    cols = ", ".join(f"r.{c}" for c in [*pdp["candidates"], pdp["dti_missing_split"]])
    un = p["macro"]["unemployment"]
    st = p["macro"]["state_hpi_suffix"]
    nat = p["macro"]["national_hpi"]
    con.execute(f"""copy (
      with unq as (select ref_idx // 12 as y, avg(value) as v from stg_macro where series_id = '{un}' and ref_idx % 12 >= 9 group by 1),
           hq as (select series_id, ref_q // 4 as y, value from stg_macro where ref_q % 4 = 3)
      select r.loan_id, r.obs_year, r.obs_date, r.split, r.default_12m, r.disaster_default, {cols},
             u1.v - u0.v as unrate_change_12m,
             100 * (coalesce(h1.value, n1.value) / coalesce(h0.value, n0.value) - 1) as hpi_change_12m_state,
             m.unrate_lag1 - ul.value as unrate_change_12m_lag, 100 * m.hpi_12m_change as hpi_change_12m_state_lag, m.hpi_fallback_national
      from read_parquet('{out_path(profile)}') r
      join mart_pd_panel m on m.loan_id = r.loan_id and m.obs_date = r.obs_date
      left join stg_macro ul on ul.series_id = '{un}' and ul.ref_idx = year(m.unrate_ref_date) * 12 + month(m.unrate_ref_date) - 1 - 12
      left join unq u0 on u0.y = r.obs_year
      left join unq u1 on u1.y = r.obs_year + 1
      left join hq h0 on h0.series_id = r.state || '{st}' and h0.y = r.obs_year
      left join hq h1 on h1.series_id = r.state || '{st}' and h1.y = r.obs_year + 1
      left join hq n0 on n0.series_id = '{nat}' and n0.y = r.obs_year
      left join hq n1 on n1.series_id = '{nat}' and n1.y = r.obs_year + 1
    ) to '{rows_path(profile)}' (format parquet, compression zstd)""")
    n = con.execute(f"select count(*) from read_parquet('{rows_path(profile)}')").fetchone()[0]
    n0 = con.execute(f"select count(*) from read_parquet('{out_path(profile)}')").fetchone()[0]
    con.close()
    if n != n0:
        raise SystemExit(f"the join changed the number of rows: {n0} -> {n}")
    print(f"satellite rows[{profile}]: {n:,}")


def load_scored(profile: str, split_sql: str) -> pd.DataFrame:
    """Rows of the given splits with the scorecard log-odds (ordered by loan, year as in the Phase 2 loader)."""
    specs, sc, pdp = pd_score.load_model(profile)
    cols = pd_score.needed_columns(sc, pdp)
    df = _read(profile, cols, split_sql, pdp)
    df["z"], _ = pd_score.score(df, specs, sc, pdp)
    df["loan_idx"] = pd.factorize(df["loan_id"])[0].astype("int64")
    return df.drop(columns=["loan_id"])


def _read(profile: str, cols: list[str], split_sql: str, pdp: dict) -> pd.DataFrame:
    from crl.pd.data import collapse_expr

    sel = ", ".join([*(collapse_expr(c, pdp.get("collapse_categories", {})) for c in cols),
                     "loan_id", "obs_year", "split", "default_12m", "disaster_default", *COVARIATES, *LAGGED])
    con = config.connect(":memory:")
    df = con.sql(f"select {sel} from read_parquet('{rows_path(profile)}') where split in {split_sql} order by split, loan_id, obs_year") \
        .to_arrow_table().to_pandas(strings_to_categorical=True)
    con.close()
    return df


def check_phase2(df: pd.DataFrame, profile: str) -> dict:
    """The scorecard applied here against the PD stored by Phase 2 (same rows, same order): the largest absolute difference per split."""
    out = {}
    for name, g in df.groupby("split", observed=True):
        stored = np.load(config.data_root(profile) / "models" / f"scorecard_pd_{name}.npy")
        if len(stored) != len(g):
            raise ValueError(f"{name}: {len(g)} rows here, {len(stored)} stored by Phase 2")
        out[str(name)] = {"rows": int(len(g)), "max_abs_diff": float(np.abs(expit(g["z"].to_numpy()) - stored).max())}
    return out


def fit(df: pd.DataFrame) -> dict:
    ok = df[COVARIATES].notna().all(axis=1)
    d = df[ok]
    X = sm.add_constant(d[COVARIATES].astype("float64"), has_constant="add")
    res = sm.GLM(d["default_12m"].to_numpy("float64"), X, family=sm.families.Binomial(), offset=d["z"].to_numpy("float64")) \
        .fit(cov_type="cluster", cov_kwds={"groups": d["loan_idx"].to_numpy()})
    return {"coef": res.params.to_dict(), "se": res.bse.to_dict(), "p": res.pvalues.to_dict(), "z": res.tvalues.to_dict(),
            "n_rows": int(res.nobs), "n_rows_dropped_missing_macro": int((~ok).sum()),
            "macro_mean": {c: float(d[c].mean()) for c in COVARIATES}}      # the development-period mean conditions: the long-run PD is evaluated here


def by_year(df: pd.DataFrame, coef: dict) -> list[dict]:
    out = []
    for yr, g in df.groupby("obs_year", observed=True):
        g = g[g[COVARIATES].notna().all(axis=1)]
        zs = g["z"].to_numpy()
        sat = expit(zs + coef["const"] + coef[COVARIATES[0]] * g[COVARIATES[0]].to_numpy() + coef[COVARIATES[1]] * g[COVARIATES[1]].to_numpy())
        y, dis = g["default_12m"].to_numpy(), g["disaster_default"].to_numpy(bool)
        out.append({"year": int(yr), "rows": int(len(g)), "loans": int(g["loan_idx"].nunique()), "defaults": int(y.sum()),
                    "defaults_disaster": int((y.astype(bool) & dis).sum()), "observed": float(y.mean()),
                    "observed_no_disaster": float((y.astype(bool) & ~dis).mean()),
                    "predicted_scorecard": float(expit(zs).mean()), "predicted_satellite": float(sat.mean()),
                    "unrate_change_12m": float(g[COVARIATES[0]].mean()), "hpi_change_12m_state_mean": float(g[COVARIATES[1]].mean()),
                    "hpi_change_12m_state_sd": float(g[COVARIATES[1]].std())})
    return out


def lagged(df: pd.DataFrame) -> pd.DataFrame:
    """The earlier specification: the same rows with the covariates of the 12 months before the snapshot under the standard names."""
    out = df[["z", "default_12m", "disaster_default", "loan_idx", "obs_year"]].copy()
    for c, lag in zip(COVARIATES, LAGGED, strict=True):
        out[c] = df[lag]
    return out


def fit_intercept(df: pd.DataFrame, coef: dict) -> dict:
    """Sensitivity: only the intercept refitted (slopes and offset fixed) on the given rows."""
    d = df[df[COVARIATES].notna().all(axis=1)]
    off = d["z"].to_numpy("float64") + sum(coef[c] * d[c].to_numpy("float64") for c in COVARIATES)
    res = sm.GLM(d["default_12m"].to_numpy("float64"), np.ones((len(d), 1)), family=sm.families.Binomial(), offset=off) \
        .fit(cov_type="cluster", cov_kwds={"groups": d["loan_idx"].to_numpy()})
    return {"const": float(res.params[0]), "se": float(res.bse[0]), "n_rows": int(res.nobs), "defaults": int(d["default_12m"].sum()),
            "years": sorted(int(y) for y in d["obs_year"].unique())}


def sign_gate(profile: str, wrong: list[str]) -> int:
    """Exit code of the run: 4 stops the phase when real data gives a coefficient with the wrong sign."""
    if profile == "fixture":        # random macro series: the pipeline is exercised, the sign means nothing
        print("sign check skipped on synthetic data")
        return 0
    if wrong:
        print(f"STOP: coefficient(s) with the wrong sign: {wrong}")
        return 4
    return 0


def main(profile: str) -> int:
    p = config.load_params(profile)["ecl"]["satellite"]
    if rows_path(profile).exists() and not {*COVARIATES, *LAGGED} <= set(pd.read_parquet(rows_path(profile)).columns):
        rows_path(profile).unlink()           # written by the earlier specification: the file is derived data of this module
    if not rows_path(profile).exists():
        extract(profile)
    dev = load_scored(profile, "('dev_train', 'dev_holdout')")
    res = {"fit": fit(dev), "check_phase2": check_phase2(dev, profile)}
    res["dev_by_year"] = by_year(dev, res["fit"]["coef"])
    old_dev = lagged(dev)
    res["previous"] = {"fit": fit(old_dev)}
    res["previous"]["dev_by_year"] = by_year(old_dev, res["previous"]["fit"]["coef"])
    del dev, old_dev
    oot = load_scored(profile, "('oot')")
    res["oot_by_year"] = by_year(oot, res["fit"]["coef"])
    res["previous"]["oot_by_year"] = by_year(lagged(oot), res["previous"]["fit"]["coef"])
    res["check_phase2"].update(check_phase2(oot, profile))
    sens = fit_intercept(oot[oot["obs_year"] <= p["intercept_sensitivity_last_year"]], res["fit"]["coef"])
    res["intercept_sensitivity"] = {**sens, "const_development": res["fit"]["coef"]["const"]}
    res["intercept_sensitivity"]["oot_by_year"] = by_year(oot, {**res["fit"]["coef"], "const": sens["const"]})
    res["expected_sign"] = p["expected_sign"]
    wrong = [c for c, s in p["expected_sign"].items() if np.sign(res["fit"]["coef"][c]) != s]
    res["wrong_sign"] = wrong
    path = ecl_dir(profile) / "satellite.json"
    path.write_text(json.dumps(res, indent=1))
    print(f"satellite[{profile}]: coef {res['fit']['coef']} wrong_sign={wrong} -> {path.relative_to(config.ROOT)}")
    return sign_gate(profile, wrong)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    raise SystemExit(main(ap.parse_args().profile))
