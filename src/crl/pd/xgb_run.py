"""Challenger: tune by year folds, out-of-fold isotonic calibration, long-run shift, SHAP sample. Saves data/pd/xgb.json, data/models/xgb_*.npy/json."""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd

from crl import config
from crl.pd import scorecard, xgb
from crl.pd.extract import out_path
from crl.pd.prepare import SPLITS
from crl.pd.scorecard_run import load_work, models_dir


def main(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    xp = p["xgb"]
    base = out_path(profile).parent
    w = {s: load_work(profile, s) for s in SPLITS}
    cols = [str(c) for c in w["dev_train"]["x_cols"]]
    X = {s: pd.DataFrame(w[s]["X"], columns=cols) for s in SPLITS}
    y = {s: w[s]["y"].astype("int64") for s in SPLITS}
    yr = {s: w[s]["year"].astype("int64") for s in SPLITS}
    t0 = time.time()
    tuned = xgb.tune(X["dev_train"], y["dev_train"], yr["dev_train"], cols, p)
    best = tuned["best"]
    print(f"tuned in {time.time() - t0:.0f}s: best {best['params']} rounds {best['rounds']} mean AUC {best['mean_auc']:.4f}", flush=True)
    mono = xgb.constraints(cols, p["monotone"])
    oof_idx, oof_pred = xgb.out_of_fold(X["dev_train"], y["dev_train"], yr["dev_train"], cols, best, p)
    print(f"out-of-fold done in {time.time() - t0:.0f}s ({len(oof_idx):,} rows)", flush=True)
    model = xgb.train(X["dev_train"], y["dev_train"], best["params"], mono, xp, best["rounds"])
    model.save_model(str(models_dir(profile) / "xgb.json"))
    cal = xgb.Calibrator(oof_pred, y["dev_train"][oof_idx])
    raw = {s: xgb.predict(model, X[s]) for s in SPLITS}
    yrs = np.concatenate([yr["dev_train"], yr["dev_holdout"]])
    ydev = np.concatenate([y["dev_train"], y["dev_holdout"]]).astype("float64")
    target = scorecard.long_run_rate(yrs, ydev)
    shift = cal.fit_shift(np.concatenate([raw["dev_train"], raw["dev_holdout"]]), yrs, target)
    pds = {s: cal(raw[s]) for s in SPLITS}
    pdev = np.concatenate([pds["dev_train"], pds["dev_holdout"]])
    sc = json.loads((base / "scorecard.json").read_text())            # the same rating scale as the champion
    gp = scorecard.grade_pds(pdev, yrs, sc["scale"]["edges"])
    for s in SPLITS:
        np.save(models_dir(profile) / f"xgb_pd_{s}.npy", pds[s])
        np.save(models_dir(profile) / f"xgb_raw_{s}.npy", raw[s])
    # SHAP on a seeded sample of development training rows (raw model, log-odds scale)
    import shap

    rng = np.random.default_rng(xp["seed"])
    n = min(p["shap_sample"], len(X["dev_train"]))
    pick = np.sort(rng.choice(len(X["dev_train"]), n, replace=False))
    Xs = X["dev_train"].iloc[pick]
    sv = shap.TreeExplainer(model).shap_values(Xs)
    np.savez_compressed(models_dir(profile) / "shap_sample.npz", values=sv.astype("float32"), X=Xs.to_numpy("float32"), cols=np.array(cols, dtype="U40"))
    out = {"tuning": tuned, "best": best, "features": cols, "constraints": mono, "target": target, "shift": shift,
           "grade_pd": gp, "oof_rows": int(len(oof_idx)), "shap_rows": int(n), "isotonic_steps": int(len(cal.iso.X_thresholds_)),
           "shap_mean_abs": {c: float(np.abs(sv[:, i]).mean()) for i, c in enumerate(cols)}}
    (base / "xgb.json").write_text(json.dumps(out, indent=1, sort_keys=True, default=float))
    print(f"xgb done in {time.time() - t0:.0f}s; shift {shift:+.4f}; grades {len(gp)}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
