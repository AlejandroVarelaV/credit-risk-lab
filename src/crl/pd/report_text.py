"""Text for the README and the explanation page, read from reports/json/pd_results.json only (no hand-typed numbers)."""
# ruff: noqa: E501
from __future__ import annotations

import json

from crl import config, publish

JSON = config.ROOT / "reports" / "json"
MODEL = {"scorecard": "Scorecard", "xgb": "XGBoost"}
SAMPLE = {"in_time": "in-time holdout", "oot_all": "out of time, all defaults", "oot_ex_disaster": "out of time, without disaster defaults"}


class PD:
    def __init__(self, directory=JSON) -> None:
        self.pub = json.loads((directory / "pd_results.json").read_text())
        self.f = self.pub["figure"]
        self.p = config.load_params("real")["pd"]

    def n(self, cid: str) -> str:
        c = self.pub["cells"][cid]
        return {"<30": f"fewer than {publish.MIN_CELL}", "s": "(hidden)"}[c["m"]] if c["m"] else f"{c['v']:,}"

    def v(self, cid: str):
        return self.pub["cells"][cid]["v"]

    def m(self, model: str, sample: str) -> dict:
        return self.f["metrics"][model][sample]

    def auc(self, model, sample) -> str:
        x = self.m(model, sample)
        return f"{x['auc']:.3f} ({x['auc_ci'][0]:.3f}-{x['auc_ci'][1]:.3f})"

    def gini(self, model, sample) -> str:
        x = self.m(model, sample)
        return f"{x['gini']:.3f} ({x['gini_ci'][0]:.3f}-{x['gini_ci'][1]:.3f})"

    def ks(self, model, sample) -> str:
        x = self.m(model, sample)
        return f"{x['ks']:.3f} ({x['ks_ci'][0]:.3f}-{x['ks_ci'][1]:.3f})"

    def bounds(self) -> list[str]:
        e = self.f["scorecard"]["scale"]["edges"]
        pc = lambda x: f"{100 * x:.2f}%"  # noqa: E731
        return [f"below {pc(e[0])}"] + [f"{pc(a)} to {pc(b)}" for a, b in zip(e, e[1:], strict=False)] + [f"{pc(e[-1])} and above"]

    def dropped_text(self) -> str:
        """Why each variable dropped for a wrong sign was dropped, with its univariate default rates (development training rows)."""
        out = []
        for d in self.f["scorecard"]["dropped_in_selection"]:
            if d["reason"] != "wrong sign" or "path" not in d:
                continue
            v, path = d["variable"], d["path"]
            detail = next((x for x in self.f["dropped_detail"] if x["variable"] == v), None)
            rates = "; ".join(f"{b['bin']}: {self.n(b['rows'])} rows, {self.n(b['defaults'])} defaults, "
                              + (f"{100 * self.v(b['defaults']) / self.v(b['rows']):.2f}% defaulted" if not self.pub["cells"][b["defaults"]]["m"] and not self.pub["cells"][b["rows"]]["m"] else "rate hidden")  # noqa: E501
                              for b in detail["bins"]) if detail else "not published"
            flips = ", ".join(f"`{o}`" for o in path["wrong_sign_with"]) or "no single variable"
            out.append(f"- `{v}`. Alone it has the right sign (coefficient {path['alone']:+.2f}, z {path['alone_z']:+.1f}) and higher default rates in its risky bin. "
                       f"Univariate default rates, development training rows: {rates}. Its coefficient turns positive (the wrong sign) as soon as {flips} "
                       f"is added to it, and in the model with the other candidates it is {d['coef']:+.3f} (z {d['z']:+.1f}). With the sign the economics require it cannot be used alongside the other variables: what it adds is already carried by them, and the opposite sign it takes has no economic reading. It was dropped and the model refitted, as the selection rule requires.")
        return "\n".join(out)

    def extrapolation_text(self) -> str:
        out = []
        for v, d in self.f.get("extrapolation", {}).items():
            yrs = {k: t for k, t in d["years"].items() if k.startswith("oot:")}
            dev = [t for k, t in d["years"].items() if k.startswith("dev_train:")]
            if not yrs or d["top_edge"] is None:
                continue
            psi_ = self.f["extrapolated_psi"][v]
            worst = max((k for k in psi_ if k.startswith("oot:")), key=lambda k: psi_[k])
            last = max(yrs)
            lt = yrs[last]
            dev_top = sum(self.v(t["top_bin"]) for t in dev) / sum(self.v(t["rows"]) for t in dev)
            out.append(f"- **`{v}` drifts strongly out of time** (PSI up to {psi_[worst]:.2f}, in {worst.split(':')[1]}). Out-of-time loans are older than the development "
                       f"loans were: in {last.split(':')[1]}, {100 * self.v(lt['top_bin']) / self.v(lt['rows']):.1f}% of rows fall in the top bin (above {d['top_edge']:g} months) "
                       f"against {100 * dev_top:.1f}% of development training rows, and {self.n(lt['beyond'])} rows lie beyond the largest value in the development training "
                       f"rows. The top bin is open-ended, so for these loans the scorecard extrapolates the points of that bin and the model has no evidence about how "
                       f"loans of that age behave.")
        return "\n".join(out)

    def channel_facts(self) -> dict:
        """Pooled channel shares by vintage range and the 2005-2007 default rates by channel, from the published cells only."""
        m = self.f["channel_mix"]

        def pooled(first: int, last: int, ch: str):
            rows = [r for r in m["by_vintage"] if first <= int(r["key"]) <= last]
            cells = [r["cells"][ch] for r in rows]
            if not rows or any(self.pub["cells"][x]["m"] for x in cells + [r["total"] for r in rows]):
                return None
            return 100 * sum(self.v(x) for x in cells) / sum(self.v(r["total"]) for r in rows)

        def f(x) -> str:
            return "n/a" if x is None else f"{x:.1f}%"

        early = {x["group"]: x["channels"] for x in m["groups"]}.get("2005-2007", {})

        def drate(ch):
            t = early.get(ch)
            if not t or self.pub["cells"][t["rows"]]["m"] or self.pub["cells"][t["defaults"]]["m"]:
                return None
            return f"{100 * self.v(t['defaults']) / self.v(t['rows']):.2f}%"

        parts_e = [pooled(2005, 2007, c) for c in "BCT"]
        parts_l = [pooled(2009, 2016, c) for c in "BCT"]
        return {"f": f, "pooled": pooled, "rate_T": drate("T"), "rate_R": drate("R"),
                "tp_early": None if None in parts_e else sum(parts_e), "tp_late": None if parts_l[0] is None or parts_l[1] is None else sum(x or 0 for x in parts_l)}

    def channel_log(self) -> str:
        k = self.channel_facts()
        return (f"- **Channel codes collapsed.** `B` (broker), `C` (correspondent) and `T` (third party, not specified) are one `third party` group against retail (`R`); "
                f"a missing channel stays missing. `T` disappears after the 2008 vintage and is replaced by `B` and `C` (in the 2005-2007 vintages `T` holds {k['f'](k['pooled'](2005, 2007, 'T'))} of rows, "
                f"from the 2009 vintage {k['f'](k['pooled'](2009, 2016, 'T'))}), so `T` alone mixes channel and era. Evidence that the third-party signal is real: within the 2005-2007 "
                f"vintages, where `T` stands for third party as a whole, `T` loans defaulted at {k['rate_T']} against {k['rate_R']} for retail. See the channel mix tables below.")

    def channel_block(self) -> str:
        """Channel mix tables (share of rows by vintage and by observation year) and what they show, from the published cells only."""
        m = self.f.get("channel_mix")
        if not m:
            return ""
        chans = m["channels"]

        def share(cid: str, tot: str) -> str:
            a, b = self.v(cid), self.v(tot)
            return "(hidden)" if self.pub["cells"][cid]["m"] or not b else f"{100 * a / b:.1f}%"

        def table(part: str, head: str) -> str:
            lines = [f"| {head} | rows | " + " | ".join(f"`{c}`" for c in chans) + " |", "|---|---|" + "---|" * len(chans)]
            for r in m[part]:
                lines.append(f"| {r['key']} | {self.n(r['total'])} | " + " | ".join(share(r["cells"][c], r["total"]) for c in chans) + " |")
            return "\n".join(lines)

        k = self.channel_facts()
        f, drate_t, drate_r = k["f"], k["rate_T"], k["rate_R"]
        pooled = k["pooled"]
        tp_early, tp_late = k["tp_early"], k["tp_late"]
        return f"""### Channel mix

Share of rows by channel code: `R` retail, `B` broker, `C` correspondent, `T` third party, not specified. By origination year (vintage; every loan row of that vintage in the PD sample):

{table('by_vintage', 'vintage')}

By observation year:

{table('by_year', 'observation year')}

**Reading.** Part of the drift is a change in the reporting code and part is a change in the population.

- *Reporting code.* In the 2005-2007 vintages `T` holds {f(pooled(2005, 2007, 'T'))} of rows while `B` and `C` hold {f(pooled(2005, 2007, 'B'))} and {f(pooled(2005, 2007, 'C'))}; from the 2009 vintage `T` is {f(pooled(2009, 2016, 'T'))} and `B` and `C` hold {f(pooled(2009, 2016, 'B'))} and {f(pooled(2009, 2016, 'C'))}. The 2008 vintage has both. This pattern is consistent with the file starting to say whether a third-party loan came through a broker or a correspondent, not with a new kind of lender appearing; the data documentation should be checked to confirm it.
- *Population.* Taking `B`, `C` and `T` together as third party, they are {f(tp_early)} of rows in the 2005-2007 vintages and {f(tp_late)} in the 2009-2016 vintages, while retail is {f(pooled(2005, 2007, 'R'))} and {f(pooled(2009, 2016, 'R'))}. That is a real shift towards retail after the crisis.
- *Why one group.* `T` alone mixes channel and vintage era: it exists almost only in the 2005-2008 vintages. Within the 2005-2007 vintages, when `B` and `C` were hardly used and `T` stands for third party as a whole, `T` loans defaulted at {drate_t} of rows against {drate_r} for `R`, so the third-party signal is real: the same-vintage comparison removes the era. Before the collapse `T` was a small and shrinking share of rows out of time, which was the main reason the channel input drifted.
- *Decision.* `B`, `C` and `T` are collapsed into one `third party` group against retail (`R`); a missing channel stays missing. `channel` stays in the model.

"""

    def paired(self, sample: str) -> dict:
        return self.f["paired"][sample]

    def decision_text(self) -> str:
        """The champion decision, from the paired bootstrap of the Gini difference (XGBoost minus scorecard, same loans in every resample)."""
        def one(sample: str, label: str) -> str:
            q = self.paired(sample)
            return f"{label} {q['difference']:+.3f} (95% interval {q['ci'][0]:+.3f} to {q['ci'][1]:+.3f})"

        psi_s, psi_x = self.f["psi"]["scorecard"]["score_oot"], self.f["psi"]["xgb"]["score_oot"]
        a, b = self.paired("in_time"), self.paired("oot_all")
        both = a["ci"][0] > 0 and b["ci"][0] > 0
        ranks = "XGBoost ranks better" if both else "XGBoost's ranking advantage is not clear"
        facts = (f"{ranks}: the Gini difference, XGBoost minus scorecard, is {one('in_time', 'in time')} and {one('oot_all', 'out of time')}; "
                 f"without disaster defaults, out of time, {self.paired('oot_ex_disaster')['difference']:+.3f} "
                 f"({self.paired('oot_ex_disaster')['ci'][0]:+.3f} to {self.paired('oot_ex_disaster')['ci'][1]:+.3f}). "
                 f"The intervals come from {a['n_boot']:,} paired bootstrap resamples of loans: each resample scores both models on the same loans, with the same seed.")
        keep = (f" **The scorecard is kept as the champion** for interpretability, stability (score PSI, development against out of time: {psi_s:.3f} for the scorecard "
                f"against {psi_x:.3f} for XGBoost) and points that a reviewer can audit on paper. No gain threshold was declared in advance; the difference and its "
                f"interval are reported and the choice between ranking power and transparency is the reviewer's.")
        return facts + keep


