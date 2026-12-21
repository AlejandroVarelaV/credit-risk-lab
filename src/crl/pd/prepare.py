"""Build the model matrices of the three splits once (WoE columns, XGBoost columns, label, year, loan index), and the feature PSI by year.

Writes data/pd/work/<split>.npz (loan level, git-ignored with data/) and data/pd/work/feature_psi.json (aggregates).
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from crl import config
from crl.pd import binning, data, psi
from crl.pd.extract import out_path

SPLITS = ["dev_train", "dev_holdout", "oot"]


def work_dir(profile: str):
    d = out_path(profile).parent / "work"
    d.mkdir(parents=True, exist_ok=True)
    return d


def main(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    specs = json.loads((out_path(profile).parent / "bins.json").read_text())
    feats = p["candidates"]
    wd = work_dir(profile)
    ref = None
    evidence = [c for c in p.get("evidence_columns", []) if c == "orig_rate"]      # PSI of orig_rate is kept as evidence for the spread decision
    fpsi: dict[str, dict[str, float]] = {f: {} for f in [*feats, *evidence]}
    cat_order = None
    chk = {v: {} for v in p.get("extrapolation_check", [])}       # rows in the open-ended top bin, and rows beyond every development value
    dev_max: dict[str, float] = {}
    for split in SPLITS:
        df = data.load(profile, split)
        if split == "dev_train":
            ref = {f: psi.reference_bins(df[f]) for f in [*feats, *evidence]}
            ref_cols = {f: df[f].copy() for f in [*feats, *evidence]}
            cat_order = data.category_order(df, feats)
        for v in chk:
            if split == "dev_train":
                dev_max[v] = float(df[v].max())
            edge = specs[v]["splits"][-1] if specs[v]["splits"] else float("inf")
            for yr, g in df.groupby("obs_year", observed=True):
                chk[v][f"{split}:{yr}"] = {"rows": int(len(g)), "top_bin_rows": int((g[v] > edge).sum()), "beyond_dev_max_rows": int((g[v] > dev_max[v]).sum()),
                                           "top_edge": float(edge) if edge != float("inf") else None}
        W = binning.woe_matrix(specs, df[feats + [p["dti_missing_split"]]], p["dti_missing_split"])
        X = data.xgb_matrix(df, feats, cat_order)
        for f in [*feats, *evidence]:
            for yr, g in df.groupby("obs_year", observed=True):
                fpsi[f][f"{split}:{yr}"] = psi.psi_value(ref[f], ref_cols[f], g[f])
        np.savez_compressed(wd / f"{split}.npz", y=df["default_12m"].to_numpy("int8"), year=df["obs_year"].to_numpy("int16"),
                            loan=df["loan_idx"].to_numpy("int32"), disaster=df["disaster_default"].to_numpy("bool"),
                            W=W.to_numpy("float32"), X=X.to_numpy("float32"), w_cols=np.array([str(c) for c in W.columns], dtype="U40"), x_cols=np.array([str(c) for c in X.columns], dtype="U40"))  # noqa: E501
        print(f"prepare {split}: rows={len(df):,} loans={df['loan_idx'].nunique():,}", flush=True)
        del df, W, X
    (wd / "feature_psi.json").write_text(json.dumps(fpsi, indent=1, sort_keys=True))
    (wd / "feature_range.json").write_text(json.dumps(chk, indent=1, sort_keys=True))
    (wd / "cat_order.json").write_text(json.dumps(cat_order, indent=1, sort_keys=True))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
