"""The Phase 4 section of README.md. Every number is read from reports/json/ecl_*.json."""
# ruff: noqa: E501
from __future__ import annotations

from crl.ecl.report import E, limitation_items, m, pc


def readme_section() -> str:
    e = E()
    r, w, sc = e.r, e.r["weighted"], e.r["scenarios"]
    p, lr, k = e.p, r["long_run"], r["severe_scale"]
    names = {"baseline": "baseline", "adverse": "adverse", "severely_adverse": "severely adverse"}
    rows = "\n".join(f"| {names[s]} | {pc(p['weights'][s], 0)} | {m(sc[s]['ecl']['stage1'])} | {m(sc[s]['ecl']['stage2'])} | {m(sc[s]['ecl']['stage3'])} | {m(sc[s]['ecl']['total'])} |" for s in names)
    stage = {s: e.pf.n(f"st.2018.{s}.n") for s in (1, 2, 3)}
    return f"""## ECL model (Phase 4)

IFRS 9 expected credit loss on the sample portfolio at {p['report_date']}: staging, a macro-linked PD term structure, scenario LGD, three Federal Reserve 2019 scenarios and a backtest on 2019.
`make ecl` rebuilds every number below. The full validation is in [reports/validation_report.html](reports/validation_report.html) and its PDF.

![{e.why_alt('ecl_waterfall')}](reports/figures/ecl_waterfall.png)

### Staging

Stage 3: an open default episode ({stage[3]} loans). Stage 2: 30 days late, or the long-run scorecard PD at least {p['sicr_pd_ratio']:g} times its first-December value and {100 * p['sicr_pd_increase']:.1f} points higher, or within {p['probation_months']} months of a cure ({stage[2]} loans).
Stage 1: everything else ({stage[1]} loans). Stage 1 takes 12 months of expected loss, stage 2 the remaining life, stage 3 balance times LGD, undiscounted.

### Result

| scenario | weight | stage 1 | stage 2 | stage 3 | ECL |
|---|---|---|---|---|---|
{rows}
| **weighted** | 100% | {m(w['stage1'])} | {m(w['stage2'])} | {m(w['stage3'])} | **{m(w['total'])}** |

The weighted ECL is {pc(r['weighted_coverage'])} of the {m(r['ead_total'], 0)} balance and {m(w['non_linearity_gap'])} above the ECL of the weighted-average path. The severely adverse LGDs are scaled by {k['k']:.2f} so that the default-weighted mean reaches the observed downturn LGD ({pc(r['target_downturn_lgd'])}).
Prepayment sensitivity (curve x 0.5 and x 1.5): {m(r['prepayment']['0.5']['total'])} and {m(r['prepayment']['1.5']['total'])}.

![{e.why_alt('ecl_grid')}](reports/figures/ecl_grid.png)

### Method

- **Macro link:** a binomial GLM of the 12-month default on the change in unemployment and in the state house price index, with the scorecard log-odds as an offset, the changes taken during the default window as the scenarios apply them (development 2005 to 2012, out of time 2014 to 2018). After the three scenario years the PD reverts to the satellite at the development mean conditions (odds multiplier {lr['multiplier']:.3f}) over {p['reversion_years']} years.
- **Seasoning and prepayment:** curves by loan age; the default curve is estimated with calendar-year effects (the raw and the adjusted curve are both reported).
- **Exposure and discounting:** the contractual annuity balance from the current rate and Remaining Months to Legal Maturity; discounting at the current rate.
- **Sensitivity, not the headline:** the satellite intercept refitted on 2014 to 2017 gives a weighted ECL of {m(r['sensitivity']['weighted']['total'])} and {e.bt['predicted_sensitivity']:,.0f} predicted defaults in 2019.
- **Backtest:** {e.btp.n('bt.defaults')} defaults realised in 2019 against {e.predicted:,.0f} predicted by the baseline PDs ({e.ratio:.2f} times).

### ECL limitations

{chr(10).join('- ' + t for t in limitation_items(e))}
"""
