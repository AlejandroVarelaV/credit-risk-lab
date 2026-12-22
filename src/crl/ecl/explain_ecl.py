"""reports/explained/phase4.html: one self-contained local page that puts words before and after every number of Phase 4 (the IFRS 9 ECL).

Numbers come from reports/json/ecl_*.json; the worked example is an invented loan sent through the same engine functions as the data.

  python -m crl.ecl.explain_ecl
"""
# ruff: noqa: E501
from __future__ import annotations

import math

import numpy as np
from scipy.special import logit

from crl import config
from crl.ecl import engine
from crl.ecl.report import E, figure, inline, j, m, pc
from crl.explain import font_face, grid, numbers
from crl.viz import charts

OUT = config.ROOT / "reports" / "explained" / "phase4.html"
INVENTED = {"balance": 200000.0, "rate": 0.06, "months": 300, "age_band": 3, "pd_scorecard": 0.008, "lgd": 0.12}


def worked_example(e: E) -> tuple[list[list], dict]:
    x, cv = INVENTED, e.r["curves"]
    gamma, prepay = np.array(cv["log_odds"]), np.array(cv["prepay"])
    published = e.r["scenarios"]["baseline"]["macro_term"]
    macro = np.array(published + [e.r["term_structure"]["m_lr"]] * (engine.YEARS - len(published)))  # later years use the long-run term
    z = np.array([logit(x["pd_scorecard"])])
    b0, rm, n = np.array([x["balance"]]), np.array([x["rate"] / 12]), np.array([x["months"]])
    W, A, H = engine.masses(z, b0, rm, n, np.array([x["age_band"]]), macro, gamma, prepay, years=30)
    first_year_mass, lifetime_mass = float(W[0, 0]), float(W[0].sum())
    bal12 = float(engine.balance_before(b0, rm, n, np.array([12]))[0])
    ecl12, ecl_life = float(A[0, 0] * x["lgd"]), float(A[0].sum() * x["lgd"])
    rows = [
        ["1", "balance today", f"${x['balance']:,.0f}", "what is at risk now"],
        ["2", "rate and remaining term", f"{100 * x['rate']:.1f}% for {x['months']} months", "the current note rate and the Remaining Months to Legal Maturity of the file"],
        ["3", "balance after 12 payments", f"${bal12:,.0f}", "the contractual annuity schedule; exposure at default in month t is the balance at the end of month t-1"],
        ["4", "PD of the scorecard (12 months, long run)", pc(x["pd_scorecard"]), f"the calibrated scorecard; as log-odds {logit(x['pd_scorecard']):+.3f}"],
        ["5", "macro term, baseline, year 1", f"{macro[0]:+.3f}", "the satellite model on the baseline path (log-odds added to the scorecard)"],
        ["6", "age effect", f"{gamma[min(x['age_band'] + 0, 7)] - gamma[x['age_band']]:+.3f} now, {gamma[min(x['age_band'] + 1, 7)] - gamma[x['age_band']]:+.3f} a year later", "the year-adjusted age curve, relative to the loan's current age band"],
        ["7", "annual PD in year 1", pc(float(H[0, 0]), 3), "expit(row 4 log-odds + row 5 + age effect)"],
        ["8", "chance of defaulting in the first 12 months, with prepayment", pc(first_year_mass, 3), "monthly hazards with survival: a loan that prepays cannot default"],
        ["9", "12-month ECL (stage 1)", f"${ecl12:,.2f}", f"discounted default mass x balance x LGD {pc(x['lgd'], 0)} (an invented LGD)"],
        ["10", "lifetime default chance", pc(lifetime_mass, 2), "the same calculation over all 300 months, the macro term reverting to its long-run level after year 3"],
        ["11", "lifetime ECL (stage 2)", f"${ecl_life:,.2f}", "the same loan if it moved to stage 2"],
    ]
    return rows, {"ecl12": ecl12, "life": ecl_life, "ratio": ecl_life / ecl12}


