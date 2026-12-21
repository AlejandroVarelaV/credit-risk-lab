"""reports/explained/phase2.html: one self-contained local page. Numbers are read from result files only (reports/json/pd_*.json and data/pd/)."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from crl import config
from crl.explain import e, font_face, grid, md, numbers
from crl.pd import binning
from crl.pd.extract import out_path
from crl.pd.report_text import MODEL, PD, PDJ, SAMPLE
from crl.viz import charts

OUT = config.ROOT / "reports" / "explained" / "phase2.html"
INVENTED = {"fico": 705, "ltv": 80, "cltv": 80, "dti": 36, "orig_spread": 0.1, "orig_term": 360, "purpose": "P", "occupancy": "P", "property_type": "SF",
            "channel": "R", "units": 1, "n_borrowers": 2, "state": "TX", "mi_pct": 0, "months_since_first_payment": 18, "current_status": 0,
            "worst_status_12m": 0, "n_30plus_12m": 0, "previously_defaulted": 0, "modified_flag": 0, "updated_ltv": 75, "current_balance": 190000}


def svg(name: str) -> str:
    text = (charts.FIGURES / f"{name}_light.svg").read_text()
    alt = PDJ(name)["alt"]
    return f'<figure role="img" aria-label="{e(alt)}">{text[text.index("<svg"):]}<figcaption>{e(alt)}</figcaption></figure>'


def worked_example(sc: dict, specs: dict, p: dict) -> tuple[list[list], dict]:
    """Points of one invented loan, added up; the same score is recomputed from the coefficients as a cross-check."""
    fit, table = sc["fit"], sc["points"]
    rows, total, z = [], 0.0, fit["coef"]["const"] + sc["shift"]
    for v in fit["variables"]:
        spec = specs[v]
        x = pd.Series([INVENTED[v]]) if spec["kind"] == "numeric" else pd.Series([INVENTED[v]], dtype="category")
        aux = pd.Series(["N"]) if len(spec["missing"]) > 1 else None
        idx = int(binning.assign(spec, x, aux)[0])
        row = next(r for r in table if r["variable"] == v and r["index"] == idx)
        z += fit["coef"][v] * row["woe"]
        total += row["points"]
        rows.append([v, INVENTED[v], row["bin"], f"{row['woe']:+.3f}", f"{row['points']:.1f}"])
    pp = sc["points_params"]
    pd_ = 1 / (1 + np.exp((total - pp["offset"]) / pp["factor"]))
    grade = int(np.searchsorted(sc["scale"]["edges"], pd_)) + 1
    return rows, {"score": total, "pd": pd_, "grade": grade, "check": 1 / (1 + np.exp(-z)), "odds": (1 - pd_) / pd_}


def build() -> str:
    r = PD()
    p, f = r.p, r.f
    base = out_path("real").parent
    specs = json.loads((base / "bins.json").read_text())
    sc = json.loads((base / "scorecard.json").read_text())
    fit = sc["fit"]
    c = charts.TOKENS["themes"]["light"]
    css = (font_face("Inter Tight", "InterTight.ttf") + font_face("Source Sans 3", "SourceSans3.ttf") +
           f"body{{background:{c['background']};color:{c['text']};font:16px/1.55 'Source Sans 3',sans-serif;max-width:980px;margin:0 auto;padding:24px}}"
           f"h1,h2,h3{{font-family:'Inter Tight',sans-serif;line-height:1.2}}h2{{margin-top:2.4em;border-top:2px solid {c['grid']};padding-top:.8em}}"
           f"table{{border-collapse:collapse;background:{c['panel']};font-size:14.5px}}th,td{{border:1px solid {c['grid']};padding:5px 9px;text-align:left;vertical-align:top}}"  # noqa: E501
           f".scroll{{overflow-x:auto;margin:1em 0}}figure{{margin:1em 0}}figure svg{{width:100%;height:auto}}figcaption,.note{{color:{c['muted']};font-size:14px}}")  # noqa: E501
    sp = {k: {"rows": r.n(f"split.{k}.rows"), "loans": r.n(f"split.{k}.loans"), "defaults": r.n(f"split.{k}.defaults"), "dis": r.n(f"split.{k}.disaster")}
          for k in ("dev_train", "dev_holdout", "oot")}
    ws = specs["worst_status_12m"]
    ws_rows = [[binning.label(ws, i), f"{b['n']:,}", f"{b['bad']:,}", f"{100 * b['bad'] / b['n']:.2f}%", f"{b['woe']:+.3f}"] for i, b in enumerate(ws["bins"])]
    iv_rows = [[v, f"{specs[v]['iv']:.3f}", len(specs[v]["bins"]), "kept" if v in sc["kept_after_corr"] else ("dropped by correlation" if v in sc["survivors"] else "IV below 0.02")]  # noqa: E501
               for v in sorted(specs, key=lambda v: -specs[v]["iv"])]
    pair_rows = [[x["a"], x["b"], f"{x['corr']:.3f}", x["a"] if x["iv_a"] >= x["iv_b"] else x["b"]] for x in sc["corr_pairs"]]
    coef_rows = [[v, f"{fit['coef'][v]:+.3f}", f"{fit['se'][v]:.3f}", f"{fit['p'][v]:.2g}", f"{fit['vif'][v]:.2f}"] for v in fit["variables"]]
    ex_rows, ex = worked_example(sc, specs, p)
    grades = f["calibration"]["scorecard"]
    oot = grades["oot_all"]
    gr_rows = [[j + 1, b, f"{100 * sc['grade_pd'][j]:.2f}%", f"{oot[j]['rows']:,}", f"{oot[j]['defaults']:,}", f"{100 * oot[j]['observed']:.2f}%",
                f"{100 * oot[j]['jeffreys'][0]:.2f}%-{100 * oot[j]['jeffreys'][1]:.2f}%", f"{oot[j]['p_value']:.3g}"] for j, b in enumerate(r.bounds())]
    met_rows = [[MODEL[m], SAMPLE[s], r.auc(m, s), r.gini(m, s), r.ks(m, s)] for m in ("scorecard", "xgb") for s in ("in_time", "oot_all", "oot_ex_disaster")]
    by = f["by_year"]["scorecard"]
    yr_rows = [[y, f"{by[y]['rows']:,}", f"{100 * by[y]['observed']:.2f}%", f"{100 * by[y]['predicted']:.2f}%"] for y in sorted(by)]
    fp = f["psi"]
    oot_years = [y for y in by if int(y) >= 2014]
    over = sum(by[y]["pd_sum"] for y in oot_years) / sum(by[y]["rows"] for y in oot_years)
    obs = sum(by[y]["defaults"] for y in oot_years) / sum(by[y]["rows"] for y in oot_years)
    shap = sorted(f["xgb"]["shap_mean_abs"].items(), key=lambda kv: -kv[1])[:6]
    shap_rows = [[k, f"{v:.3f}"] for k, v in shap]
    big = PDJ("pd_psi")["title"]
    a_oot, a_in = r.m("scorecard", "oot_all"), r.m("scorecard", "in_time")
    body = f"""<h1>Credit Risk Lab: Phase 2 explained</h1>
