"""Champion: select variables, fit the WoE logistic model, calibrate to the long-run rate, points table, rating scale. Saves data/pd/scorecard.json
and data/models/scorecard_pd_<split>.npy (PD per row, loan level, git-ignored)."""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd
from scipy.special import expit

from crl import config
from crl.pd import binning, scorecard
from crl.pd.extract import out_path
from crl.pd.prepare import SPLITS, work_dir


def models_dir(profile: str):
    d = config.data_root(profile) / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_work(profile: str, split: str) -> dict:
    z = np.load(work_dir(profile) / f"{split}.npz", allow_pickle=False)
    return {k: z[k] for k in z.files}


def main(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    base = out_path(profile).parent
    specs = json.loads((base / "bins.json").read_text())
    w = {s: load_work(profile, s) for s in SPLITS}
    cols = [str(c) for c in w["dev_train"]["w_cols"]]
    frame = {s: pd.DataFrame(w[s]["W"], columns=cols) for s in SPLITS}
    # screens: IV, then correlation (greedy by IV) on the training WoE columns
    survivors = [v for v in cols if specs[v]["iv"] >= p["iv_drop_below"]]
    kept, pairs = binning.correlation_screen({v: specs[v] for v in survivors}, frame["dev_train"][survivors], p["corr_max"])
    y = w["dev_train"]["y"].astype("int64")
    fit, dropped = scorecard.select_variables(frame["dev_train"][kept], y, p)
    for d in dropped:
        if d["reason"] == "wrong sign":
            d["path"] = scorecard.sign_path(frame["dev_train"], y, d["variable"], fit["variables"])
    # long-run target and shift over all development rows
    yrs = np.concatenate([w["dev_train"]["year"], w["dev_holdout"]["year"]])
    ydev = np.concatenate([w["dev_train"]["y"], w["dev_holdout"]["y"]]).astype("float64")
    target = scorecard.long_run_rate(yrs, ydev)
    z = {s: scorecard.raw_logit(fit, frame[s]) for s in SPLITS}
    zdev = np.concatenate([z["dev_train"], z["dev_holdout"]])
    shift = scorecard.solve_shift(zdev, yrs, target)
    pd_s = {s: expit(z[s] + shift) for s in SPLITS}
    pdev = np.concatenate([pd_s["dev_train"], pd_s["dev_holdout"]])
    table, pts = scorecard.points_table(fit, specs, p, shift)
    scale = scorecard.build_scale(pdev, yrs, p)
    gp = scorecard.grade_pds(pdev, yrs, scale["edges"])
    score = {s: scorecard.score_points(fit, specs, frame[s], shift, p) for s in SPLITS}
    out = {"survivors": survivors, "kept_after_corr": kept, "corr_pairs": pairs, "dropped_in_selection": dropped, "fit": fit, "target": target,
           "pooled_rate": float(ydev.mean()), "shift": shift, "points": table, "points_params": pts, "scale": scale, "grade_pd": gp,
           "mean_pd_year_equal": float(np.sum(scorecard.year_weights(yrs) * pdev))}
    base.mkdir(parents=True, exist_ok=True)
    (base / "scorecard.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=float))
    for s in SPLITS:
        np.save(models_dir(profile) / f"scorecard_pd_{s}.npy", pd_s[s].astype("float64"))
        np.save(models_dir(profile) / f"scorecard_score_{s}.npy", score[s].astype("float64"))
    print(f"scorecard: variables={fit['variables']} dropped={[d['variable'] + ':' + d['reason'] for d in dropped]}")
    print(f"  target {target:.5f} (pooled {ydev.mean():.5f}) shift {shift:+.4f} grades {len(scale['edges']) + 1} merges {scale['merges']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
