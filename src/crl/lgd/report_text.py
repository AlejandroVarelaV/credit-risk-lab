"""Phase 3 text for the README, read from reports/json/lgd_*.json only (no hand-typed numbers)."""
# ruff: noqa: E501
from __future__ import annotations

import json

from crl import config, publish

JSON = config.ROOT / "reports" / "json"
MODELS = {"two_stage": "Two-stage model", "benchmark": "LTV benchmark"}
SPLITS = {"dev_holdout": "in-time holdout", "oot": "out of time"}
SOURCE_JUDICIAL = "https://www.bostonfed.org/-/media/Documents/Workingpapers/PDF/ppdp1109.pdf"


def pct(v, digits: int = 1) -> str:
    return "(not shown)" if v is None else f"{100 * v:.{digits}f}%"


def points(v, digits: int = 1) -> str:
    """A difference of two rates, in percentage points with its sign."""
    return "(not shown)" if v is None else f"{100 * v:+.{digits}f}"


def num(v, digits: int = 3) -> str:
    return "(not shown)" if v is None else f"{v:.{digits}f}"


def with_ci(x: dict, fmt=pct) -> str:
    return "(not shown)" if x["v"] is None else f"{fmt(x['v'])} ({fmt(x['ci'][0])} to {fmt(x['ci'][1])})"


class LGD:
    def __init__(self, directory=JSON) -> None:
        self.pub = json.loads((directory / "lgd_realised.json").read_text())
        self.model = json.loads((directory / "lgd_model.json").read_text())["figure"]
        self.titles = {n: json.loads((directory / f"{n}.json").read_text()) for n in ("lgd_distribution", "lgd_ltv", "lgd_by_year", "lgd_resolution")}
        self.stats = self.pub["stats"]
        self.p = config.load_params("real")["lgd"]

    def v(self, cid: str):
        return self.pub["cells"][cid]["v"]

    def n(self, cid: str) -> str:
        c = self.pub["cells"][cid]
        return {"<30": f"fewer than {publish.MIN_CELL}", "s": "(hidden)"}[c["m"]] if c["m"] else f"{c['v']:,}"

    def share(self, num_cid: str, den_cid: str, digits: int = 1) -> str:
        a, b = self.v(num_cid), self.v(den_cid)
        return "(hidden)" if a is None or not b else pct(a / b, digits)

    def figure(self, name: str) -> str:
        return f"![{self.titles[name]['alt']}](reports/figures/{name}.png)"


