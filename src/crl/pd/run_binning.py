"""Fit all bins on the development training set and write data/pd/bins.json (aggregates only; gitignored with data/)."""
from __future__ import annotations

import argparse

import numpy as np

from crl import config
from crl.pd import binning, data
from crl.pd.extract import out_path


def load_split(profile: str, split: str = "dev_train", columns: list[str] | None = None):
    p = config.load_params(profile)["pd"]
    cols = columns or [*p["candidates"], *p.get("evidence_columns", [])]
    collapse = p.get("collapse_categories", {})       # the same category groups as every other step (data.load)
    con = config.connect(":memory:")
    df = con.execute(f"select loan_id, obs_year, default_12m, disaster_default, {', '.join(dict.fromkeys(data.collapse_expr(c, collapse) for c in cols))} "
                     f"from read_parquet('{out_path(profile)}') where split = '{split}'").df()
    if "current_status" in df:
        df["current_status"] = df["current_status"].map(lambda s: float(s) if isinstance(s, str) and s.isdigit() else np.nan)
    return df


load_train = load_split


def fit_all(df, p: dict) -> dict:
    y = df["default_12m"].to_numpy("int64")
    specs = {}
    for v in p["candidates"]:
        d = p["monotone"].get(v, 0)
        if v in p["discrete_behavioural"]:
            specs[v] = binning.fit_discrete(v, df[v], y, d, p["discrete_min_defaults"], p["discrete_min_nondefaults"], p["max_bins"], p["missing_min_defaults"])
        elif v == "dti":
            specs[v] = binning.fit_variable(v, df[v], y, d, p["max_bins"], p["min_bin_share"], df[p["dti_missing_split"]], "Y", p["missing_min_defaults"])
        else:
            specs[v] = binning.fit_variable(v, df[v], y, d, p["max_bins"], p["min_bin_share"], None, None, p["missing_min_defaults"])
    return specs


def main(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    df = load_split(profile)
    specs = fit_all(df, p)
    for v, s in specs.items():
        print(f"{v}: bins={len(s['bins'])} iv={s['iv']:.4f} status={s['status']} min_share={s['min_bin_share']:.3f} "
              f"min_def={s['min_bin_defaults']} missing={s['missing_share']:.3f}", flush=True)
    binning.save(specs, out_path(profile).parent / "bins.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
