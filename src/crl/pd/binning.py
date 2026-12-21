"""Monotone WoE binning on the development training set only, IV screening and correlation screening.

WoE convention: WoE = ln(share of non-defaults / share of defaults) in the bin, so a positive WoE means safer than average and the logistic
coefficient on a WoE column is expected to be negative. Numeric bins are `[edge_i, edge_i+1)`.

Rules (config/params.yml, section pd):
- continuous and nominal variables: optbinning, at most `max_bins` bins, at least `min_bin_share` of rows per regular bin, monotone where declared;
- discrete behavioural variables: natural categories, pooled-adjacent-violators for the declared direction, then adjacent categories are merged
  until every bin holds `discrete_min_defaults` defaults and `discrete_min_nondefaults` non-defaults;
- a missing value has its own bin (DTI: two, split by `dti_missing_split`); a missing bin with fewer than `missing_min_defaults` defaults, or
  no rows, is merged into the regular bin with the nearest default rate (no rows: the bin whose WoE is nearest 0).
Bins are fitted, then recounted here with `finish`, so every published number comes from one code path.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

NUMERIC = ["fico", "ltv", "cltv", "dti", "orig_rate", "orig_spread", "orig_term", "units", "n_borrowers", "mi_pct", "months_since_first_payment",
           "current_status", "worst_status_12m", "n_30plus_12m", "previously_defaulted", "modified_flag", "updated_ltv", "current_balance",
           "orig_ltv", "ebal", "modified_before_default", "hpi_12m_change_state", "hpi_12m_change_national"]
CATEGORICAL = ["purpose", "occupancy", "property_type", "channel", "state", "harp_indicator"]
SMOOTH = 0.5  # added to good and bad counts of a bin when computing WoE, so an empty cell cannot give an infinite value


def n_missing(spec: dict) -> int:
    return len(spec["missing_names"])


def raw_assign(spec: dict, x: pd.Series, aux: pd.Series | None = None) -> np.ndarray:
    """Index per value before any merge of missing bins: 0..k-1 regular bins, k + g for missing group g (also for unseen categories)."""
    k = len(spec["bins"])
    if spec["kind"] == "numeric":
        v = pd.to_numeric(x, errors="coerce").to_numpy(dtype="float64")
        idx = np.searchsorted(np.asarray(spec["splits"], dtype="float64"), v, side="right")
        miss = np.isnan(v)
    else:
        lookup = {c: i for i, b in enumerate(spec["bins"]) for c in b["cats"]}
        xc = x if isinstance(x.dtype, pd.CategoricalDtype) else x.astype("category")
        per_cat = np.array([lookup.get(c, -1) for c in xc.cat.categories] + [-1], dtype="int64")
        idx = per_cat[xc.cat.codes.to_numpy()]            # code -1 (missing) indexes the last entry
        miss = idx < 0
    grp = np.zeros(len(x), dtype="int64")
    if n_missing(spec) > 1 and aux is not None:
        grp = (aux.to_numpy() == spec["missing_split_value"]).astype("int64")
    return np.where(miss, k + grp, idx)


def assign(spec: dict, x: pd.Series, aux: pd.Series | None = None) -> np.ndarray:
    """Final bin index per value (0..k-1), after merging missing bins into regular ones where the rule says so; unmerged missing bins are k + g."""
    idx = raw_assign(spec, x, aux)
    k = len(spec["bins"])
    for g, m in enumerate(spec["missing"]):
        if m["merged_into"] is not None:
            idx = np.where(idx == k + g, m["merged_into"], idx)
    return idx


def finish(spec: dict, x: pd.Series, y: np.ndarray, aux: pd.Series | None = None, missing_min_defaults: int = 100) -> dict:
    """Recount on the training data, merge small missing bins, then event rate, WoE and IV (own code, independent of optbinning)."""
    k = len(spec["bins"])
    m = n_missing(spec)
    idx = raw_assign(spec, x, aux)
    n = np.bincount(idx, minlength=k + m)[: k + m].astype("int64")
    bad = np.bincount(idx, weights=y, minlength=k + m)[: k + m].astype("int64")
    spec["missing"] = [{"name": nm, "merged_into": None} for nm in spec["missing_names"]]
    rate = np.divide(bad, n, out=np.zeros(k + m), where=n > 0)
    n_reg, bad_reg = n[:k].copy(), bad[:k].copy()
    for g in range(m):
        cells = {"n_raw": int(n[k + g]), "bad_raw": int(bad[k + g])}
        spec["missing"][g].update(cells)
        if bad[k + g] < missing_min_defaults and k > 0:
            if n[k + g] > 0:
                t = int(np.argmin(np.abs(rate[:k] - rate[k + g])))
            else:
                w0 = np.log(((n_reg - bad_reg + SMOOTH) / (n_reg - bad_reg).sum()) / ((bad_reg + SMOOTH) / max(bad_reg.sum(), 1)))
                t = int(np.argmin(np.abs(w0)))
            spec["missing"][g]["merged_into"] = t
            n_reg[t] += n[k + g]
            bad_reg[t] += bad[k + g]
    cells_n = list(n_reg) + [n[k + g] for g in range(m) if spec["missing"][g]["merged_into"] is None]
    cells_b = list(bad_reg) + [bad[k + g] for g in range(m) if spec["missing"][g]["merged_into"] is None]
    cn, cb = np.array(cells_n), np.array(cells_b)
    good = cn - cb
    G, B = good.sum(), cb.sum()
    pg, pb = (good + SMOOTH) / (G + SMOOTH), (cb + SMOOTH) / (B + SMOOTH)
    woe = np.log(pg / pb)
    for i in range(k):
        spec["bins"][i].update(n=int(cn[i]), bad=int(cb[i]), woe=float(woe[i]))
    j = k
    for g in range(m):
        mg = spec["missing"][g]
        if mg["merged_into"] is None:
            mg.update(n=int(cn[j]), bad=int(cb[j]), woe=float(woe[j]))
            j += 1
        else:
            mg.update(n=0, bad=0, woe=float(woe[mg["merged_into"]]))
    spec["iv"] = float(sum((pg[i] - pb[i]) * woe[i] for i in range(len(cn)) if cn[i]))
    total = int(n.sum())
    spec["total"] = total
    spec["min_bin_share"] = float(min((cn[i] for i in range(k)), default=0) / total)
    spec["min_bin_defaults"] = int(min(cb[:k])) if k else 0
    spec["min_bin_nondefaults"] = int(min(cn[:k] - cb[:k])) if k else 0
    spec["missing_share"] = float(sum(n[k:]) / total)
    rates = [spec["bins"][i]["bad"] / spec["bins"][i]["n"] for i in range(k) if spec["bins"][i]["n"]]
    spec["event_rates"] = rates
    d = spec.get("monotone", 0)
    spec["monotone_ok"] = all((b - a) * d >= -1e-12 for a, b in zip(rates, rates[1:], strict=False)) if d and spec["kind"] == "numeric" else None
    spec["woe_ok"] = all((spec["bins"][i]["woe"] > spec["bins"][i + 1]["woe"]) == (rates[i] < rates[i + 1])
                         for i in range(len(rates) - 1) if rates[i] != rates[i + 1]) if k == len(rates) else None
    return spec


def _new_spec(name, kind, direction, status, note, missing_names, split_value=None):
    spec = {"var": name, "kind": kind, "monotone": direction, "status": status, "note": note, "missing_names": missing_names}
    if split_value is not None:
        spec["missing_split_value"] = split_value
    return spec


def fit_discrete(name: str, x: pd.Series, y: np.ndarray, direction: int, min_def: int, min_nondef: int, max_bins: int,
                 missing_min_defaults: int = 100) -> dict:
    """Natural categories -> pool adjacent violators of `direction` -> merge adjacent until >= min_def defaults and >= min_nondef non-defaults."""
    v = pd.to_numeric(x, errors="coerce").to_numpy("float64")
    ok = ~np.isnan(v)
    vals = np.unique(v[ok])
    grp = [[float(c)] for c in vals]
    cnt = {float(c): (int(((v == c) & ok).sum()), int(y[(v == c) & ok].sum())) for c in vals}

    def stats(g):
        n_ = sum(cnt[c][0] for c in g)
        b_ = sum(cnt[c][1] for c in g)
        return n_, b_, (b_ / n_ if n_ else 0.0)

    if direction:  # pool adjacent violators
        changed = True
        while changed:
            changed = False
            for i in range(len(grp) - 1):
                if (stats(grp[i + 1])[2] - stats(grp[i])[2]) * direction < 0:
                    grp[i:i + 2] = [grp[i] + grp[i + 1]]
                    changed = True
                    break
    while len(grp) > 1:
        bad_i = [i for i, g in enumerate(grp) if stats(g)[1] < min_def or stats(g)[0] - stats(g)[1] < min_nondef]
        if not bad_i and len(grp) <= max_bins:
            break
        if bad_i:
            i = min(bad_i, key=lambda j: stats(grp[j])[1])
            cand = [j for j in (i - 1, i + 1) if 0 <= j < len(grp)]
            j = min(cand, key=lambda j: abs(stats(grp[j])[2] - stats(grp[i])[2]))
        else:  # too many bins: merge the closest adjacent pair
            i = min(range(len(grp) - 1), key=lambda t: abs(stats(grp[t + 1])[2] - stats(grp[t])[2]))
            j = i + 1
        lo, hi = min(i, j), max(i, j)
        grp[lo:hi + 1] = [grp[lo] + grp[hi]]
    splits = [(max(grp[i]) + min(grp[i + 1])) / 2 for i in range(len(grp) - 1)]
    spec = _new_spec(name, "numeric", direction, "DISCRETE", None, ["missing"])
    spec.update(splits=splits, bins=[{} for _ in grp], categories=[[c for c in g] for g in grp])
    return finish(spec, x, y, None, missing_min_defaults)


def fit_variable(name: str, x: pd.Series, y: np.ndarray, direction: int, max_bins: int, min_share: float, aux: pd.Series | None = None,
                 missing_split_value: str | None = None, missing_min_defaults: int = 100) -> dict:
    """optbinning fit. direction: +1 risk rises with the variable, -1 falls, 0 free. Falls back to an unconstrained fit and says so if infeasible."""
    from optbinning import OptimalBinning

    kind = "numeric" if name in NUMERIC else "categorical"
    trend = {1: "ascending", -1: "descending", 0: "auto"}[direction] if kind == "numeric" else "auto"
    xv = pd.to_numeric(x, errors="coerce").to_numpy("float64") if kind == "numeric" else x.to_numpy(dtype=object)

    def run(tr):
        dt = "numerical" if kind == "numeric" else "categorical"
        extra = {"monotonic_trend": tr} if kind == "numeric" else {}
        ob = OptimalBinning(name=name, dtype=dt, max_n_bins=max_bins, min_bin_size=min_share, solver="cp", **extra)
        ob.fit(xv, y)
        return ob

    ob = run(trend)
    note = None
    if ob.status not in ("OPTIMAL", "FEASIBLE") and trend != "auto":
        note = f"constrained fit ({trend}) status {ob.status}; unconstrained fit used"
        ob = run("auto")
    names = ["missing"] if missing_split_value is None else ["missing, other", "missing, HARP"]
    spec = _new_spec(name, kind, direction, ob.status, note, names, missing_split_value)
    if kind == "numeric":
        spec["splits"] = [float(s) for s in ob.splits]
        spec["bins"] = [{} for _ in range(len(spec["splits"]) + 1)]
    else:
        spec["bins"] = [{"cats": [str(c) for c in g]} for g in ob.splits]
    return finish(spec, x, y, aux, missing_min_defaults)


def label(spec: dict, i: int) -> str:
    if spec["kind"] == "categorical":
        c = spec["bins"][i]["cats"]
        return ",".join(sorted(c)) if len(c) <= 6 else f"{len(c)} categories"
    if "categories" in spec:
        c = spec["categories"][i]
        return f"{c[0]:g}" if len(c) == 1 else f"{min(c):g} to {max(c):g}"
    s = spec["splits"]
    lo = "-inf" if i == 0 else f"{s[i - 1]:g}"
    hi = "inf" if i == len(s) else f"{s[i]:g}"
    return f"[{lo}, {hi})"


def woe_vector(spec: dict) -> np.ndarray:
    return np.array([b["woe"] for b in spec["bins"]] + [m["woe"] for m in spec["missing"]], dtype="float32")


def woe_matrix(specs: dict[str, dict], df: pd.DataFrame, aux_col: str | None = None) -> pd.DataFrame:
    out = {}
    for name, spec in specs.items():
        if spec["kind"] != "numeric":          # a category that no bin knows must not silently become "missing" (values are never printed)
            known = {c for b in spec["bins"] for c in b["cats"]}
            unseen = int((df[name].notna() & ~df[name].isin(known)).sum())
            if unseen:
                raise ValueError(f"{name}: {unseen} rows hold a category that no bin knows; the bins and the data are out of step")
        aux = df[aux_col] if (aux_col and n_missing(spec) > 1) else None
        out[name] = woe_vector(spec)[assign(spec, df[name], aux)]
    return pd.DataFrame(out, index=df.index)


def correlation_screen(specs: dict[str, dict], W: pd.DataFrame, cmax: float) -> tuple[list[str], list[dict]]:
    """Greedy by IV: a variable is kept unless |corr| with an already kept (higher IV) variable exceeds cmax. Returns kept names and all pairs above cmax."""
    order = sorted(W.columns, key=lambda v: -specs[v]["iv"])
    corr = W.corr().abs()
    pairs = [{"a": a, "b": b, "corr": float(corr.loc[a, b]), "iv_a": specs[a]["iv"], "iv_b": specs[b]["iv"]}
             for i, a in enumerate(order) for b in order[i + 1:] if corr.loc[a, b] > cmax]
    kept: list[str] = []
    for v in order:
        if all(corr.loc[v, k] <= cmax for k in kept):
            kept.append(v)
    return kept, pairs


def save(specs: dict, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(specs, indent=1, sort_keys=True))