<p>This page explains every number produced in Phase 2, the probability-of-default (PD) model. It is built from result files by <code>make explain-pd</code>
and stays on this machine. The PD of a loan is the chance that it starts a default within the next 12 months, given what is known on a December
observation date. Two models are built and compared: a scorecard (simple, auditable) and a gradient-boosted tree model with monotone constraints (more flexible).</p>

<h2>1. The data and the three samples</h2>
<p>Each loan appears once per December, so one loan can contribute several rows. Development rows are split by loan: a fifth of the loans are held back,
all their rows together, so the holdout never shares a loan with the training set. Out-of-time rows come from later years, after a gap of a full year so no label window overlaps.</p>
{numbers([
    [sp['dev_train']['rows'], "development training rows", "December snapshots 2005-2012, 80% of loans", "everything is learned here: bins, coefficients, trees"],
    [sp['dev_holdout']['rows'], "in-time holdout rows", "the other 20% of development loans", "tests the model on unseen loans from the same years"],
    [sp['oot']['rows'], "out-of-time rows", "December snapshots 2014-2018", "tests the model on a later, calmer period"],
    [sp['oot']['defaults'], "out-of-time defaults", "rows with default_12m = 1", f"{sp['oot']['dis']} of them carry the disaster flag, so every out-of-time result is shown with and without them"],
    [f"{100 * sc['target']:.3f}%", "long-run default rate", "mean of the annual default rates 2005-2012", f"the pooled rate is {100 * sc['pooled_rate']:.3f}%; PDs are calibrated to the long-run rate, not the pooled one"],
])}
<p>After these numbers: the long-run rate is lower than the pooled rate because the crisis years carry more rows, and an equal-weight mean of the years does not let a large year dominate.</p>