def table(columns: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def metric_rows(r: LGD) -> list[list]:
    rows = []
    for split, words in SPLITS.items():
        for name, label in MODELS.items():
            m = r.model["metrics"][split][name]
            sev, com = m["severity"], m["combined"]
            rows.append([f"{label}, {words}", with_ci(m["auc"], num), with_ci(sev["spearman"], num), with_ci(sev["mae"], num), with_ci(sev["rmse"], num),
                         with_ci(com["mae"], num), with_ci(com["dw"]["predicted"]), with_ci(com["dw"]["realised"])])
    return rows


METRIC_COLUMNS = ["model and sample", "stage 1 AUC", "stage 2 Spearman", "stage 2 MAE", "stage 2 RMSE", "combined MAE", "mean predicted LGD", "mean realised LGD"]


def bias_rows(r: LGD, split: str = "oot") -> list[list]:
    out = []
    for i, label in enumerate(r.model["bucket_labels"]):
        x = r.model["by_bucket"][split][str(i)]["two_stage"]
        out.append([label, *[with_ci(x[w][k], points if k == "bias" else pct) for w, k in (("dw", "predicted"), ("dw", "realised"), ("dw", "bias"), ("ead", "bias"))]])
    return out


def year_rows(r: LGD) -> list[list]:
    out = []
    for y in sorted(r.model["by_year"]):
        x = r.model["by_year"][y]["two_stage"]
        mark = " (downturn)" if int(y) in r.p["downturn_years"] else ""
        out.append([y + mark, with_ci(x["dw"]["realised"]), with_ci(x["dw"]["predicted"]), with_ci(x["dw"]["bias"], points),
                    pct(x["ead"]["realised"]["v"]), pct(x["ead"]["predicted"]["v"])])
    return out


def downturn_rows(r: LGD) -> list[list]:
    d = r.model["downturn"]
    out = []
    for tag, words in (("dw", "default-weighted"), ("ead", "EAD-weighted")):
        x = d["decomposition"][tag]
        if x is None:
            out.append([words, *["(not shown)"] * 7])
            continue
        out.append([words, pct(x["lgd_down"]), pct(x["lgd_other"]), num(x["ratio"], 2), f"{pct(x['q_down'])} / {pct(x['q_other'])}",
                    f"{pct(x['s_down'])} / {pct(x['s_other'])}", points(x["from_cure"]), points(x["from_severity"])])
    return out


DOWNTURN_COLUMNS = ["weighting", "downturn LGD", "other LGD", "ratio", "share with a loss (down / other)", "loss when there is one (down / other)",
                    "points from fewer no-loss endings", "points from deeper losses"]


def bucket_names(edges: list) -> list[str]:
    return [f"under {edges[0]}", *[f"{a}-{b}" for a, b in zip(edges[:-1], edges[1:], strict=True)], f"{edges[-1]} and over", "no value"]


MI_COLUMNS = ["updated LTV", "no insurance: episodes", "mean LGD", "EAD-weighted", "insured: episodes", "mean LGD (insured)", "EAD-weighted (insured)"]


def mi_rows(r: LGD) -> list[list]:
    sev, out = r.stats["mi_severity"], []
    for b, name in enumerate(bucket_names(r.p["ltv_bucket_edges"])):
        if all(r.v(f"mi.{g}.{b}") == 0 for g in sev):
            continue
        row = [name]
        for g in ("no", "yes"):
            x = sev[g][b] or {}
            row += [r.n(f"mi.{g}.{b}"), pct(x.get("mean")), pct(x.get("mean_ead"))]
        out.append(row)
    return out


def mi_reading(severity: dict, names: list[str], step: float = 0.05) -> str:
    """What the table shows, each group read over all of its own shown buckets. A group "rises" if its highest mean is at least `step`
    above the mean of its lowest shown LTV bucket. Full support for an offset needs a rise without insurance that lasts to the top bucket
    and none with insurance; a rise that stops earlier is partial support."""
    shown = {g: [(b, x["mean"]) for b, x in enumerate(severity[g]) if x] for g in ("no", "yes")}
    if min(len(v) for v in shown.values()) < 2:
        return "Too few buckets can be shown to read a pattern."
    none, insured = shown["no"], shown["yes"]
    both = [(severity["no"][b]["mean"], v) for b, v in insured if severity["no"][b]]
    lower = sum(b < a for a, b in both)
    level = "in every bucket" if lower == len(both) else f"in {lower} of {len(both)} buckets"
    peak = max(none, key=lambda x: x[1])
    rises_none = peak[1] - none[0][1] >= step
    rises_insured = max(v for _, v in insured) - insured[0][1] >= step
    out = f"Insured liquidations lost less than uninsured ones {level} where both are shown. "
    if rises_none:
        out += f"Without insurance the mean rises from {pct(none[0][1])} ({names[none[0][0]]}) to {pct(peak[1])} ({names[peak[0]]})"
        out += "" if peak == none[-1] else f" and then levels off or falls ({pct(none[-1][1])} at {names[none[-1][0]]})"
    else:
        out += f"Without insurance the mean does not rise with LTV ({pct(none[0][1])} at {names[none[0][0]]}, at most {pct(peak[1])})"
    out += f"; with insurance it runs from {pct(min(v for _, v in insured))} to {pct(max(v for _, v in insured))} from {names[insured[0][0]]} upwards. "
    if rises_none and not rises_insured:
        if peak == none[-1]:
            out += "This is consistent with mortgage insurance recoveries offsetting LTV for insured loans."
        else:
            out += (f"This supports the idea that insurance recoveries offset LTV only in part: insured loans show no rise, but above "
                    f"{names[peak[0]]} uninsured ones show none either, so insurance does not explain why severity is flat at high LTV.")
    else:
        out += ("Insurance goes with a lower level of loss; the table does not show it offsetting a rise with LTV that uninsured loans "
                "have and insured ones lack.")
    if insured[0][0] > none[0][0]:
        out += f" No insured mean is shown for {names[none[0][0]]}, so that end cannot be compared."
    return out


MI_INTRO = ("Severity here is the mean LGD of liquidated episodes (floored at 0, capped at 100%), all default years together, by updated LTV "
            "at default and by whether the loan had mortgage insurance. Other differences between the groups are not held constant. A mean is not "
            "shown for a group under 30 loans; if only one group is that small, the next smallest is blanked with it.")


def fall_sentence(r: LGD) -> str:
    f = r.model["oot_fall"]
    a, b = f["two_stage.dw"], f["two_stage.ead"]
    return (f"Default-weighted, realised mean LGD fell by {points(a['realised_fall']['v'])[1:]} points from development to out of time and the two-stage model predicts a fall of "
            f"{points(a['predicted_fall']['v'])[1:]} points: **{pct(a['share']['v'], 0)}** of the drop (95% interval {pct(a['share']['ci'][0], 0)} to {pct(a['share']['ci'][1], 0)}) "
            f"comes through its features alone. EAD-weighted: {points(b['realised_fall']['v'])[1:]} points realised, {points(b['predicted_fall']['v'])[1:]} predicted, {pct(b['share']['v'], 0)}. "
            "Neither stage is recalibrated to the out-of-time period.")


def readme_section() -> str:
    r = LGD()
    p, st = r.p, r.stats
    sample_rows = [[label, r.n(f"cat.{c}"), use] for c, label, use in (
        ("cured", "cured", "in the sample, LGD 0"), ("prepaid", "prepaid", "in the sample, LGD 0"),
        ("liquidated", "liquidated, loss observed or true zero", "in the sample, computed"), ("excl_defect", "defect", "excluded"),
        ("excl_too_recent", "liquidated too recently", "excluded"), ("excl_suspect_zero", "suspect zero loss", "excluded"),
        ("excl_missing_components", "missing loss components", "excluded"), ("excl_censored", "censored", "excluded"),
        ("excl_unresolved", "still unresolved", "excluded"), ("excl_no_balance_or_rate", "no balance or rate at default", "excluded"))]
    avg_rows = []
    for key, label in (("dev", "development, defaults 2007-2012"), ("oot", "out of time, defaults 2014-2018")):
        x = st["by_split"][key]
        avg_rows.append([label, r.n(f"sample.split.{key}"), pct(x["mean"]), pct(x["mean_ead"]), pct(x["mean_stress"]), pct(x["mean_stress_ead"])])
    stage_words = {"loss": "stage 1, P(loss)", "severity": "stage 2, severity"}
    kept = [[stage_words[s], ", ".join(v["variable"] for v in r.model["stages"][s]["variables"]),
             "; ".join(f"{d['variable']} ({d['reason']})" for d in r.model["stages"][s]["dropped"]) or "none"] for s in stage_words]
    return f"""## Phase 3: LGD model

### Realised LGD

`LGD = (EAD - PV(net sale proceeds + MI recoveries + non-MI recoveries) + PV(expenses)) / EAD`

- **EAD** is the balance at default. Balance paid down after default, `max(EAD - removal UPB, 0)`, counts as a recovery; a removal balance above EAD is not counted.
- **Discounting:** every cash flow is dated at resolution (the files give totals, not dates) and discounted monthly at the loan's rate at default / 12.
  Sensitivity: the rate plus {p['discount_addon_pp']:.0f} points.
- **Excluded from the formula:** delinquent accrued interest (so that time value is not counted twice) and cramdown costs.
- **Signs:** recoveries are negative in the files; a field with the other sign is kept as filed ({r.n('odd.nsp_positive')} positive sale proceeds, {r.n('odd.expenses_negative')} negative expenses).
- **Floor and cap:** a negative LGD is set to 0 (number of such liquidations: {r.n('liq.below0')}). The model target is capped at 100%: {r.n('liq.above1')} liquidations are above it
  ({r.share('liq.above1', 'sample.all')} of the sample), by {pct(st.get('mean_excess_above_100'))} of EAD on average.
- **EAD against the removal balance:** {pct(st.get('share_ead_gap_over_1'), 0)} of liquidations differ by more than $1. {r.n('ead.paid_down')} were paid down (median ${st.get('paid_down_median', 0):,.0f}),
  {r.n('ead.above_ead')} left with more than EAD (median ${st.get('above_ead_median', 0):,.0f}).

### Sample

{table(["outcome of the default episode", "episodes", "use"], sample_rows)}

Cured and prepaid episodes have LGD 0 by definition. Development is defaults starting {p['dev_first_default'][:4]}-{p['dev_last_default'][:4]} (a {p['holdout_share']:.0%} holdout by loan, its own seed),
out of time {p['oot_first_default'][:4]}-{p['oot_last_default'][:4]}; defaults before {p['dev_first_default'][:4]} and in 2013 are in no split.

{table(["sample", "episodes", "mean LGD", "mean LGD, EAD-weighted", "mean, discount +5 points", "the same, EAD-weighted"], avg_rows)}

{r.figure('lgd_distribution')}

### Liquidated severity, LTV and mortgage insurance

{MI_INTRO}

{table(MI_COLUMNS, mi_rows(r))}

{mi_reading(st['mi_severity'], bucket_names(p['ltv_bucket_edges']))}

### Model

Expected LGD = P(loss) x E[LGD | loss]. **Stage 1** is a logistic regression for P(loss) (the other side of "cured, prepaid or no loss") on weight-of-evidence bins
with the Phase 2 rules. **Stage 2** is a fractional logit for the capped LGD of the episodes with a loss; each bin is coded as the logit of its mean minus the logit of the overall mean.
A coefficient with the wrong sign drops its variable. Standard errors are clustered by loan. The **benchmark** is the development mean LGD of the updated-LTV bucket.
Features are what is known in the default month; nothing about the resolution is used.

{table(["stage", "variables kept", "dropped"], kept)}

### Results

{table(METRIC_COLUMNS, metric_rows(r))}

Brackets are 95% intervals from resamples of loans.

{fall_sentence(r)}

{table(["updated LTV, out of time", "predicted", "realised", "bias, points", "bias, EAD-weighted"], bias_rows(r))}

{r.figure('lgd_ltv')}

{table(["default year", "realised", "predicted", "bias, points", "realised, EAD-weighted", "predicted, EAD-weighted"], year_rows(r))}

### Downturn

Downturn defaults are those starting {p['downturn_years'][0]}-{p['downturn_years'][-1]}, against all other defaults of the sample. With `q` the share of defaults that lose money and
`S` the mean LGD of those, LGD = q x S, and the difference is split in this order: `(q_down - q_other) x S_other` (fewer no-loss endings, at the other years' severity)
plus `q_down x (S_down - S_other)` (deeper losses, at the downturn share).

{table(DOWNTURN_COLUMNS, downturn_rows(r))}

{r.figure('lgd_by_year')}

### Resolution time

Judicial foreclosure states are a fixed list taken from Table 2 of [Gerardi, Lambie-Hanson and Willen (2011)]({SOURCE_JUDICIAL}), Boston Fed Public Policy Discussion Paper 11-9
(the Rao and Walsh 2009 classification): {", ".join(p['judicial_states'])}. The paper's introduction speaks of 20 judicial states, its table lists {len(p['judicial_states'])}; the table is used.
{", ".join(p['unclassified_territories'])} are unclassified.

{r.figure('lgd_resolution')}
"""


def limitations() -> str:
    r = LGD()
    two, bench = (r.model["metrics"]["oot"][m]["auc"] for m in ("two_stage", "benchmark"))
    ranks = "no better than" if two["ci"][0] <= bench["ci"][1] else "better than"
    year = r.model["by_year"]["2008"]["two_stage"]["dw"]
    down = r.model["downturn"]["decomposition"]
    observed = "; ".join(f"{pct(down[t]['lgd_down'])} {w}" for t, w in (("dw", "default-weighted"), ("ead", "EAD-weighted")) if down[t])
    side = "under" if year["bias"]["v"] < 0 else "over"
    return f"""- **Stage 1 ranks {ranks} the LTV benchmark out of time:** AUC {with_ci(two, num)} against {with_ci(bench, num)}.
- **The model {side}-predicts 2008 by {100 * abs(year['bias']['v']):.1f} points** ({pct(year['predicted']['v'])} predicted, {pct(year['realised']['v'])} realised).
  Downturn use should rely on the observed downturn LGD ({observed}), not on the model.
- **LGD has no dated cash flows.** Sale proceeds, recoveries and expenses are totals, all dated at resolution.
- **Unfinished workouts are left out**, which biases LGD downwards: {r.n('unfinished.all')} default episodes are liquidated too recently, censored or unresolved.
  By default year: {"; ".join(f"{y}: {r.n(f'unfinished.{y}')}" for y in sorted(c.split('.')[1] for c in r.pub['cells'] if c.startswith('unfinished.') and c != 'unfinished.all'))}.
- **COVID moratoria lengthened some workouts:** {r.n('covid.yes')} episodes of the LGD sample were open when they began.
- **US practice.** Foreclosure law, mortgage insurance and the judicial / power-of-sale split are American; LGD levels do not carry over to the EU.
- **The judicial flag is by state and static;** it ignores changes of law and practice over the period."""