def questions(e: E) -> list[tuple[str, str]]:
    r, w, k, pp = e.r, e.r["weighted"], e.r["severe_scale"], e.r["prepayment"]
    return [
        ("Why does the backtest not simply re-calibrate the PD to 2019?",
         f"Because that would use the answer to set the model. The baseline PDs sum to {e.predicted:,.0f} defaults against {e.realised:,} realised ({e.ratio:.2f} times); the PDs are calibrated to a long run that includes the crisis on purpose, as an IFRS 9 PD should look through a calm year only with evidence. The gap is reported, not removed; refitting the intercept on 2014 to 2017 is shown as a sensitivity: weighted ECL {m(r['sensitivity']['weighted']['total'])}, {e.bt['predicted_sensitivity']:,.0f} predicted defaults."),
        ("Why is the weighted ECL not the ECL of the weighted-average scenario?",
         f"ECL is convex in the shock: the severely adverse scenario costs far more than a tenth of the way from the baseline. The weighted ECL is {m(w['total'])}; the figure from the averaged path would be {m(w['total'] - w['non_linearity_gap'])}. The {m(w['non_linearity_gap'])} between them is the non-linearity."),
        ("What does the severe LGD scale of {k:.2f} mean?".format(k=k["k"]),
         f"The Phase 3 model under-predicts the downturn. For the severely adverse scenario the model LGDs are multiplied by {k['k']:.2f} so that the default-weighted mean LGD reaches the observed downturn LGD ({pc(r['target_downturn_lgd'])}); it was {pc(k['mean_before'])} before. It is one number for every loan."),
        ("How much does the answer depend on prepayment?",
         f"Halving the prepayment curve gives a weighted ECL of {m(pp['0.5']['total'])}, the curve as estimated {m(pp['1.0']['total'])}, a curve 50% faster {m(pp['1.5']['total'])}. Prepayment depends on age only, not on the rate incentive, so a move in rates is not reflected."),
        ("Why does the adverse path have lower PDs than the baseline in years 2 and 3?",
         f"Because the link uses changes in unemployment and house prices, not levels. In year 3 the adverse macro term is {r['scenarios']['adverse']['macro_term'][2]:+.3f} against {r['scenarios']['baseline']['macro_term'][2]:+.3f} for the baseline: the recovery after the shock is a fall in the 12-month change. It is listed among the model risk findings."),
    ]