<h2>2. Weight of evidence, on one real variable</h2>
<p>Each variable is cut into bins. For a bin, weight of evidence (WoE) is ln(share of non-defaults / share of defaults): positive means safer than average, negative riskier.
Here is the worst delinquency in the last 12 months, in the bins the rule produced (natural categories, merged only until each bin has {p['discrete_min_defaults']} defaults and {p['discrete_min_nondefaults']} non-defaults):</p>
{grid(["worst status in 12 months", "rows", "defaults", "default rate", "WoE"], ws_rows)}
<p>Read it as: the more a loan has been late, the higher its default rate and the more negative its WoE. Missing values get their own bin, and a missing bin with
too few defaults is merged into the bin with the closest default rate.</p>

<h2>3. Which variables matter: information value and correlation</h2>
<p>Information value (IV) sums, over bins, the gap between the shares of non-defaults and defaults times the WoE. Below 0.02 is useless; above 0.5 is suspiciously strong and has to be explained.</p>
{grid(["variable", "IV", "bins", "outcome"], iv_rows)}
<p>The delinquency variables and the FICO score are strong, as expected: they are known on the observation date and describe the past, not the label window.
Pairs of variables that carry the same information (|correlation| above {p['corr_max']}) keep only the one with the higher IV:</p>
{grid(["variable", "variable", "|correlation|", "kept"], pair_rows)}

<h2>4. The scorecard</h2>
<p>A logistic regression on the WoE columns. Because WoE is positive for safe bins, every coefficient must be negative; a variable with a positive coefficient is dropped, not forced.</p>
{grid(["variable", "coefficient", "standard error", "p-value", "VIF"], coef_rows)}
<p>The VIF measures how much a variable is explained by the others; values near 1 mean little overlap. The intercept is shifted ({sc['shift']:+.4f} in logit) so that the average predicted PD equals the long-run rate.</p>

<h2>5. A worked example: one invented loan</h2>
<p>This loan does not exist. Each of its attributes falls in one bin, and each bin carries points ({p['base_points']} points = odds {p['base_odds']}:1, every {p['pdo']} points double the odds).</p>
{grid(["variable", "value", "bin", "WoE", "points"], ex_rows)}
<p>Total: <b>{ex['score']:.1f} points</b>, which means odds of {ex['odds']:.1f}:1 good to bad, a PD of <b>{100 * ex['pd']:.2f}%</b> and <b>grade {ex['grade']}</b>
(recomputed from the coefficients as a check: PD {100 * ex['check']:.2f}%).</p>

<h2>6. The rating scale</h2>
<p>{p['grades']} grades are defined in advance on a geometric PD grid; a grade with under {int(100 * p['min_grade_share'])}% of development rows is merged into its neighbour. The table is out of time:</p>
{grid(["grade", "PD range", "grade PD", "rows", "defaults", "observed", "95% Jeffreys interval", "binomial p-value"], gr_rows)}
<p>Observed rates below the grade PD are expected: the out-of-time years are calmer than the long-run average. The p-values treat rows as independent, which they are not
(the same loan returns each year), so they overstate the evidence; the table reports them as asked and the interval shows the size of the gap.</p>

