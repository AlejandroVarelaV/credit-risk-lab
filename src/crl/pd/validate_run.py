"""Validation of both models on the in-time holdout, OOT and OOT without disaster defaults. Writes data/pd/results.json (aggregates, with the counts
and distinct-loan counts the publication step needs)."""
from __future__ import annotations

import argparse
import json

import numpy as np

from crl import config
from crl.pd import psi, scorecard, validate
from crl.pd.extract import out_path
from crl.pd.prepare import SPLITS, work_dir
from crl.pd.scorecard_run import load_work, models_dir

MODELS = ["scorecard", "xgb"]
SAMPLES = ["in_time", "oot_all", "oot_ex_disaster"]


def main(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    base = out_path(profile).parent
    sc = json.loads((base / "scorecard.json").read_text())
    xg = json.loads((base / "xgb.json").read_text())
    w = {s: load_work(profile, s) for s in SPLITS}
    pdv = {m: {s: np.load(models_dir(profile) / f"{m}_pd_{s}.npy") for s in SPLITS} for m in MODELS}
    edges = sc["scale"]["edges"]
    gpd = {"scorecard": sc["grade_pd"], "xgb": xg["grade_pd"]}
    mask = {"in_time": ("dev_holdout", np.ones(len(w["dev_holdout"]["y"]), bool)), "oot_all": ("oot", np.ones(len(w["oot"]["y"]), bool))}
    ex = ~((w["oot"]["y"] == 1) & w["oot"]["disaster"])
    mask["oot_ex_disaster"] = ("oot", ex)
    res: dict = {"splits": {sp: {"rows": int(len(w[sp]["y"])), "loans": int(len(np.unique(w[sp]["loan"]))), "defaults": int(w[sp]["y"].sum()),
                                 "disaster_defaults": int(((w[sp]["y"] == 1) & w[sp]["disaster"]).sum())} for sp in SPLITS},
                 "samples": {}, "metrics": {}, "paired": {}, "calibration": {}, "by_year": {}, "roc": {}, "psi": {}, "params": {"n_boot": p["bootstrap_resamples"], "edges": edges}}  # noqa: E501
    for name, (split, m) in mask.items():
        res["samples"][name] = {"split": split, "rows": int(m.sum()), "defaults": int(w[split]["y"][m].sum()), "loans": int(len(np.unique(w[split]["loan"][m])))}  # noqa: E501
    for name, (split, m) in mask.items():       # XGBoost minus scorecard, same rows, paired resamples of loans
        d = w[split]
        res["paired"][name] = validate.paired_gini_difference(pdv["scorecard"][split][m], pdv["xgb"][split][m], d["y"][m], d["loan"][m],
                                                              p["bootstrap_resamples"], p["xgb"]["seed"])
    for mdl in MODELS:
        res["metrics"][mdl], res["calibration"][mdl], res["roc"][mdl] = {}, {}, {}
        for name, (split, m) in mask.items():
            d = w[split]
            sc_ = pdv[mdl][split][m]
            res["metrics"][mdl][name] = validate.discrimination(sc_, d["y"][m], d["loan"][m], p["bootstrap_resamples"], p["xgb"]["seed"])
            g = scorecard.grade_of(sc_, edges)
            res["calibration"][mdl][name] = validate.grade_table(g, d["y"][m].astype("float64"), d["loan"][m], gpd[mdl], sc_)
            res["roc"][mdl][name] = validate.roc_bins(sc_, d["y"][m], d["loan"][m], p["roc_bins"])
        # development calibration (train + holdout, grade PD is the long-run PD from these rows)
        loan_dev = np.concatenate([w["dev_train"]["loan"], w["dev_holdout"]["loan"] + int(w["dev_train"]["loan"].max()) + 1])
        pdev = np.concatenate([pdv[mdl]["dev_train"], pdv[mdl]["dev_holdout"]])
        ydev = np.concatenate([w["dev_train"]["y"], w["dev_holdout"]["y"]]).astype("float64")
        res["calibration"][mdl]["development"] = validate.grade_table(scorecard.grade_of(pdev, edges), ydev, loan_dev, gpd[mdl], pdev)
        res["calibration"][mdl]["development_train"] = validate.grade_table(scorecard.grade_of(pdv[mdl]["dev_train"], edges),
                                                                            w["dev_train"]["y"].astype("float64"), w["dev_train"]["loan"], gpd[mdl], pdv[mdl]["dev_train"])  # noqa: E501
        # predicted vs observed by observation year (all rows of the split-year)
        by = {}
        for split in SPLITS:
            d = w[split]
            for yv in np.unique(d["year"]):
                m = d["year"] == yv
                by.setdefault(str(int(yv)), {"rows": 0, "defaults": 0, "pd_sum": 0.0, "dis_defaults": 0})
                by[str(int(yv))]["rows"] += int(m.sum())
                by[str(int(yv))]["defaults"] += int(d["y"][m].sum())
                by[str(int(yv))]["pd_sum"] += float(pdv[mdl][split][m].sum())
                by[str(int(yv))]["dis_defaults"] += int(((d["y"] == 1) & d["disaster"] & m).sum())
        res["by_year"][mdl] = {k: {**v, "predicted": v["pd_sum"] / v["rows"], "observed": v["defaults"] / v["rows"]} for k, v in by.items()}
        # score PSI, development training reference vs OOT: over the 20 deciles-by-ventile of the reference and over the grades
        ref = pdv[mdl]["dev_train"]
        qe = np.unique(np.quantile(ref, np.linspace(0, 1, p["score_bins"] + 1)[1:-1]))
        res["psi"][mdl] = {"score_oot": psi.psi_scores(ref, pdv[mdl]["oot"], qe),
                           "score_holdout": psi.psi_scores(ref, pdv[mdl]["dev_holdout"], qe),
                           "grades_oot": psi.psi_scores(scorecard.grade_of(ref, edges).astype(float), scorecard.grade_of(pdv[mdl]["oot"], edges).astype(float),
                                                        np.arange(len(edges)) + 0.5),
                           "score_by_year": {str(int(yv)): psi.psi_scores(ref, pdv[mdl][s][w[s]["year"] == yv], qe)
                                             for s in SPLITS for yv in np.unique(w[s]["year"])}}
    res["feature_psi"] = json.loads((work_dir(profile) / "feature_psi.json").read_text())
    res["channel_mix"] = json.loads((work_dir(profile) / "channel_mix.json").read_text())
    res["feature_range"] = json.loads((work_dir(profile) / "feature_range.json").read_text())
    (base / "results.json").write_text(json.dumps(res, indent=1, sort_keys=True, default=float))
    for name in SAMPLES:
        q = res["paired"][name]
        print(f"paired Gini difference (xgb - scorecard) {name:16s} {q['difference']:+.4f} [{q['ci'][0]:+.4f}, {q['ci'][1]:+.4f}]")
    for mdl in MODELS:
        for name in SAMPLES:
            m = res["metrics"][mdl][name]
            print(f"{mdl:10s} {name:16s} AUC {m['auc']:.4f} [{m['auc_ci'][0]:.4f}, {m['auc_ci'][1]:.4f}] Gini {m['gini']:.4f} KS {m['ks']:.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