def pmms_facts() -> tuple[str, str]:
    """(source of the PMMS rates, result of the comparison with FRED): the one place both the PD section and the ECL limitations read them from."""
    macro = json.loads((config.ROOT / "data" / "macro" / "macro_pull.json").read_text()) if (config.ROOT / "data" / "macro" / "macro_pull.json").exists() else {}  # noqa: E501
    fc = macro.get("fred_check")
    if not fc:
        fred_check = "Comparison with FRED: NOT RUN (`python ingest/fred.py --check-fred`)."
    else:
        parts = []
        for k, x in sorted(fc["series"].items()):
            if x["reachable"] and x.get("max_abs_difference") is not None:
                parts.append(f"{k} {x['max_abs_difference']:.4f} percentage points over {x['shared_dates']:,} shared dates")
            elif x["reachable"]:
                parts.append(f"{k} no shared dates")
            else:
                parts.append(f"{k} not compared (FRED did not answer)")
        fred_check = f"Comparison with FRED on {fc['date']}, maximum absolute difference: " + "; ".join(parts) + "."
    added = macro.get("added_series", {}).get("MORTGAGE30US") or {}
    src = f"{added.get('source', 'FRED')}, pulled on {added['pull_date']}" if added.get("pull_date") else added.get("source", "FRED")
    return src, fred_check


