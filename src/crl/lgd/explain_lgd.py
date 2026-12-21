"""reports/explained/phase3.html: one self-contained local page. Numbers come from reports/json/lgd_*.json and why.json; the worked example is an
invented default run through the same cash flow code as the data.

  python -m crl.lgd.explain_lgd
"""
# ruff: noqa: E501
from __future__ import annotations

import json

from crl import config
from crl.explain import e, font_face, grid, numbers
from crl.lgd import cashflow
from crl.lgd.report_text import (
    DOWNTURN_COLUMNS,
    LGD,
    METRIC_COLUMNS,
    MI_COLUMNS,
    MI_INTRO,
    bias_rows,
    bucket_names,
    downturn_rows,
    fall_sentence,
    metric_rows,
    mi_reading,
    mi_rows,
    num,
    pct,
    year_rows,
)
from crl.viz import charts

OUT = config.ROOT / "reports" / "explained" / "phase3.html"
INVENTED = {"ead": 200000.0, "removal_upb": 198500.0, "net_sales_proceeds": -128000.0, "mi_recoveries": -24000.0, "non_mi_recoveries": -1000.0,
            "total_expenses": 17000.0, "rate_pct": 6.0, "months": 20}


def svg(r: LGD, name: str) -> str:
    text = (charts.FIGURES / f"{name}_light.svg").read_text()
    alt = r.titles[name]["alt"]
    return f'<figure role="img" aria-label="{e(alt)}">{text[text.index("<svg"):]}<figcaption>{e(alt)}</figcaption></figure>'


def worked_example(addon: float) -> tuple[list[list], dict]:
    x = INVENTED
    paid = float(cashflow.paid_down(x["ead"], x["removal_upb"]))
    df = float(cashflow.discount_factor(x["rate_pct"], x["months"]))
    received = -(x["net_sales_proceeds"] + x["mi_recoveries"] + x["non_mi_recoveries"]) + paid
    lgd = float(cashflow.raw_lgd(**x))
    stressed = float(cashflow.raw_lgd(**x, addon_pp=addon))
    rows = [
        ["1", "balance at default (EAD)", f"${x['ead']:,.0f}", "what is at risk"],
        ["2", "balance left when the loan leaves the books", f"${x['removal_upb']:,.0f}", "the difference was paid down after default"],
        ["3", "paid down after default", f"${paid:,.0f}", "max(EAD - removal balance, 0): money already back"],
        ["4", "net sale proceeds (filed as a negative number)", f"${-x['net_sales_proceeds']:,.0f}", "the sale of the home after selling costs"],
        ["5", "mortgage insurance and other recoveries", f"${-(x['mi_recoveries'] + x['non_mi_recoveries']):,.0f}", "paid by the insurer and others"],
        ["6", "all recoveries", f"${received:,.0f}", "rows 3 + 4 + 5"],
        ["7", "expenses", f"${x['total_expenses']:,.0f}", "legal, upkeep, taxes"],
        ["8", "discount factor", f"{df:.4f}", f"(1 + {x['rate_pct']}% / 12) to the power of -{x['months']}: a dollar received {x['months']} months later is worth this today"],
        ["9", "present value of recoveries", f"${received * df:,.0f}", "row 6 x row 8"],
        ["10", "present value of expenses", f"${x['total_expenses'] * df:,.0f}", "row 7 x row 8"],
        ["11", "loss", f"${x['ead'] - received * df + x['total_expenses'] * df:,.0f}", "row 1 - row 9 + row 10"],
        ["12", "LGD", pct(lgd), "row 11 / row 1"],
    ]
    return rows, {"lgd": lgd, "stressed": stressed, "addon": addon}