<h2>7. How well does it rank?</h2>
<p>AUC is the chance that a random defaulter gets a worse score than a random non-defaulter (0.5 is chance, 1 is perfect); Gini = 2 x AUC - 1; KS is the largest gap between the two score distributions.
Brackets are 95% bootstrap intervals from resampling loans {r.pub['figure']['metrics']['scorecard']['in_time']['n_boot']:,} times.</p>
{grid(["model", "sample", "AUC", "Gini", "KS"], met_rows)}
<p>So the scorecard keeps {a_oot['gini']:.3f} Gini out of time against {a_in['gini']:.3f} in time. Removing disaster defaults changes it to {r.m('scorecard', 'oot_ex_disaster')['gini']:.3f}.</p>

<h2>8. Are the PDs right?</h2>
<p>Predicted against observed default rate by observation year (all rows of the year; development years are in-sample for the scorecard):</p>
{grid(["year", "rows", "observed", "predicted"], yr_rows)}
<p>Out of time the scorecard predicts {100 * over:.2f}% and {100 * obs:.2f}% was observed. That over-prediction is a property of calibrating to a long-run rate that includes the crisis; it is reported, not tuned away.</p>

<h2>9. Is it stable?</h2>
<p>The population stability index (PSI) compares a distribution with a reference: below 0.1 stable, 0.1-0.25 moderate, above 0.25 large.</p>
{numbers([
    [f"{fp['scorecard']['score_oot']:.3f}", "scorecard score PSI, development vs out of time", "20 score bins from the development training set", "how much the mix of risk has shifted"],
    [f"{fp['xgb']['score_oot']:.3f}", "XGBoost score PSI, same bins", "same computation on the challenger's PD", "compared with the scorecard's, a stability check for the challenger"],
])}
<p>{e(big)}. The heat map in section 11 shows which inputs moved and when.</p>

<h2>10. The challenger</h2>
<p>XGBoost with monotone constraints in the same directions as the scorecard, tuned with year folds inside development (never on out-of-time data), calibrated with isotonic regression on out-of-fold predictions and shifted to the same long-run rate.
Its largest average SHAP effects (log-odds):</p>
{grid(["feature", "mean |SHAP|"], shap_rows)}
<p>{md(r.decision_text().replace('**', ''))}</p>

<h2>11. The figures</h2>
{svg('pd_roc')}{svg('pd_points')}{svg('pd_calibration')}{svg('pd_shap')}{svg('pd_psi')}

<h2>12. Five questions a model reviewer would ask</h2>
<h3>Is any input leaking the future?</h3>
<p>No input uses a date after the observation date: delinquency counts look back 12 months, house prices and unemployment are lagged by their publication delay, and the origination spread uses the origination month only (a row whose origination month is not before the observation month gets none).
The truncation tests rebuild every feature on data cut at a date and require identical values. IV above 0.5 (delinquency, FICO, updated LTV) is expected and not leakage, because these describe the past.</p>
<h3>Does it hold out of time?</h3>
<p>Scorecard Gini {a_oot['gini']:.3f} ({a_oot['gini_ci'][0]:.3f}-{a_oot['gini_ci'][1]:.3f}) out of time against {a_in['gini']:.3f} in time, after a gap of a full year.</p>
<h3>Are the probabilities right?</h3>
<p>On average they are too high out of time ({100 * over:.2f}% against {100 * obs:.2f}%), as expected for a long-run calibration applied to a calm period; ranking is unaffected.</p>
<h3>What do the disaster defaults do?</h3>
<p>{sp['oot']['dis']} of {sp['oot']['defaults']} out-of-time defaults carry the disaster flag. Without them the scorecard's out-of-time Gini is {r.m('scorecard', 'oot_ex_disaster')['gini']:.3f} against {a_oot['gini']:.3f} with them.</p>
<h3>Why not simply use the more flexible model?</h3>
<p>{md(r.decision_text().replace('**', ''))}</p>
"""  # noqa: E501
    return f"<!doctype html><html lang=en><head><meta charset=utf-8><title>Phase 2 explained</title><style>{css}</style></head><body>{body}</body></html>\n"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(config.ROOT)} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
