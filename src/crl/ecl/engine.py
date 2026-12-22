"""IFRS 9 ECL engine: monthly annuity schedule, scenario PD term structure, survival with prepayment, scenario LGD, discounting.

Per loan i and model year j (1 = the 12 months after the reporting date), with the scorecard log-odds z_i (long-run, calibrated):

  macro term      m_j = a + b_u dU_j + b_h dH_j   for the scenario years j = 1..3 (changes over the year itself, Q4 to Q4);
                  years 4 and 5 revert linearly to m_lr = a + b_u mean(dU) + b_h mean(dH) (development means); later years m_lr
  annual PD       h_ij = expit(z_i + m_j + delta_ij)      delta_ij: change of the year-adjusted age log-odds from the loan's current age band
  prepayment      p_ij = scale x annual prepayment rate of the age band (capped at 0.95)
  monthly hazard  1 - (1 - h)^(1/12), the same for prepayment; survival S_t = prod (1 - hm)(1 - pm); default mass in month t = S_{t-1} hm_t
  exposure        contractual annuity balance at the end of month t-1 (current rate, remaining months to legal maturity, capped at 360)
  ECL             sum_t S_{t-1} hm_t B_{t-1} LGD_j (1 + r/12)^(-t)

`masses` returns, per loan and year, the default mass W (no LGD, no exposure) and the discounted exposure-weighted mass A; ECL = sum_j LGD_ij A_ij.
Stage 1 uses year 1 only (12 months), stage 2 every year to the remaining term, stage 3 EAD x LGD.
"""
from __future__ import annotations

import numpy as np
from scipy.special import expit

YEARS = 30
BANDS = 8                    # age bands of the curves: whole years 0..6 and 7 and older


def quarter_index(label: str) -> int:
    return int(label[:4]) * 4 + int(label[5]) - 1


class Path:
    """History and one scenario as quarterly levels; a parallel shock multiplies house prices and adds to unemployment from 2019Q1 on."""

    def __init__(self, frame, scenario: str, shock_unemployment: float = 0.0, shock_hpi: float = 0.0) -> None:
        self.unemployment, self.hpi = {}, {}
        for name in ("history", scenario):
            for row in frame[frame["scenario"] == name].itertuples():
                q = quarter_index(row.quarter)
                shocked = name != "history"
                self.unemployment[q] = row.unemployment + (shock_unemployment if shocked else 0.0)
                self.hpi[q] = row.hpi * (1 + shock_hpi if shocked else 1.0)
        self.first, self.last = min(self.hpi), max(self.hpi)

    def level(self, q):
        """House price index at quarter index q (array); flat after the last quarter of the scenario."""
        keys = np.array(sorted(self.hpi))
        vals = np.array([self.hpi[k] for k in keys])
        return vals[np.clip(np.searchsorted(keys, np.clip(q, self.first, self.last)), 0, len(keys) - 1)]

    def annual_changes(self, base_year: int, years: int = 3) -> tuple[np.ndarray, np.ndarray]:
        """(unemployment change in percentage points, house price change in percent) over each of `years` years, Q4 to Q4."""
        q4 = lambda y: y * 4 + 3      # noqa: E731
        du = [self.unemployment[q4(base_year + j)] - self.unemployment[q4(base_year + j - 1)] for j in range(1, years + 1)]
        dh = [100 * (self.hpi[q4(base_year + j)] / self.hpi[q4(base_year + j - 1)] - 1) for j in range(1, years + 1)]
        return np.array(du), np.array(dh)


def macro_terms(path: Path, sat: dict, base_year: int, reversion_years: int) -> tuple[np.ndarray, float]:
    """(m_j for j = 1..YEARS, m_lr). Scenario years 1-3, then a linear reversion to the long-run term over `reversion_years`."""
    coef, mean = sat["coef"], sat["macro_mean"]
    a, bu, bh = coef["const"], coef["unrate_change_12m"], coef["hpi_change_12m_state"]
    m_lr = a + bu * mean["unrate_change_12m"] + bh * mean["hpi_change_12m_state"]
    du, dh = path.annual_changes(base_year)
    m = np.full(YEARS, m_lr)
    horizon = len(du)
    m[:horizon] = a + bu * du + bh * dh
    for k in range(1, reversion_years + 1):
        m[horizon + k - 1] = m[horizon - 1] + (m_lr - m[horizon - 1]) * k / reversion_years
    return m, float(m_lr)


def balance_before(b0, rm, n, t):
    """Contractual annuity balance after t payments (t = 0 gives b0), zero from the maturity on. Arrays broadcast."""
    r = np.maximum(rm, 1e-9)
    pay = b0 * r / (1 - (1 + r) ** (-n))
    g = (1 + r) ** t
    return np.where(t < n, np.maximum(b0 * g - pay * (g - 1) / r, 0.0), 0.0)


def masses(z, b0, rm, n, band, m, gamma, prepay, years: int, scale: float = 1.0, chunk: int = 5000):
    """(W, A, H): default mass, discounted exposure-weighted default mass and annual PD h, each (loans, years)."""
    N = len(z)
    W, A, H = (np.zeros((N, years)) for _ in range(3))
    t = np.arange(1, 12 * years + 1)
    j = np.arange(years)
    for s in range(0, N, chunk):
        sl = slice(s, min(s + chunk, N))
        idx = np.minimum(band[sl][:, None] + j[None, :], BANDS - 1)
        delta = gamma[idx] - gamma[np.minimum(band[sl], BANDS - 1)][:, None]
        h = np.clip(expit(z[sl][:, None] + m[None, :years] + delta), 0.0, 1.0 - 1e-12)
        p = np.clip(prepay[idx] * scale, 0.0, 0.95)
        hm = np.repeat(1 - (1 - h) ** (1 / 12), 12, axis=1)
        pm = np.repeat(1 - (1 - p) ** (1 / 12), 12, axis=1)
        surv = np.cumprod((1 - hm) * (1 - pm), axis=1)
        s_prev = np.concatenate([np.ones((len(hm), 1)), surv[:, :-1]], axis=1)
        r, nn, b = rm[sl][:, None], n[sl][:, None], b0[sl][:, None]
        bal = balance_before(b, r, nn, t[None, :] - 1)
        live = (t[None, :] <= nn)
        dm = s_prev * hm * live
        df = (1 + np.maximum(r, 1e-9)) ** (-t[None, :])
        L = len(hm)
        W[sl] = dm.reshape(L, years, 12).sum(2)
        A[sl] = (dm * bal * df).reshape(L, years, 12).sum(2)
        H[sl] = h
    return W, A, H


def scale_to_target(lgd: np.ndarray, weight: np.ndarray, target: float) -> float:
    """Smallest factor k >= 1 with weighted mean of min(1, k x lgd) >= target; 1 if the mean is already there. Bisection."""
    mean = lambda k: float(np.nansum(weight * np.minimum(1.0, k * lgd)) / weight.sum())      # noqa: E731
    if mean(1.0) >= target:
        return 1.0
    lo, hi = 1.0, 1.0
    while mean(hi) < target and hi < 50:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if mean(mid) < target else (lo, mid)
    return hi
