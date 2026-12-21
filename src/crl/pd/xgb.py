"""Challenger: monotone XGBoost. Tuning and out-of-fold calibration use year folds inside the development training set only."""
from __future__ import annotations

import numpy as np
import pandas as pd
import xgboost as xgb
from scipy.special import expit, logit
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import roc_auc_score

from crl.pd import scorecard

CLIP = (1e-5, 1 - 1e-5)


def constraints(features: list[str], monotone: dict[str, int]) -> str:
    return "(" + ",".join(str(int(monotone.get(f, 0))) for f in features) + ")"


def draws(search: dict, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    keys = [k for k in search if k != "n_configs"]
    return [{k: search[k][int(rng.integers(len(search[k])))] for k in keys} for _ in range(search["n_configs"])]


def train(X: pd.DataFrame, y: np.ndarray, hp: dict, mono: str, xp: dict, rounds: int, Xv=None, yv=None) -> xgb.Booster:
    params = {"objective": "binary:logistic", "eval_metric": "auc", "tree_method": "hist", "monotone_constraints": mono, "seed": xp["seed"],
              "nthread": xp["nthread"], "max_bin": 128, **hp}
    d = xgb.DMatrix(X, label=y)
    if Xv is None:
        return xgb.train(params, d, rounds)
    dv = xgb.DMatrix(Xv, label=yv)
    return xgb.train(params, d, rounds, evals=[(dv, "v")], early_stopping_rounds=xp["early_stopping"], verbose_eval=False)


def predict(m: xgb.Booster, X: pd.DataFrame) -> np.ndarray:
    d = xgb.DMatrix(X)
    best = getattr(m, "best_iteration", None)
    return m.predict(d, iteration_range=(0, best + 1) if best is not None else (0, 0)).astype("float64")


def tune(X: pd.DataFrame, y: np.ndarray, years: np.ndarray, features: list[str], p: dict) -> dict:
    """Expanding-window folds: for each validation year, train on all earlier years. Mean validation AUC picks the configuration;
    the number of rounds is the mean best iteration over its folds."""
    xp, mono = p["xgb"], constraints(features, p["monotone"])
    results = []
    for k, hp in enumerate(draws(xp["search"], xp["seed"])):
        aucs, iters = [], []
        for vy in xp["tune_validation_years"]:
            tr, va = years < vy, years == vy
            m = train(X[tr], y[tr], hp, mono, xp, xp["num_boost_round"], X[va], y[va])
            aucs.append(float(roc_auc_score(y[va], predict(m, X[va]))))
            iters.append(int(m.best_iteration) + 1)
        results.append({"config": k, "params": hp, "auc_by_year": aucs, "mean_auc": float(np.mean(aucs)), "rounds": int(np.mean(iters))})
    best = max(results, key=lambda r: (r["mean_auc"], -r["config"]))
    return {"results": results, "best": best}


def out_of_fold(X: pd.DataFrame, y: np.ndarray, years: np.ndarray, features: list[str], best: dict, p: dict) -> tuple[np.ndarray, np.ndarray]:
    """Predictions for the calibration years from models trained on strictly earlier dev_train years."""
    xp, mono = p["xgb"], constraints(features, p["monotone"])
    idx, pred = [], []
    for vy in xp["calibration_years"]:
        tr, va = years < vy, years == vy
        m = train(X[tr], y[tr], best["params"], mono, xp, best["rounds"])
        idx.append(np.flatnonzero(va))
        pred.append(predict(m, X[va]))
    return np.concatenate(idx), np.concatenate(pred)


class Calibrator:
    """Isotonic regression on out-of-fold predictions, then the logit intercept shift to the long-run rate."""

    def __init__(self, oof_pred: np.ndarray, oof_y: np.ndarray) -> None:
        self.iso = IsotonicRegression(y_min=CLIP[0], y_max=CLIP[1], out_of_bounds="clip").fit(oof_pred, oof_y)
        self.shift = 0.0

    def raw(self, pred: np.ndarray) -> np.ndarray:
        return np.clip(self.iso.predict(pred), *CLIP)

    def fit_shift(self, pred_dev: np.ndarray, years: np.ndarray, target: float) -> float:
        self.shift = scorecard.solve_shift(logit(self.raw(pred_dev)), years, target)
        return self.shift

    def __call__(self, pred: np.ndarray) -> np.ndarray:
        return expit(logit(self.raw(pred)) + self.shift)