def build() -> str:
    e = E()
    r, sat, cv = e.r, e.sat, e.r["curves"]
    c = charts.TOKENS["themes"]["light"]
    css = (font_face("Inter Tight", "InterTight.ttf") + font_face("Source Sans 3", "SourceSans3.ttf") +
           f"body{{background:{c['background']};color:{c['text']};font:16px/1.55 'Source Sans 3',sans-serif;max-width:980px;margin:0 auto;padding:24px}}"
           f"h1,h2,h3{{font-family:'Inter Tight',sans-serif;line-height:1.2}}h2{{margin-top:2.4em;border-top:2px solid {c['grid']};padding-top:.8em}}"
           f"table{{border-collapse:collapse;background:{c['panel']};font-size:14.5px}}th,td{{border:1px solid {c['grid']};padding:5px 9px;text-align:left;vertical-align:top}}"
           f".scroll{{overflow-x:auto;margin:1em 0}}figure{{margin:1em 0}}figure svg{{width:100%;height:auto}}figcaption,.note{{color:{c['muted']};font-size:14px}}")
    rows, ex = worked_example(e)
    w, lr, ts = r["weighted"], r["long_run"], r["term_structure"]
    sc = r["scenarios"]
    names = {"baseline": "baseline", "adverse": "adverse", "severely_adverse": "severely adverse"}
    p = e.p
    stage = {s: e.pf.n(f"st.2018.{s}.n") for s in (1, 2, 3)}
    why = [[k, v["text"]] for k, v in e.why.items()]
    sat_c = [[k, f"{sat['coef'][k]:+.5f}", f"{sat['se'][k]:.5f}", f"{sat['p'][k]:.2g}"] for k in ("const", "unrate_change_12m", "hpi_change_12m_state")]
    g = j("ecl_grid")["figure"]
    ages = [str(a) if i < 7 else f"{a}+" for i, a in enumerate(cv["age_first"])]
    body = f"""<h1>Credit Risk Lab: Phase 4 explained</h1>
<p>This page explains every number of Phase 4, the IFRS 9 expected credit loss (ECL) at {p['report_date']}. It is built from result files by <code>make explain-ecl</code> and stays on this machine.
ECL is the probability-weighted present value of the credit losses expected over the life of the loans, where the horizon is 12 months for loans whose credit risk has not risen (stage 1) and the remaining life for the others.</p>

<h2>1. One invented loan, from balance to ECL</h2>
<p>None of these figures belongs to a real loan. They go through the same <code>engine.masses</code> function as the portfolio.</p>
{grid(["step", "what", "amount", "note"], rows)}
<p>So this loan has a 12-month ECL of ${ex['ecl12']:,.2f}, and ${ex['life']:,.2f} if it were in stage 2: {ex['ratio']:.1f} times as much, because default risk over the remaining years adds up while the balance falls.</p>

<h2>2. Which loans are in which stage</h2>
<p>Stage 3 loans have an open default episode, stage 2 loans are 30 days late, have a risk that at least {p['sicr_pd_ratio']:g} times the first-December level and {100 * p['sicr_pd_increase']:.1f} points higher, or are within {p['probation_months']} months of a cure; the rest are stage 1.</p>
{numbers([
    [stage[1], "loans in stage 1", "everything else", f"balance {m(r['ead']['stage1'], 0)}; ECL over 12 months"],
    [stage[2], "loans in stage 2", "any of the three triggers", f"balance {m(r['ead']['stage2'], 0)}; lifetime ECL"],
    [stage[3], "loans in stage 3", "an open default episode", f"balance {m(r['ead']['stage3'], 0)}; balance x LGD"],
    [m(r['ead_total'], 0), "total balance", "stage balances added", "the denominator of every coverage ratio"],
])}
<p>The stage 3 count equals the number of open default episodes at the reporting date: {'it reconciles' if e.pff.get('stage3_reconciles') else 'it does NOT reconcile'}.</p>

<h2>3. The macro link</h2>
<p>The satellite model asks: given the scorecard, how much does default risk move with unemployment and house prices? Its answer, fitted on 2005 to 2012 with the changes taken during the default window (fourth quarter to fourth quarter), as the scenarios apply them:</p>
{grid(["term", "coefficient", "standard error", "p-value"], sat_c)}
<p>Unemployment up by one point adds {sat['coef']['unrate_change_12m']:.3f} to the log-odds of default, house prices up by one percent subtract {-sat['coef']['hpi_change_12m_state']:.3f}. Both signs are as expected.</p>
{numbers([
    [f"{lr['multiplier']:.3f}", "long-run multiplier on the odds", f"the satellite at the development means (unemployment {lr['macro_mean']['unrate_change_12m']:+.2f} pp, house prices {lr['macro_mean']['hpi_change_12m_state']:+.2f}%)", "after the scenario years, PD returns to this level (not to the scorecard's own)"],
    [pc(ts['long_run_pd_average_loan'], 3), "long-run annual PD of the average stage 1 loan", "scorecard x long-run multiplier", "the level the term structure settles at"],
])}
<p>In the baseline the odds multiplier of the average loan goes {', '.join(f'{x:.2f}' for x in [math.exp(v) for v in ts['macro_term'][:6]])}: there is no jump when the scenario ends.</p>

<h2>4. Seasoning and prepayment</h2>
<p>Default hazard and prepayment by loan age, in whole years (the last band is 7 and older and is held flat beyond).</p>
{grid(["age"] + ages, [["raw default hazard"] + [pc(x) for x in cv["raw_hazard"]], ["year-adjusted default hazard"] + [pc(x) for x in cv["adjusted_hazard"]], ["prepayment rate"] + [pc(x) for x in cv["prepay"]]])}
<p>The raw curve peaks at age {cv['age_first'][int(np.argmax(cv['raw_hazard']))]} and then falls; the year-adjusted curve peaks at age {cv['age_first'][int(np.argmax(cv['adjusted_hazard']))]}. The difference is the calendar-year effect, which is largest in {max(cv['year_effects'], key=cv['year_effects'].get)}: the oldest loans were seen in the bad years only if they were of the 2005 to 2007 vintages. The engine uses the adjusted shape, because the macro term already carries the calendar year. Age, year and vintage cannot be separated by the data, so this is a choice, and it is on the list of findings.</p>

<h2>5. The ECL</h2>
<p>For each scenario, each stage, in millions of dollars:</p>
{grid(["scenario", "weight", "stage 1", "stage 2", "stage 3", "total"], [[names[s], pc(p['weights'][s], 0), m(sc[s]['ecl']['stage1']), m(sc[s]['ecl']['stage2']), m(sc[s]['ecl']['stage3']), m(sc[s]['ecl']['total'])] for s in names] + [["weighted", "100%", m(w['stage1']), m(w['stage2']), m(w['stage3']), m(w['total'])]])}
<p>The weighted total of {m(w['total'])} is {pc(r['weighted_coverage'])} of the balance. {e.why['ecl-waterfall']['text']}</p>
{figure('ecl_waterfall')}
{figure('ecl_scenarios')}
<p>{e.why['ecl-scenarios']['text']}</p>

<h2>6. What if</h2>
<p>The grid shifts all three scenario paths by a parallel shock to unemployment and house prices and re-runs the whole ECL, {len(g['unemployment_pp']) * len(g['hpi_pct'])} times. The centre equals the headline figure.</p>
{figure('ecl_grid')}
<p>{e.why['ecl-grid']['text']}</p>

<h2>7. Was it right? The 2019 backtest</h2>
<p>{e.btp.n('bt.defaults')} defaults among {e.btp.n('bt.loans')} loans that were in stage 1 or 2, against {e.predicted:,.0f} predicted by the baseline PDs ({e.ratio:.2f} times). {e.why['ecl-backtest']['text']}</p>

<h2>8. Where the loans went in 2018</h2>
{figure('ecl_migration')}
<p>{e.why['ecl-migration']['text']}</p>

<h2>9. The "why" lines on the dashboard</h2>
<p>Each is an explanation consistent with the numbers, not a proof of cause.</p>
{grid(["chart", "line"], why)}

<h2>10. Five questions a reviewer would ask</h2>
{''.join(f'<h3>{inline(q)}</h3><p>{inline(a)}</p>' for q, a in questions(e))}
"""
    return f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Phase 4 explained</title><style>{css}</style></head><body>{body}</body></html>\n"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(config.ROOT)}")


if __name__ == "__main__":
    main()
