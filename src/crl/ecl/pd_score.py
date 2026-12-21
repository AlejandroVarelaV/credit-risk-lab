"""Phase 2 scorecard applied to new rows: long-run (calibrated) PD and its log-odds. No refit, nothing recalibrated.

The loader reads parquet files of loan-level rows (git-ignored) with the declared category collapse, as `crl.pd.data` does for the PD panel.
An undeclared category fails (binning.woe_matrix), and a row is never printed.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import expit

from crl import config
from crl.pd import binning, scorecard
from crl.pd.data import collapse_expr
from crl.pd.extract import out_path


def load_model(profile: str) -> tuple[dict, dict, dict]:
    base = out_path(profile).parent
    return json.loads((base / "bins.json").read_text()), json.loads((base / "scorecard.json").read_text()), config.load_params(profile)["pd"]


def needed_columns(sc: dict, p: dict) -> list[str]:
    return [*sc["fit"]["variables"], p["dti_missing_split"]]


def read_parquet(path: Path, columns: list[str], where: str = "true", extra_sql: str = "", collapse: dict | None = None) -> pd.DataFrame:
    """Columns of a parquet file, strings as categories; `extra_sql` is appended to the select list (e.g. other id columns)."""
    cols = ", ".join([*(collapse_expr(c, collapse or {}) for c in columns), *([extra_sql] if extra_sql else [])])
    con = config.connect(":memory:")
    df = con.sql(f"select {cols} from read_parquet('{path}') where {where}").to_arrow_table().to_pandas(strings_to_categorical=True)
    con.close()
    return df


def score(df: pd.DataFrame, specs: dict, sc: dict, p: dict) -> tuple[np.ndarray, np.ndarray]:
    """(log-odds, PD) of the calibrated scorecard."""
    variables = sc["fit"]["variables"]
    W = binning.woe_matrix({v: specs[v] for v in variables}, df[needed_columns(sc, p)], p["dti_missing_split"])
    z = scorecard.raw_logit(sc["fit"], W) + sc["shift"]
    return z, expit(z)
