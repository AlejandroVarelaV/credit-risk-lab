"""Realised LGD, no model: reports/json/lgd_realised.json (counts as suppressed cells; means, medians and EAD totals only for shown cells).

  python -m crl.lgd.realised --profile fixture|real
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from crl import config, publish
from crl.lgd import cashflow, sample
from crl.lgd.build import rows_path
from crl.phase1_checks import Builder

# outcome x loss_status combinations that make up each sample category
STATUS_CELLS = {"cured": [("cured", "not_applicable")], "prepaid": [("prepaid", "not_applicable")],
                "liquidated": [("liquidated", "observed"), ("liquidated", "true_zero")],
                "excl_defect": [(o, "defect") for o in ("liquidated", "prepaid", "cured", "censored", "unresolved")],
                "excl_too_recent": [("liquidated", "too_recent")], "excl_suspect_zero": [("liquidated", "suspect_zero")],
                "excl_missing_components": [("liquidated", "missing_components")],
                "excl_censored": [("censored", "not_applicable")], "excl_unresolved": [("unresolved", "not_applicable")]}


def load(profile: str, root: Path | None = None, params: dict | None = None) -> pd.DataFrame:
    """One row per episode with its category, split and, for the estimation sample, realised LGD (raw, floored, target, stressed)."""
    p = params or config.load_params(profile)["lgd"]
    con = config.connect(":memory:")
    df = con.sql(f"""select *, interest_rate_at_default as rate, months_to_resolution as months, zb_removal_upb as removal,
        net_sales_proceeds as nsp, mi_recoveries as mi, non_mi_recoveries as non_mi, total_expenses as expenses
        from read_parquet('{rows_path(profile, root)}') order by loan_id, default_date""").df()
    con.close()
    df["default_date"] = pd.to_datetime(df["default_date"]).dt.date
    df["year"] = [d.year for d in df["default_date"]]
    df["category"] = [sample.category(o, s) for o, s in zip(df["outcome"], df["loss_status"], strict=True)]
    included = df["category"].isin(sample.INCLUDED)
    no_balance = included & ~(df["ebal"] > 0)
    no_rate = (df["category"] == "liquidated") & df["rate"].isna()
    df.loc[no_balance | no_rate, "category"] = "excl_no_balance_or_rate"
    df["split"] = [sample.split(d, i, p) for d, i in zip(df["default_date"], df["loan_id"], strict=True)]

    for col in ("raw", "raw_stress"):
        df[col] = np.where(df["category"].isin(["cured", "prepaid"]), 0.0, np.nan)
    liq = df["category"] == "liquidated"
    x = df[liq]
    args = [x[c].to_numpy("float64") for c in ("ebal", "removal", "nsp", "mi", "non_mi", "expenses", "rate", "months")]
    df.loc[liq, "raw"] = cashflow.raw_lgd(*args)
    df.loc[liq, "raw_stress"] = cashflow.raw_lgd(*args, addon_pp=p["discount_addon_pp"])
    df["floored"] = cashflow.floored(df["raw"])
    df["lgd"] = cashflow.target(df["raw"])
    df["lgd_stress"] = cashflow.target(df["raw_stress"])
    return df


class Cells(Builder):
    """Counts of episodes with their distinct loans, and the EAD total of the same episodes."""

    def __init__(self, per: int) -> None:
        super().__init__()
        self.ead: dict[str, float] = {}
        self.max_per = per

    def add(self, cid: str, rows: pd.DataFrame) -> str:
        self.cell(cid, len(rows), rows["loan_id"].nunique(), self.max_per)
        self.ead[cid] = float(rows["ebal"].sum())
        return cid


def cells_of(df: pd.DataFrame, per: int, p: dict, link: bool = False) -> Cells:
    c = Cells(per)
    years = sorted(df["year"].unique())
    by_year = {y: df[df["year"] == y] for y in years}
    for cat in sample.CATEGORIES:
        rows = df[df["category"] == cat]
        c.add(f"cat.{cat}", rows)
        c.rel(f"cat.{cat}", [c.add(f"y.{y}.{cat}", by_year[y][by_year[y]["category"] == cat]) for y in years])
        parts = []
        for s in ["dev_train", "dev_holdout", "oot"]:
            parts.append(c.add(f"split.{s}.{cat}", rows[rows["split"] == s]))
        dev = c.add(f"split.dev.{cat}", rows[rows["split"].isin(["dev_train", "dev_holdout"])])
        c.rel(dev, parts[:2])
        in_year = {t: [f"y.{y}.{cat}" for y in years if y in set(df.loc[df["split"].isin(s), "year"])]
                   for t, s in (("dev", ["dev_train", "dev_holdout"]), ("oot", ["oot"]))}
        c.rel(dev, in_year["dev"])
        c.rel(f"split.oot.{cat}", in_year["oot"])
        others = [c.add(f"split.{s}.{cat}", rows[rows["split"] == s]) for s in ("gap", "before_dev")]
        c.rel(f"cat.{cat}", [dev, f"split.oot.{cat}", *others])
    # unfinished workouts (the bias of leaving them out is downwards): the three reasons together, total and by default year
    parts = ["excl_censored", "excl_unresolved", "excl_too_recent"]
    open_ = df["category"].isin(parts)
    c.rel(c.add("unfinished.all", df[open_]), [f"cat.{cat}" for cat in parts])
    c.rel("unfinished.all", [c.add(f"unfinished.{y}", by_year[y][by_year[y]["category"].isin(parts)]) for y in years])
    for y in years:
        c.rel(f"unfinished.{y}", [f"y.{y}.{cat}" for cat in parts])
    c.add("all", df)
    c.rel("all", [f"cat.{cat}" for cat in sample.CATEGORIES])
    c.rel("all", [c.add(f"y.{y}.all", by_year[y]) for y in years])
    for y in years:
        c.rel(f"y.{y}.all", [f"y.{y}.{cat}" for cat in sample.CATEGORIES])
    for s in ["dev_train", "dev_holdout", "dev", "oot", "gap", "before_dev"]:
        mask = df["split"].isin(["dev_train", "dev_holdout"]) if s == "dev" else df["split"] == s
        c.rel(c.add(f"split.{s}.all", df[mask]), [f"split.{s}.{cat}" for cat in sample.CATEGORIES])

    # the estimation sample (cured, prepaid, liquidated): the base of every mean
    inc = df["category"].isin(sample.INCLUDED)
    c.rel(c.add("sample.all", df[inc]), [f"cat.{cat}" for cat in sample.INCLUDED])
    for y in years:
        c.rel(c.add(f"sample.y.{y}", by_year[y][by_year[y]["category"].isin(sample.INCLUDED)]), [f"y.{y}.{cat}" for cat in sample.INCLUDED])
    c.rel("sample.all", [f"sample.y.{y}" for y in years])
    for s in ["dev_train", "dev_holdout", "dev", "oot"]:
        mask = df["split"].isin(["dev_train", "dev_holdout"]) if s == "dev" else df["split"] == s
        c.rel(c.add(f"sample.split.{s}", df[mask & inc]), [f"split.{s}.{cat}" for cat in sample.INCLUDED])

    # outcome x loss status
    for cat, combos in STATUS_CELLS.items():
        parts = [c.add(f"os.{o}.{s}", df[(df["outcome"] == o) & (df["loss_status"] == s) & (df["category"] != "excl_no_balance_or_rate")])
                 for o, s in combos]
        extra = df[(df["category"] == "excl_no_balance_or_rate")
                   & pd.Series([(o, s) in combos for o, s in zip(df["outcome"], df["loss_status"], strict=True)], index=df.index, dtype=bool)]
        if len(extra):   # episodes set aside for a missing balance or rate are not in the outcome x status cells of their category
            continue
        c.rel(f"cat.{cat}", parts)

    # liquidated episodes: where raw LGD falls, the balance checks and the signs as filed
    liq = df[df["category"] == "liquidated"]
    raw = liq["raw"]
    bands = {"below0": raw < 0, "exact0": raw == 0, "between": (raw > 0) & (raw <= 1), "above1": raw > 1}
    c.rel("cat.liquidated", [c.add(f"liq.{k}", liq[m]) for k, m in bands.items()])
    zero = df[inc & (df["raw"] <= 0)]
    c.rel(c.add("sample.zero", zero), ["cat.cured", "cat.prepaid", "liq.below0", "liq.exact0"])
    c.rel("sample.all", ["sample.zero", "liq.between", "liq.above1"])
    diff = liq["ebal"] - liq["removal"]
    bands = {"paid_down": diff > 1, "within1": diff.abs() <= 1, "above_ead": diff < -1}
    c.rel("cat.liquidated", [c.add(f"ead.{k}", liq[m]) for k, m in bands.items()])
    odd = {"nsp_positive": liq["nsp"] > 0, "mi_positive": liq["mi"] > 0, "non_mi_positive": liq["non_mi"] > 0,
           "expenses_negative": liq["expenses"] < 0, "removal_zero": liq["removal"] == 0}
    for k, m in odd.items():
        c.rel("cat.liquidated", [c.add(f"odd.{k}", liq[m]), c.add(f"odd.not_{k}", liq[~m])])
    report_cells(c, df, p)
    if link:
        link_public(c, df)
    return c


OUTCOMES = ["liquidated", "prepaid", "cured", "censored", "unresolved"]
LINK_YEARS = [2016, 2017, 2018]   # default years Phase 1 publishes by outcome and disaster flag
DISASTER_YEARS = [2014, 2015, 2016, 2017, 2018]
P1_GROUPS = {"liquidated": ["liquidated"], "prepaid": ["prepaid"], "cured": ["cured"], "censored_unresolved": ["censored", "unresolved"]}
LOSS_STATUSES = ["observed", "true_zero", "too_recent", "suspect_zero", "missing_components"]
HIST_EDGES = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]   # (a, b] of the LGD before the cap; 0 and above 100% apart
# Which cells to keep visible when there is a choice of what to hide (higher first): the sample, split, year, exclusion, unfinished and
# downturn counts; then the figures; then other detail. Cells not listed are bookkeeping and are hidden first.
PREFERRED = (("sample.", "cat.", "split.dev.", "split.oot.", "unfinished.", "dt.", "covid.yes"),
             ("y.", "hist.", "ltv.dev.", "ltv.oot.", "res.", "mi."),
             ("split.", "ltv.", "dis3.", "covid.", "liq.below0", "liq.above1", "ead.paid_down", "ead.above_ead", "odd.nsp_positive",
              "odd.expenses_negative"))


def wanted(c: Cells) -> tuple:
    """Counts the report needs, most important first. Each stays visible if that exposes no small count (publish.keepable)."""
    years = sorted({k.rsplit(".", 1)[1] for k in c.values if k.startswith("sample.y.")})
    outcomes = [*sample.CATEGORIES, "all"]
    ids = ["sample.all", "sample.split.dev", "sample.split.oot",
           *[f"split.{s}.{k}" for s in ("dev", "oot") for k in reversed(outcomes)], *[f"cat.{k}" for k in sample.CATEGORIES],
           *[f"dt.{g}.{k}" for g in ("down", "other") for k in ("all", "loss", "zero")], "liq.below0", "liq.above1",
           *[f"sample.y.{y}" for y in years], *[f"y.{y}.all" for y in years], *[f"unfinished.{y}" for y in years], "unfinished.all",
           *[f"y.{y}.cured" for y in years], "covid.yes", "res.judicial.all", "res.power_of_sale.all",
           *[k for k in c.values if k.startswith("mi.")]]
    return tuple(i for i in ids if i in c.values and c.loans.get(i, c.values[i]) >= publish.MIN_CELL)


def ranks(cells) -> dict:
    return {c: len(PREFERRED) - i for c in cells for i, tier in reversed(list(enumerate(PREFERRED))) if c.startswith(tier)}


def ltv_bucket(updated_ltv: pd.Series, edges: list) -> np.ndarray:
    """0..len(edges) for [a, b) buckets; len(edges) + 1 for a missing value."""
    v = updated_ltv.to_numpy("float64")
    return np.where(np.isnan(v), len(edges) + 1, np.searchsorted(edges, v, side="right"))


def hist_bin(raw: pd.Series) -> np.ndarray:
    """0: no loss (raw <= 0); 1..10: (0, 0.1] .. (0.9, 1]; 11: above 1."""
    return np.searchsorted(HIST_EDGES, raw.to_numpy("float64"), side="left")


MI_GROUPS = ["no", "yes", "unknown"]


def mi_group(mi_pct: pd.Series) -> np.ndarray:
    v = mi_pct.to_numpy("float64")
    return np.where(np.isnan(v), "unknown", np.where(v > 0, "yes", "no"))


def mi_severity(liq: pd.DataFrame, edges: list) -> dict:
    """{group: [per LTV bucket: mean LGD of the liquidated episodes, default- and EAD-weighted, or None under 30 loans]}. If exactly one
    non-empty cell of the table is too small, the next smallest is blanked too, so no mean of a small group follows from a margin."""
    group, bucket = mi_group(liq["mi_pct"]), ltv_bucket(liq["updated_ltv"], edges)
    cells = {(g, b): liq[(group == g) & (bucket == b)] for g in MI_GROUPS for b in range(len(edges) + 2)}
    loans = {k: int(v["loan_id"].nunique()) for k, v in cells.items()}
    blank = [k for k, n in loans.items() if 0 < n < publish.MIN_CELL]
    if len(blank) == 1:
        blank.append(min((k for k, n in loans.items() if n >= publish.MIN_CELL), key=loans.get))

    def value(k: tuple) -> dict | None:
        rows = cells[k]
        if not len(rows) or k in blank:
            return None
        return {"mean": float(rows["lgd"].mean()), "mean_ead": float(np.average(rows["lgd"], weights=rows["ebal"]))}

    return {g: [value((g, b)) for b in range(len(edges) + 2)] for g in MI_GROUPS}


def resolution_bucket(months: pd.Series, edges: list) -> np.ndarray:
    return np.searchsorted(edges, months.to_numpy("float64"), side="right")


def report_cells(c: Cells, df: pd.DataFrame, p: dict) -> None:
    """Counts behind the downturn table, the LTV table, the figures and the disaster comparison."""
    inc = df[df["category"].isin(sample.INCLUDED)]
    years = sorted(df["year"].unique())
    # workouts open when the COVID foreclosure moratoria began
    covid = inc["covid_overlap"].fillna(False).astype(bool)
    c.rel("sample.all", [c.add("covid.yes", inc[covid]), c.add("covid.no", inc[~covid])])
    # downturn against the other years, loss against no loss
    down = inc["year"].isin(p["downturn_years"])
    for name, rows, ys in (("down", inc[down], [y for y in years if y in p["downturn_years"]]),
                           ("other", inc[~down], [y for y in years if y not in p["downturn_years"]])):
        total = c.add(f"dt.{name}.all", rows)
        c.rel(total, [f"sample.y.{y}" for y in ys])
        c.rel(total, [c.add(f"dt.{name}.zero", rows[rows["raw"] <= 0]), c.add(f"dt.{name}.loss", rows[rows["raw"] > 0])])
        # cured and prepaid episodes lose nothing by definition, so a reader can work out the loss-free liquidations of each group
        free = c.add(f"liqzero.{name}", rows[(rows["category"] == "liquidated") & (rows["raw"] <= 0)])
        c.rel(f"dt.{name}.zero", [f"y.{y}.{k}" for y in ys for k in ("cured", "prepaid")] + [free])
    c.rel("sample.zero", ["dt.down.zero", "dt.other.zero"])
    c.rel(c.add("liqzero.all", inc[(inc["category"] == "liquidated") & (inc["raw"] <= 0)]), ["liqzero.down", "liqzero.other"])
    c.rel("liqzero.all", ["liq.below0", "liq.exact0"])
    # updated LTV buckets by split
    n_buckets = len(p["ltv_bucket_edges"]) + 2
    bucket = ltv_bucket(inc["updated_ltv"], p["ltv_bucket_edges"])
    for s, splits in (("dev_train", ["dev_train"]), ("dev_holdout", ["dev_holdout"]), ("oot", ["oot"])):
        m = inc["split"].isin(splits).to_numpy()
        c.rel(f"sample.split.{s}", [c.add(f"ltv.{s}.{b}", inc[m & (bucket == b)]) for b in range(n_buckets)])
    for b in range(n_buckets):
        m = inc["split"].isin(["dev_train", "dev_holdout"]).to_numpy() & (bucket == b)
        c.rel(c.add(f"ltv.dev.{b}", inc[m]), [f"ltv.dev_train.{b}", f"ltv.dev_holdout.{b}"])
    # distribution of LGD
    h = hist_bin(inc["raw"])
    c.rel("sample.all", [c.add(f"hist.{i}", inc[h == i]) for i in range(len(HIST_EDGES) + 1)])
    c.rel("sample.zero", ["hist.0"])
    c.rel("liq.above1", [f"hist.{len(HIST_EDGES)}"])
    # months to resolution of liquidations, by foreclosure regime
    liq = df[df["category"] == "liquidated"]
    b_res = resolution_bucket(liq["months"], p["resolution_month_edges"])
    regimes = ["judicial", "power_of_sale", "unclassified"]
    if not liq["foreclosure_regime"].isin(regimes).all():
        raise ValueError("unknown foreclosure regime")
    for g in regimes:
        rows = liq["foreclosure_regime"] == g
        c.rel(c.add(f"res.{g}.all", liq[rows]), [c.add(f"res.{g}.{i}", liq[rows.to_numpy() & (b_res == i)])
                                                 for i in range(len(p["resolution_month_edges"]) + 1)])
    c.rel("cat.liquidated", [f"res.{g}.all" for g in regimes])
    # liquidations by updated-LTV bucket and mortgage insurance (the severity table); a missing value is its own group, never "no"
    groups = mi_group(liq["mi_pct"])
    bucket_liq = ltv_bucket(liq["updated_ltv"], p["ltv_bucket_edges"])
    for g in MI_GROUPS:
        c.rel(c.add(f"mi.{g}.all", liq[groups == g]), [c.add(f"mi.{g}.{b}", liq[(groups == g) & (bucket_liq == b)]) for b in range(n_buckets)])
    c.rel("cat.liquidated", [f"mi.{g}.all" for g in MI_GROUPS])
    # recent years with and without disaster episodes
    for y in [y for y in DISASTER_YEARS if y in years]:
        for f, flag in (("Y", True), ("N", False)):
            rows = df[(df["year"] == y) & (df["disaster_episode"] == flag)]
            c.add(f"dis3.{y}.{f}.all", rows)
            c.rel(f"dis3.{y}.{f}.all", [c.add(f"dis3.{y}.{f}.{cat}", rows[rows["category"] == cat]) for cat in sample.CATEGORIES])
        for cat in [*sample.CATEGORIES, "all"]:
            c.rel(f"y.{y}.{cat}", [f"dis3.{y}.Y.{cat}", f"dis3.{y}.N.{cat}"])


def link_public(c: Cells, df: pd.DataFrame) -> None:
    """Every LGD episode count of phase1_checks.json, with its equations and tied to the cells here, so that one solver run sees both
    publications and neither can be used to open the other."""
    combos = [(o, s) for cells in STATUS_CELLS.values() for o, s in cells]
    at = df["outcome"].astype(str) + "." + df["loss_status"].astype(str)
    for o, s in combos:
        cid = f"os.{o}.{s}"
        if cid not in c.values:
            c.add(cid, df[at == f"{o}.{s}"])
    for o in OUTCOMES:
        c.rel(c.add(f"out.{o}", df[df["outcome"] == o]), [f"os.{o}.{s}" for oo, s in combos if oo == o])
    liq = df[df["outcome"] == "liquidated"]
    c.rel(c.add("lgd.liquidated.loss", liq[liq["loss_status"].isin(LOSS_STATUSES)]), [f"os.liquidated.{s}" for s in LOSS_STATUSES])
    c.rel(c.add("lgd.liquidated.defect", liq[liq["loss_status"] == "defect"]), ["os.liquidated.defect"])
    c.rel(c.add("lgd.other.defect", df[(df["outcome"] != "liquidated") & (df["loss_status"] == "defect")]),
          [f"os.{o}.defect" for o in OUTCOMES if o != "liquidated"])
    c.rel(c.add("zero.true", liq[liq["loss_status"] == "true_zero"]), ["os.liquidated.true_zero"])
    c.rel(c.add("zero.suspect", liq[liq["loss_status"] == "suspect_zero"]), ["os.liquidated.suspect_zero"])
    c.rel("lgd.liquidated.loss", ["zero.true", "zero.suspect",
                                  c.add("zero.rest", liq[liq["loss_status"].isin(["observed", "too_recent", "missing_components"])])])
    # the disaster flag table (2016-2018), as Phase 1 declares it
    groups = [*P1_GROUPS, "all"]
    for y in [y for y in LINK_YEARS if (df["year"] == y).any()]:
        for f in ["Y", "N", "all"]:
            rows = df[df["year"] == y] if f == "all" else df[(df["year"] == y) & (df["disaster_episode"] == (f == "Y"))]
            for g in groups:
                c.add(f"dis.{y}.{f}.{g}", rows if g == "all" else rows[rows["outcome"].isin(P1_GROUPS[g])])
        for f in ["Y", "N", "all"]:
            c.rel(f"dis.{y}.{f}.all", [f"dis.{y}.{f}.{g}" for g in P1_GROUPS])
        for g in groups:
            c.rel(f"dis.{y}.all.{g}", [f"dis.{y}.Y.{g}", f"dis.{y}.N.{g}"])
        # ties to this publication: cures are never defects; prepaid, liquidated and open outcomes hold the sample part and the rest
        c.rel(f"y.{y}.all", [f"dis.{y}.all.all"])
        for f in ["Y", "N"]:
            c.rel(f"dis.{y}.{f}.all", [f"dis3.{y}.{f}.all"])
            c.rel(f"dis.{y}.{f}.cured", [f"dis3.{y}.{f}.cured"])
            for g in ("prepaid", "liquidated", "censored_unresolved"):
                rest = df[(df["year"] == y) & (df["disaster_episode"] == (f == "Y")) & df["outcome"].isin(P1_GROUPS[g])
                          & ~df["category"].isin(sample.INCLUDED)]
                extra = c.add(f"link.{y}.{f}.{g}", rest)
                inside = [] if g == "censored_unresolved" else [f"dis3.{y}.{f}.{g}"]
                c.rel(f"dis.{y}.{f}.{g}", [*inside, extra])
    for o in OUTCOMES:
        cat = o if o in sample.INCLUDED else f"excl_{o}"
        if o != "liquidated":
            c.rel(f"out.{o}", [f"cat.{cat}", c.add(f"link.defect.{o}", df[(df["outcome"] == o) & (df["category"] == "excl_defect")])])


def phase1_cells(profile: str) -> dict:
    """Cells of phase1_checks.json, shown and hidden (real data only; the fixture has no publication)."""
    path = config.ROOT / "reports" / "json" / "phase1_checks.json"
    if profile != "real" or not path.exists():
        return {}
    return json.loads(path.read_text())["cells"]


def earlier(c: Cells, phase1: dict) -> tuple[tuple, dict]:
    """(public cells, cells that stay hidden) from the earlier publication, under the names used here."""
    names = {k: k for k in phase1 if k in c.values}
    for alias, old in (("out.liquidated", "lgd.liquidated.all"), ("cat.excl_defect", "lgd.all.defect"), ("all", "lgd.all.all")):
        if old in phase1:
            names[alias] = old
    public, hidden = [], {}
    for here, old in names.items():
        cell = phase1[old]
        if cell["m"]:
            hidden[here] = cell["m"]
        elif c.values[here] != cell["v"]:
            raise ValueError(f"cell {here} differs from the value Phase 1 published")
        else:
            public.append(here)
    return tuple(sorted(public)), hidden


def means(rows: pd.DataFrame) -> dict:
    w = rows["ebal"].to_numpy()
    out = {}
    for name, col in (("mean", "lgd"), ("mean_uncapped", "floored"), ("mean_stress", "lgd_stress")):
        v = rows[col].to_numpy()
        out[name], out[f"{name}_ead"] = float(v.mean()), float(np.average(v, weights=w))
    return out


def stats_of(df: pd.DataFrame, c: Cells) -> dict:
    """Derived numbers, each only for a group of 30 loans or more (its exact count may still be hidden to protect another cell)."""
    def shown(cid: str) -> bool:
        return c.loans.get(cid, c.values[cid]) >= publish.MIN_CELL

    inc = df[df["category"].isin(sample.INCLUDED)]
    liq = df[df["category"] == "liquidated"]
    out: dict = {"by_year": {}, "by_split": {}}
    for y in sorted(df["year"].unique()):
        if shown(f"sample.y.{y}"):
            out["by_year"][str(y)] = means(inc[inc["year"] == y])
    for s in ["dev_train", "dev_holdout", "dev", "oot"]:
        if shown(f"sample.split.{s}"):
            rows = inc[inc["split"].isin(["dev_train", "dev_holdout"]) if s == "dev" else inc["split"] == s]
            out["by_split"][s] = means(rows) | {"median": float(rows["lgd"].median()), "p90": float(rows["lgd"].quantile(0.9))}
    if shown("sample.all"):
        # share at 0 to the whole percent only: a finer figure would narrow down hidden counts
        out["overall"] = means(inc) | {"median": float(inc["lgd"].median()), "p90": float(inc["lgd"].quantile(0.9)),
                                       "share_zero": round(float((inc["raw"] <= 0).mean()), 2)}
        out["share_ead_gap_over_1"] = round(float(((liq["ebal"] - liq["removal"]).abs() > 1).mean()), 2)
    if shown("cat.liquidated"):
        diff = liq["ebal"] - liq["removal"]
        out["liquidated"] = means(liq) | {"median": float(liq["lgd"].median()), "p90": float(liq["lgd"].quantile(0.9)),
                                          "ead_minus_removal_median": float(diff.median())}
    if shown("liq.above1"):
        out["mean_excess_above_100"] = float((liq.loc[liq["raw"] > 1, "raw"] - 1).mean())
    diff = liq["ebal"] - liq["removal"]
    if shown("ead.paid_down"):
        out["paid_down_median"] = float(diff[diff > 1].median())
    if shown("ead.above_ead"):
        out["above_ead_median"] = float(-diff[diff < -1].median())
    return out


def publication(df: pd.DataFrame, per: int, p: dict, phase1: dict | None = None) -> dict:
    c = cells_of(df, per, p, link=bool(phase1))
    public, hidden = earlier(c, phase1) if phase1 else ((), {})
    zeros = tuple(k for k, v in c.values.items() if v == 0 and k not in hidden)   # a zero is published: nothing may rely on hiding it
    pub = publish.make(c.values, c.relations, [], fixed=public + zeros, loans=c.loans, per=c.per, hidden=hidden,
                       prefer=ranks(c.values) if phase1 else (), keep=wanted(c) if phase1 else ())
    pub["loans"] |= {k: v for k, v in c.loans.items() if pub["cells"].get(k, {}).get("m") is None}
    off = publish.amounts_hidden(c.ead, {k for k, cell in pub["cells"].items() if cell["m"]}, c.relations)
    pub["ead"] = {k: None if k in off or pub["cells"][k]["m"] else round(v) for k, v in c.ead.items()}
    pub["stats"] = stats_of(df, c) | {"mi_severity": mi_severity(df[df["category"] == "liquidated"], p["ltv_bucket_edges"])}
    pub["kind"] = "results"
    return pub


def out_dir(profile: str, root: Path | None = None) -> Path:
    return config.ROOT / "reports" / "json" if profile == "real" else config.paths(profile, root)["base"] / "reports" / "json"


def write(profile: str, root: Path | None = None) -> dict:
    params = config.load_params(profile)
    pub = publication(load(profile, root), params["max_episodes_per_loan"], params["lgd"], phase1_cells(profile))
    if problems := publish.check(pub):
        raise SystemExit("lgd_realised breaks the suppression rule: " + "; ".join(problems[:10]))
    out = out_dir(profile, root)
    out.mkdir(parents=True, exist_ok=True)
    (out / "lgd_realised.json").write_text(json.dumps(pub, separators=(",", ":"), default=float) + "\n")
    return pub


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    pub = write(ap.parse_args().profile)
    marks = [c["m"] for c in pub["cells"].values()]
    print(f"lgd_realised: cells={len(marks)} <30={marks.count('<30')} s={marks.count('s')}")
