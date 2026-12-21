"""Population stability index. Reference bins come from the reference sample only (deciles; categories as they are); missing is its own bin."""
from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-4
BANDS = (0.1, 0.25)


def reference_bins(ref: pd.Series, n_bins: int = 10) -> dict:
    if pd.api.types.is_numeric_dtype(ref):
        v = ref.dropna().to_numpy("float64")
        u = np.unique(v)
        # few distinct values (counts, flags, status codes): one bin per value, otherwise deciles would collapse to a single edge
        edges = (u[:-1] + u[1:]) / 2 if len(u) <= 2 * n_bins else np.unique(np.quantile(v, np.linspace(0, 1, n_bins + 1)[1:-1]))
        return {"kind": "numeric", "edges": edges}
    return {"kind": "categorical", "cats": sorted(ref.dropna().unique())}


def _shares(spec: dict, x: pd.Series) -> np.ndarray:
    if spec["kind"] == "numeric":
        v = pd.to_numeric(x, errors="coerce").to_numpy("float64")
        idx = np.where(np.isnan(v), len(spec["edges"]) + 1, np.searchsorted(spec["edges"], v, side="right"))
        k = len(spec["edges"]) + 2
    else:
        look = {c: i for i, c in enumerate(spec["cats"])}
        idx = np.array([look.get(c, len(look)) if isinstance(c, str) else len(look) for c in x.to_numpy()])
        k = len(look) + 1
    return np.bincount(idx, minlength=k).astype("float64") / max(len(x), 1)


def psi_value(spec: dict, ref: pd.Series, cur: pd.Series) -> float:
    a, b = np.maximum(_shares(spec, ref), EPS), np.maximum(_shares(spec, cur), EPS)
    return float(np.sum((b - a) * np.log(b / a)))


def band(v: float) -> str:
    return "stable" if v < BANDS[0] else ("moderate" if v < BANDS[1] else "large")


def psi_scores(ref: np.ndarray, cur: np.ndarray, edges: np.ndarray) -> float:
    """PSI of a score over fixed edges (e.g. the rating grades or reference deciles)."""
    a = np.maximum(np.bincount(np.searchsorted(edges, ref, side="right"), minlength=len(edges) + 1) / max(len(ref), 1), EPS)
    b = np.maximum(np.bincount(np.searchsorted(edges, cur, side="right"), minlength=len(edges) + 1) / max(len(cur), 1), EPS)
    return float(np.sum((b - a) * np.log(b / a)))