def readme_section() -> str:
    r = PD()
    p, f = r.p, r.f
    sc = f["scorecard"]
    fit = sc["fit"]
    rows = []
    for sp, label in (("dev_train", "development, training"), ("dev_holdout", "development, in-time holdout"), ("oot", "out of time")):
        rows.append(f"| {label} | {r.n(f'split.{sp}.rows')} | {r.n(f'split.{sp}.loans')} | {r.n(f'split.{sp}.defaults')} | {r.n(f'split.{sp}.disaster')} |")
    grades = f["calibration"]["scorecard"]
    dev, oot = grades["development"], grades["oot_all"]
    tot_dev = sum(t["rows"] for t in dev)
    scale_rows = []
    for j, b in enumerate(r.bounds()):
        g = j + 1
        scale_rows.append(f"| {g} | {b} | {100 * sc['grade_pd'][j]:.2f}% | {100 * dev[j]['rows'] / tot_dev:.1f}% | {oot[j]['rows']:,} | {oot[j]['defaults']:,} | "  # noqa: E501
                          f"{100 * oot[j]['observed']:.2f}% | {oot[j]['p_value']:.3g} |")
    coef = [f"| {v} | {fit['coef'][v]:+.3f} | {fit['se'][v]:.3f} | {fit['p'][v]:.2g} | {fit['vif'][v]:.2f} |" for v in fit["variables"]]
    metrics = []
    for mdl in ("scorecard", "xgb"):
        for smp in ("in_time", "oot_all", "oot_ex_disaster"):
            metrics.append(f"| {MODEL[mdl]} | {SAMPLE[smp]} | {r.auc(mdl, smp)} | {r.gini(mdl, smp)} | {r.m(mdl, smp)['ks']:.3f} |")
    dropped_text = r.dropped_text()
    dropped = "; ".join(f"`{d['variable']}` ({d['reason']})" for d in sc["dropped_in_selection"]) or "none"
    by = f["by_year"]["scorecard"]
    oot_years = [y for y in sorted(by) if int(y) >= 2014]
    over = sum(by[y]["pd_sum"] for y in oot_years) / sum(by[y]["rows"] for y in oot_years)
    obs = sum(by[y]["defaults"] for y in oot_years) / sum(by[y]["rows"] for y in oot_years)
    disc = {d["variable"]: d for d in f["discrete"]}
    cs, pdef, mf, n30 = (disc[k] for k in ("current_status", "previously_defaulted", "modified_flag", "n_30plus_12m"))

    def share(d, i):
        tot = sum(r.v(b["rows"]) for b in d["bins"])
        return f"{100 * r.v(d['bins'][i]['rows']) / tot:.2f}% of rows, {100 * r.v(d['bins'][i]['defaults']) / r.v(d['bins'][i]['rows']):.1f}% defaulted"

    spread = f["evidence_psi"]
    yrs = sorted(k for k in spread["orig_rate"] if k.startswith("oot"))
    rate_psi = f"{min(spread['orig_rate'][k] for k in yrs):.2f}-{max(spread['orig_rate'][k] for k in yrs):.2f}"
    sprd_psi = f"{min(spread['orig_spread'][k] for k in yrs):.2f}-{max(spread['orig_spread'][k] for k in yrs):.2f}"
    dm = {m["name"]: m for m in f["dti_missing"]}
    merged = "; ".join(f"`{m['variable']}` ({r.n(m['rows'])} rows, {r.n(m['defaults'])} defaults)" for m in f["merged_missing"]) or "none"
    src, fred_check = pmms_facts()
    return f"""## PD model (Phase 2)

A WoE logistic scorecard (champion) and a monotone XGBoost model (challenger) predict `default_12m` from December snapshots of `mart_pd_panel`. `make pd` rebuilds every number below.

### Split

| split | rows | loans | defaults | defaults with the disaster flag |
|---|---|---|---|---|
{chr(10).join(rows)}

- **Development:** observation dates {p['dev_first_obs'][:7]} to {p['dev_last_obs'][:7]}. {int(100 * p['holdout_share'])}% of development loans form an in-time holdout, chosen by `md5(loan_id || ':' || seed)`; all rows of a loan stay on one side.
- **Gap:** observation year 2013 is not used, so no development label window overlaps a test one ({p['min_gap_months']} months or more are required; a test fails otherwise).
- **Out of time:** observation dates {p['oot_first_obs'][:7]} to {p['oot_last_obs'][:7]}. Every out-of-time result is reported twice: all defaults, and without defaults whose episode carries the disaster flag.
- **Calibration target:** the long-run default rate, {100 * sc['target']:.3f}% (mean of the annual rates {p['dev_first_obs'][:4]}-{p['dev_last_obs'][:4]}; the pooled rate is {100 * sc['pooled_rate']:.3f}%). The out-of-time period is calmer, so over-prediction is expected and is not tuned away.

### Features

Candidates: {", ".join(f"`{c}`" for c in p['candidates'])}. Excluded: vintage, observation date or year, every macro column, every `*_ref_date` or source flag, anything derived from the label. House prices enter only through `updated_ltv`. `orig_rate` is replaced by the origination spread (see the decision log).

### Scorecard

Variables are binned on the development training set only (WoE = ln(share of non-defaults / share of defaults), so a positive WoE is safer), screened by IV (drop below {p['iv_drop_below']}) and correlation (|corr| above {p['corr_max']}: keep the higher IV), and fitted by logistic regression. A coefficient with the wrong sign removes the variable. Dropped in selection: {dropped}.

{dropped_text}

| variable | coefficient | standard error | p-value | VIF |
|---|---|---|---|---|
{chr(10).join(coef)}

The intercept is shifted so that the mean predicted PD, each observation year weighted equally, equals the long-run rate (shift {sc['shift']:+.4f} in logit). Points:

- Factor = PDO / ln(2), with PDO = {p['pdo']}
- Offset = {p['base_points']} - Factor x ln({p['base_odds']})
- Points per bin = -(beta x WoE + alpha / n) x Factor + Offset / n, with n = {sc['points_params']['n_vars']} variables and alpha the calibrated intercept

So {p['base_points']} points are odds of {p['base_odds']}:1 (good:bad) and every {p['pdo']} points double the odds. The points table (variable, bin, points) is in `reports/json/pd_points.json`.

![{PDJ('pd_points')['alt']}](reports/figures/pd_points.png)

### Rating scale

{p['grades']} grades are defined on a geometric PD grid from {100 * p['grade_pd_min']:.2f}% to {100 * p['grade_pd_max']:.0f}%; a grade with under {int(100 * p['min_grade_share'])}% of development rows merges into the neighbour with the closer PD ({len(sc['scale']['merges'])} merge here, so {len(sc['scale']['edges']) + 1} grades remain). The grade PD is the long-run PD of the grade. Binomial test: observed against grade PD, out of time (rows are not independent loans, so p-values are optimistic).

| grade | PD range | grade PD | development rows | out-of-time rows | out-of-time defaults | observed | binomial p |
|---|---|---|---|---|---|---|---|
{chr(10).join(scale_rows)}

![{PDJ('pd_calibration')['alt']}](reports/figures/pd_calibration.png)

### Results

AUC and Gini with 95% intervals from {p['bootstrap_resamples']:,} bootstrap resamples of loans.

| model | sample | AUC | Gini | KS |
|---|---|---|---|---|
{chr(10).join(metrics)}

Out of time the scorecard predicts {100 * over:.2f}% against {100 * obs:.2f}% observed. Score PSI, development against out of time: scorecard {f['psi']['scorecard']['score_oot']:.3f}, XGBoost {f['psi']['xgb']['score_oot']:.3f}.

![{PDJ('pd_roc')['alt']}](reports/figures/pd_roc.png)

![{PDJ('pd_shap')['alt']}](reports/figures/pd_shap.png)

![{PDJ('pd_psi')['alt']}](reports/figures/pd_psi.png)

**Champion or challenger?** {r.decision_text()}

### Decision log (Phase 2)

- **Binning rule.** A flat minimum of {int(100 * p['min_bin_share'])}% of rows per bin removed the delinquency signal: `current_status` 30 and 60 days late hold {share(cs, 1)} and {share(cs, 2)}; `previously_defaulted` {share(pdef, 1)}; `modified_flag` {share(mf, 1)}; and `n_30plus_12m` was forced into two bins. Continuous variables keep the {int(100 * p['min_bin_share'])}% rule; discrete behavioural variables ({", ".join(f"`{v}`" for v in p['discrete_behavioural'])}) use natural categories, merging adjacent ones only until each bin has {p['discrete_min_defaults']} defaults and {p['discrete_min_nondefaults']} non-defaults. For example `n_30plus_12m` with exactly one delinquency: {share(n30, 1)}.
- **HARP.** `harp_indicator` is not a model variable. Missing DTI gets two bins, "missing, HARP" ({r.n(dm['missing, HARP']['rows'])} rows, {r.n(dm['missing, HARP']['defaults'])} defaults) and "missing, other" ({r.n(dm['missing, other']['rows'])} rows, {r.n(dm['missing, other']['defaults'])} defaults).
- **Origination spread replaces `orig_rate`.** The rate level mostly dates the loan. Out-of-time PSI by observation year is {rate_psi} for `orig_rate` and {sprd_psi} for the spread. Spread = `orig_rate` minus the monthly mean of the Freddie Mac PMMS rate (MORTGAGE30US; MORTGAGE15US for terms of {p_macro()} months or less) in the origination month (first payment month minus {config.load_params('real')['orig_date_lag_months']}). A row whose origination month is not before the observation month gets no spread.
{r.channel_log()}
- **Small missing bins** (under {p['missing_min_defaults']} defaults) are merged into the bin with the nearest default rate: {merged}.
- **PMMS source.** {src}. Weekly rates, cached with their pull date in `data/macro/`. Citation: Freddie Mac, Primary Mortgage Market Survey (PMMS), 30-year and 15-year fixed-rate mortgage averages (https://www.freddiemac.com/pmms), also distributed by the Federal Reserve Bank of St. Louis (FRED) as MORTGAGE30US and MORTGAGE15US. {fred_check}

{r.channel_block()}### PD limitations

- **Out-of-time period is benign** (2014-2018), and {r.n('split.oot.disaster')} of {r.n('split.oot.defaults')} out-of-time defaults carry the disaster flag; both views are reported.
- **Repeated loans:** a loan appears once per year, so the binomial tests and Jeffreys intervals treat related rows as independent; the bootstrap intervals resample loans.
{r.extrapolation_text()}
- **No macro features:** the model cannot anticipate a downturn; Phase 4 adds a macro link.
- **Calibration to the long-run rate** includes the 2008-2010 crisis years; observed out-of-time rates are lower.
- **Synthetic checks only for code paths:** the fixture is too small for the 100-default rule, so binning rules are tested on generated data.
"""  # noqa: E501


def PDJ(name: str) -> dict:  # noqa: N802
    return json.loads((JSON / f"{name}.json").read_text())


def p_macro() -> int:
    return config.load_params("real")["macro"]["pmms_short_term_max_months"]
