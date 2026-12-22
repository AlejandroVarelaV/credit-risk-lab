"""Sensitivity grid: weighted ECL for parallel shocks. Every cell shifts the three scenario paths from 2019Q1 on (unemployment + u points, house
price index x (1 + h)) and weights them 60/30/10, so the cell (0, 0) is the headline weighted ECL (checked). The ECL of each scenario is kept too,
so the baseline-only grid is available. Severely adverse LGD uses the scale factor of the unshocked run.

  python -m crl.memwatch ecl_grid -- python -m crl.ecl.grid --profile real      -> data/ecl/grid.json
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from crl import config
from crl.ecl import engine, inputs, lgd_roll
from crl.ecl.portfolio import ecl_dir
from crl.ecl.run_ecl import SCENARIOS


def main(profile: str) -> None:
    params = config.load_params(profile)
    p = params["ecl"]
    t0 = config.ym_to_idx(p["report_date"])
    base_year = int(p["report_date"][:4])
    rows = inputs.portfolio(profile)
    cur, sat, frame = inputs.curves(profile), inputs.satellite(profile), inputs.scenario_frame()
    models = lgd_roll.load_models(profile)
    static = lgd_roll.static_frame(rows, params)
    results = json.loads((ecl_dir(profile) / "ecl_results.json").read_text())
    k = results["severe_scale"]["k"]
    live = (rows["stage"] != 3).to_numpy()
    s3rows, s3static = rows[~live].reset_index(drop=True), static[~live].reset_index(drop=True)
    sub = {}
    for stage in (1, 2):
        mask = (rows["stage"] == stage).to_numpy()
        sub[stage] = (rows[mask].reset_index(drop=True), static[mask].reset_index(drop=True))
    grid_u, grid_h = p["grid"]["unemployment_pp"], p["grid"]["hpi_pct"]
    cells = {}
    lgd_cache = {}
    for name in SCENARIOS:
        scale = k if name == "severely_adverse" else 1.0
        for h in grid_h:
            path_h = engine.Path(frame, name, 0.0, h / 100)
            lgd = {}
            for stage, (r, st) in sub.items():
                years = np.ones(len(r), dtype="int64") if stage == 1 else np.ceil(r["n_months"].to_numpy() / 12).astype("int64").clip(1, engine.YEARS)
                lgd[stage] = np.minimum(1.0, scale * lgd_roll.lgd_matrix(r, st, path_h, models, t0, years))
            lgd3 = np.minimum(1.0, scale * lgd_roll.stage3_lgd(s3rows, s3static, path_h, models, t0))
            lgd_cache[(name, h)] = (lgd, lgd3)
            print(f"lgd {name} hpi {h}", flush=True)
    for u in grid_u:
        for h in grid_h:
            cell = {}
            for name in SCENARIOS:
                path = engine.Path(frame, name, float(u), h / 100)
                m, _ = engine.macro_terms(path, sat, base_year, p["reversion_years"])
                lgd, lgd3 = lgd_cache[(name, h)]
                total = 0.0
                for stage, (r, _) in sub.items():
                    J = 1 if stage == 1 else engine.YEARS
                    _, A, _ = engine.masses(r["z"].to_numpy(), r["ead"].to_numpy(), r["rate_m"].to_numpy(), r["n_months"].to_numpy(), r["band"].to_numpy(),
                                            m, cur["gamma"], cur["prepay"], J)
                    total += float((np.nan_to_num(lgd[stage][:, :J]) * A).sum())
                total += float((s3rows["ead"].to_numpy() * lgd3).sum())
                cell[name] = total
            cell["weighted"] = sum(p["weights"][n] * cell[n] for n in SCENARIOS)
            cells[f"{u}|{h}"] = cell
            print(f"cell u={u} h={h} weighted {cell['weighted'] / 1e6:,.1f} m", flush=True)
    ead = float(rows["ead"].sum())
    centre = cells["0|0"]["weighted"]
    check = abs(centre - results["weighted"]["total"]) / results["weighted"]["total"]
    out = {"unemployment_pp": grid_u, "hpi_pct": grid_h, "ead": ead, "cells": cells, "centre_vs_headline_relative_difference": check}
    (ecl_dir(profile) / "grid.json").write_text(json.dumps(out, indent=1))
    print(f"grid[{profile}]: centre {centre / 1e6:,.2f} m vs headline {results['weighted']['total'] / 1e6:,.2f} m (relative difference {check:.2e})")
    if check > 1e-6:
        raise SystemExit("the centre of the grid differs from the headline ECL")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