def build() -> str:
    r = LGD()
    p, st, m = r.p, r.stats, r.model
    why = json.loads((config.ROOT / "reports" / "json" / "why.json").read_text())["figure"]
    c = charts.TOKENS["themes"]["light"]
    css = (font_face("Inter Tight", "InterTight.ttf") + font_face("Source Sans 3", "SourceSans3.ttf") +
           f"body{{background:{c['background']};color:{c['text']};font:16px/1.55 'Source Sans 3',sans-serif;max-width:980px;margin:0 auto;padding:24px}}"
           f"h1,h2,h3{{font-family:'Inter Tight',sans-serif;line-height:1.2}}h2{{margin-top:2.4em;border-top:2px solid {c['grid']};padding-top:.8em}}"
           f"table{{border-collapse:collapse;background:{c['panel']};font-size:14.5px}}th,td{{border:1px solid {c['grid']};padding:5px 9px;text-align:left;vertical-align:top}}"
           f".scroll{{overflow-x:auto;margin:1em 0}}figure{{margin:1em 0}}figure svg{{width:100%;height:auto}}figcaption,.note{{color:{c['muted']};font-size:14px}}")
    ex_rows, ex = worked_example(p["discount_addon_pp"])
    stages = m["stages"]
    coef = {s: [["intercept", f"{stages[s]['const']['coef']:+.3f}", f"{stages[s]['const']['se']:.3f}", f"{stages[s]['const']['p']:.2g}", "", "", ""]]
               + [[v["variable"], f"{v['coef']:+.3f}", f"{v['se']:.3f}", f"{v['p']:.2g}", f"{v['vif']:.2f}", f"{v['strength']:.3f}", v["bins"]] for v in stages[s]["variables"]]
            for s in stages}
    dropped = {s: [[d["variable"], d["reason"]] for d in stages[s]["dropped"]] or [["none", ""]] for s in stages}
    unseen = sorted({f"{v}: {', '.join(x)}" for s in stages for v, x in stages[s]["unseen_levels"].items()})
    cols = ["variable", "coefficient", "standard error", "p-value", "VIF"]
    dec_rows = [[i + 1, num(x["predicted"]), num(x["realised"])] for i, x in enumerate(m["deciles"]["oot"]["two_stage"])]
    dec_hold = m["deciles"]["dev_holdout"]["two_stage"]
    for row, x in zip(dec_rows, dec_hold, strict=False):
        row[1:1] = [num(x["predicted"]), num(x["realised"])]
    psi_rows = [[k, f"{v:.3f}", "stable" if v < 0.1 else ("moderate" if v < 0.25 else "large")] for k, v in sorted(m["psi"].items(), key=lambda kv: -kv[1])]
    d = m["downturn"]["decomposition"]["dw"]
    arithmetic = ("The default-weighted split is not shown, because one of its counts is suppressed." if d is None else
                  f"Written out: (share with a loss {pct(d['q_down'])} - {pct(d['q_other'])}) x {pct(d['s_other'])} = {100 * d['from_cure']:+.2f} points; "
                  f"{pct(d['q_down'])} x (loss when there is one {pct(d['s_down'])} - {pct(d['s_other'])}) = {100 * d['from_severity']:+.2f} points; "
                  f"together {100 * d['difference']:+.2f} points, which is {pct(d['lgd_down'])} - {pct(d['lgd_other'])}.")
    oot = m["metrics"]["oot"]
    a, b = oot["two_stage"]["combined"], oot["benchmark"]["combined"]
    questions = [
        ("Why two stages instead of one regression on LGD?",
         f"Because the middle of the distribution is nearly empty of meaning: about {pct(st['overall']['share_zero'], 0)} of defaults lose nothing and the rest have a spread-out loss. One curve through both would fit neither. The price is that two models must each be explained and monitored."),
        ("Why is the model not recalibrated to the recent years, if it over- or under-predicts there?",
         f"Recalibrating to the out-of-time period would use the test data to set the model, and the reported bias would then say nothing. The bias is reported instead: {100 * a['dw']['bias']['v']:+.1f} points out of time."),
        ("Does the model beat a table of mean LGD by loan-to-value?",
         f"Out of time, combined MAE is {num(a['mae']['v'])} for the two-stage model and {num(b['mae']['v'])} for the benchmark; mean predicted LGD is {pct(a['dw']['predicted']['v'])} and {pct(b['dw']['predicted']['v'])} against {pct(a['dw']['realised']['v'])} realised. Read the intervals in section 4 before calling one better."),
        ("Is leaving out unfinished workouts harmless?",
         f"No. {r.n('unfinished.all')} episodes are unfinished, and long workouts tend to lose more, so the measured LGD is probably too low, most for the latest default years. Nothing here corrects for it."),
        ("Is the downturn LGD here usable as a regulatory downturn LGD?",
         "No. It compares three default years with the other years of one US sample, with no dated cash flows, no add-on for unfinished workouts and no margin of conservatism. It shows the size of the effect."),
    ]
    body = f"""<h1>Credit Risk Lab: Phase 3 explained</h1>
<p>This page explains every number of Phase 3, the loss-given-default (LGD) model. It is built from result files by <code>make explain-lgd</code> and stays on this
machine. LGD is the share of the balance at default that is never recovered, after discounting. It can be computed only after the default has ended.</p>

<h2>1. One invented default, from balance to LGD</h2>
<p>None of these figures belongs to a real loan. They are chosen to be round, and they go through the same code as the data.</p>
{grid(["step", "what", "amount", "note"], ex_rows)}
<p>So this invented loan loses {pct(ex['lgd'])} of what was owed. With the discount rate raised by {ex['addon']:.0f} points it loses {pct(ex['stressed'])}: the later the money arrives, the more the rate matters.</p>

<h2>2. The real sample</h2>
<p>Only finished, computable episodes are used. The counts say what was kept.</p>
{numbers([
    [r.n('sample.all'), "episodes in the estimation sample", "cured + prepaid + liquidated with a computed loss", "everything below is measured on these"],
    [r.n('sample.split.dev'), "development episodes", f"defaults starting {p['dev_first_default'][:4]}-{p['dev_last_default'][:4]}", "the model learns from a part of these"],
    [r.n('sample.split.oot'), "out-of-time episodes", f"defaults starting {p['oot_first_default'][:4]}-{p['oot_last_default'][:4]}", "the honest test"],
    [r.n('unfinished.all'), "unfinished episodes", "liquidated too recently, censored or unresolved", "left out; this biases LGD downwards"],
    [r.n('cat.excl_defect'), "defect episodes", "loss fields marked as defective", "left out"],
    [r.n('liq.below0'), "liquidations with a gain", "LGD below 0, set to 0", "a gain to the lender is not a negative risk"],
    [r.n('liq.above1'), "losses above the balance", "LGD above 100%, capped for the model", f"the excess averages {pct(st.get('mean_excess_above_100'))} of EAD"],
    [pct(st['overall']['mean']), "mean LGD", "every episode counts once", f"EAD-weighted it is {pct(st['overall']['mean_ead'])}: large balances lose a different share"],
])}
<p>After these numbers: the typical (median) default loses {pct(st['overall']['median'])}, while one in ten loses more than {pct(st['overall']['p90'])}.</p>
{svg(r, 'lgd_distribution')}
<h3>Liquidated severity, loan-to-value and mortgage insurance</h3>
<p>{e(MI_INTRO)} Mortgage insurance pays the lender part of a loss, so it is one candidate for why loss among liquidations changes so little with LTV.</p>
{grid(MI_COLUMNS, mi_rows(r))}
<p>{e(mi_reading(st['mi_severity'], bucket_names(p['ltv_bucket_edges'])))}</p>

<h2>3. The two stages and their coefficients</h2>
<p>Stage 1 gives the chance that a default loses money at all. Its bins are coded so that safer is higher, so every coefficient should be negative. Stage 2 gives the loss
when there is one; its bins are coded so that a bigger loss is higher, so every coefficient should be positive. VIF measures overlap between variables (1 is none).
"Strength" is the information value in stage 1 and the share of variance between bins in stage 2.</p>
<h3>Stage 1: P(loss)</h3>
{grid([*cols, "strength", "bins"], coef['loss'])}
{grid(["dropped variable", "reason"], dropped['loss'])}
<h3>Stage 2: severity</h3>
{grid([*cols, "strength", "bins"], coef['severity'])}
{grid(["dropped variable", "reason"], dropped['severity'])}
<p>Expected LGD of a loan is stage 1 times stage 2. {('Categories absent from training were placed in the most average bin: ' + e('; '.join(unseen)) + '.') if unseen else 'Every declared category appeared in training.'}</p>

<h2>4. How good is it</h2>
<p>AUC: how well stage 1 orders loss against no loss (0.5 is a coin). Spearman: how well stage 2 orders the size of losses. MAE and RMSE: the size of the error in LGD units (0.10 is ten points).
The benchmark is simply the development mean of the loan-to-value bucket. Brackets are 95% intervals from {m['n_boot']:,} resamples of loans.</p>
{grid(METRIC_COLUMNS, metric_rows(r))}
<p>{e(fall_sentence(r).replace('**', ''))}</p>
{grid(["updated LTV, out of time", "predicted", "realised", "bias, points", "bias, EAD-weighted"], bias_rows(r))}
{svg(r, 'lgd_ltv')}
<p>Calibration by tenth of predicted LGD: in a good model realised follows predicted down the table.</p>
{grid(["tenth", "holdout predicted", "holdout realised", "out-of-time predicted", "out-of-time realised"], dec_rows)}
<p>Population stability: how far each feature moved between development and out of time (under 0.1 stable, over 0.25 a large shift).</p>
{grid(["feature", "PSI", "reading"], psi_rows)}

<h2>5. Downturn</h2>
<p>Do defaults that start in {p['downturn_years'][0]}-{p['downturn_years'][-1]} lose more, and why: fewer endings without loss, or deeper losses?</p>
{grid(DOWNTURN_COLUMNS, downturn_rows(r))}
<p>{e(arithmetic)} The order matters: the first term is priced at the other years' severity and the second at the downturn share, so the two add up exactly.</p>
{grid(["default year", "realised", "predicted", "bias, points", "realised, EAD-weighted", "predicted, EAD-weighted"], year_rows(r))}
{svg(r, 'lgd_by_year')}

<h2>6. Time to resolve</h2>
<p>A longer workout means more expenses and more discounting. Judicial states require a court for foreclosure.</p>
{svg(r, 'lgd_resolution')}

<h2>7. The "why" lines on the dashboard</h2>
<p>Each is an explanation consistent with the numbers, not a proof of cause.</p>
{grid(["chart", "line"], [[k, v["text"]] for k, v in why["lines"].items()])}
<p>{'Lines left out: ' + e('; '.join(f"{x['chart']} ({x['reason']})" for x in why['dropped'])) + '.' if why['dropped'] else 'No line was left out.'}</p>

<h2>8. Five questions a reviewer would ask</h2>
{''.join(f'<h3>{e(q)}</h3><p>{e(ans)}</p>' for q, ans in questions)}
"""
    return f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Phase 3 explained</title><style>{css}</style></head><body>{body}</body></html>\n"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
