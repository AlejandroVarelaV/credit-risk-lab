"""reports/validation_report.html: the model validation report (light theme, printed to PDF by dashboard/scripts/print_report.mjs).

Every number is read from reports/json/*.json. The PD and LGD sections reuse the text generators of the README; the ECL sections are
written here from ecl_*.json. Nothing is typed by hand except wording.

  python -m crl.ecl.report
"""
# ruff: noqa: E501
from __future__ import annotations

import html
import json
import re

import numpy as np

from crl import config
from crl.lgd import report_text as lgd_text
from crl.pd import report_text as pd_text
from crl.results import Pub
from crl.viz import charts

JSON = config.ROOT / "reports" / "json"
OUT = config.ROOT / "reports" / "validation_report.html"


def j(name: str) -> dict:
    return json.loads((JSON / f"{name}.json").read_text())


def m(x: float, digits: int = 1) -> str:
    return f"${x / 1e6:,.{digits}f} m"


def pc(x: float, digits: int = 2) -> str:
    return f"{100 * x:.{digits}f}%"


def esc(x) -> str:
    return html.escape(str(x))


def inline(s: str) -> str:
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?!\w)", r"<em>\1</em>", s)
    return s


def figure(name: str) -> str:
    svg = (charts.FIGURES / f"{name}_light.svg").read_text()
    alt = json.loads((JSON / f"{name}.json").read_text()).get("alt", name)
    return f'<figure role="img" aria-label="{esc(alt)}">{svg[svg.index("<svg"):]}<figcaption>{esc(alt)}</figcaption></figure>'


def markdown(text: str, demote: int = 1) -> str:
    """The small subset the generated sections use: headings, tables, bullets, images, paragraphs."""
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
        elif ln.startswith("#"):
            level = len(ln) - len(ln.lstrip("#")) + demote
            out.append(f"<h{min(level, 5)}>{inline(ln.lstrip('# ').strip())}</h{min(level, 5)}>")
            i += 1
        elif ln.startswith("!["):
            name = re.search(r"figures/([a-z0-9_]+)\.png", ln)
            out.append(figure(name.group(1)) if name else "")
            i += 1
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = rows[0], [r for r in rows[2:]]
            out.append('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body) + "</tbody></table></div>")
        elif re.match(r"\s*[-*] ", ln):
            items = []
            while i < len(lines) and (re.match(r"\s*[-*] ", lines[i]) or (lines[i].startswith("  ") and lines[i].strip())):
                if re.match(r"\s*[-*] ", lines[i]):
                    items.append(re.sub(r"^\s*[-*] ", "", lines[i]))
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            out.append("<ul>" + "".join(f"<li>{inline(t)}</li>" for t in items) + "</ul>")
        else:
            para = [ln.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|", "![")) and not re.match(r"\s*[-*] ", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{inline(' '.join(para))}</p>")
    return "\n".join(out)


def table(columns: list[str], rows: list[list], note: str = "", cls: str = "") -> str:
    head = "".join(f"<th>{inline(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in rows)
    return (f'<div class="scroll {cls}"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>') + (f"<p class=note>{inline(note)}</p>" if note else "")


class E:
    """The numbers of the ECL sections."""

    def __init__(self) -> None:
        self.r = j("ecl_results")["figure"]
        self.sat = j("ecl_satellite")["figure"]
        self.bt = j("ecl_backtest")["figure"]
        self.btp = Pub("ecl_backtest")
        self.pf = Pub("ecl_portfolio")
        self.pff = j("ecl_portfolio")["figure"]
        self.mig = Pub("ecl_migration")
        self.why = j("ecl_why")["figure"]["lines"]
        self.p = config.load_params("real")["ecl"]
        self.realised = int(self.btp.data["cells"]["bt.defaults"]["v"])
        self.predicted = self.bt["predicted"]["baseline"]

    @staticmethod
    def why_alt(name: str) -> str:
        return j(name)["alt"]

    @property
    def ratio(self) -> float:
        return self.predicted / self.realised


def executive(e: E) -> str:
    w, r = e.r["weighted"], e.r
    base, adv, sev = (r["scenarios"][s]["ecl"]["total"] for s in ("baseline", "adverse", "severely_adverse"))
    return (
        f"<p>Probability-weighted IFRS 9 expected credit loss on the Freddie Mac sample portfolio at 31 December 2018 is <strong>{m(w['total'])}</strong>, "
        f"{pc(r['weighted_coverage'])} of the {m(r['ead_total'], 0)} balance. Scenario results: baseline {m(base)}, adverse {m(adv)}, severely adverse {m(sev)}, "
        f"weighted {pc(e.p['weights']['baseline'], 0)}, {pc(e.p['weights']['adverse'], 0)} and {pc(e.p['weights']['severely_adverse'], 0)}. "
        f"The weighted figure is {m(w['non_linearity_gap'])} above the ECL of the weighted-average scenario: the non-linearity that scenario weighting exists to capture.</p>"
        f"<p>The 2019 backtest does not support the level of the baseline PDs: they sum to {e.predicted:,.0f} defaults among the loans at risk and {e.realised:,} were realised "
        f"({e.ratio:.2f} times). The PDs rest on a calibration that includes 2008 to 2010, 2019 was calm, and the realised loss given default was "
        f"{pc(e.bt['lgd']['realised_default_weighted'], 1)} against {pc(e.bt['lgd']['predicted_default_weighted'], 1)} predicted. "
        f"The model errs on the conservative side in a calm year. It has not been tested in a downturn that arrives after the reporting date.</p>"
        f"<p>The findings in section 7 are rated high, medium or low by their effect on the headline figure and by how well the data can test them.</p>")


def data_section(e: E) -> str:
    c, pf = e.pf, e.pff
    stage = {s: c.n(f"st.2018.{s}.n") for s in (1, 2, 3)}
    ead = e.r["ead"]
    t17 = {s: c.n(f"st.2017.{s}.n") for s in (1, 2, 3)}
    rows = [[s, f"{stage[s]}", f"{t17[s]}", m(ead[f"stage{s}"], 0)] for s in (1, 2, 3)]
    p = e.p
    return (
        "<p>The portfolio is the Freddie Mac Single-Family Loan-Level Dataset sample files, vintages 2005 to 2016: a sample of US prime fixed-rate mortgages. "
        f"A <em>default</em> is the first month a loan is {100 * 0 + 30 * (config.load_params('real')['default_status_min'])} or more days past due (status {config.load_params('real')['default_status_min']:02d} or worse), is acquired as real estate owned, or leaves with a default termination code; "
        f"for the LGD, episodes less than {config.load_params('real')['merge_gap_months']} months apart are merged (Phase 1 and 3). "
        f"The reporting date is {p['report_date']}; the prior date, used for the stage migration, is {p['prior_report_date']}.</p>"
        "<h3>Staging</h3><ul>"
        "<li><strong>Stage 3:</strong> the loan has an open default episode.</li>"
        f"<li><strong>Stage 2:</strong> not stage 3, and any of: 30 or more days past due; a significant increase in credit risk (the long-run scorecard PD is at least {p['sicr_pd_ratio']:g} times the PD at the loan's first December snapshot and at least {100 * p['sicr_pd_increase']:.1f} points higher); "
        f"or within {p['probation_months']} months after a cure (probation).</li>"
        "<li><strong>Stage 1:</strong> everything else.</li></ul>"
        + table(["stage", f"loans {p['report_date']}", f"loans {p['prior_report_date']}", "balance at the reporting date"], rows,
                "The open-episode count and the stage 3 count reconcile exactly" if pf.get("stage3_reconciles") else "Stage 3 does not reconcile with the open-episode count.")
        + "<h3>Exposure and term</h3><p>Exposure at default is the contractual annuity balance at the end of the previous month, computed from the current balance, the current note rate and the Remaining Months to Legal Maturity of the file "
          f"(capped at {p['horizon_cap_years'] * 12} months, floored at {p['min_remaining_months']}). It ignores unscheduled prepayments except through the prepayment curve. Discounting uses the current note rate, compounded monthly.</p>")


def pd_section() -> str:
    return markdown(pd_text.readme_section(), demote=1)


def lgd_section() -> str:
    return markdown(lgd_text.readme_section(), demote=1)


def sat_rows(e: E, which: str) -> list[list]:
    old = {y["year"]: y for y in e.sat["previous"]["years"][which]}
    sens = e.sat["intercept_sensitivity"]["oot_predicted"]
    return [[y["year"], f"{y['unrate_change_12m']:+.1f}", f"{y['hpi_change_12m_state_mean']:+.1f}", pc(y["observed"], 3), pc(y["predicted_scorecard"], 3),
             pc(old[y["year"]]["predicted_satellite"], 3), pc(y["predicted_satellite"], 3), pc(sens[str(y["year"])], 3) if which == "oot" else ""]
            for y in e.sat["years"][which]]


def ecl_section(e: E) -> str:
    r, sat, cv = e.r, e.sat, e.r["curves"]
    lr = r["long_run"]
    # scenarios
    sc = r["scenarios"]
    names = {"baseline": "baseline", "adverse": "adverse", "severely_adverse": "severely adverse"}
    rows = []
    for s in names:
        x = sc[s]["ecl"]
        rows.append([names[s], pc(e.p["weights"][s], 0), m(x["stage1"]), m(x["stage2"]), m(x["stage3"]), f"**{m(x['total'])}**", m(x["lifetime_all"]), f"{sc[s]['expected_defaults_12m']:,.0f}"])
    w = r["weighted"]
    rows.append(["**weighted**", "100%", m(w["stage1"]), m(w["stage2"]), m(w["stage3"]), f"**{m(w['total'])}**", m(w["lifetime_all"]), "-"])
    cov = [[names[s], pc(r["coverage"][s]["stage1"]), pc(r["coverage"][s]["stage2"]), pc(r["coverage"][s]["stage3"])] for s in names]
    ead = r["ead"]
    out = [
        "<h3>5.1 Scenarios and weighted ECL</h3>",
        "<p>Stage 1 takes 12 months of expected loss, stage 2 the lifetime, stage 3 balance times LGD without discounting. The last two columns of the table add the lifetime ECL of every loan (not an IFRS 9 figure) and the expected number of defaults in the next 12 months.</p>",
        table(["scenario", "weight", "stage 1", "stage 2", "stage 3", "ECL", "lifetime, all loans", "defaults, 12 m"], rows),
        "<p>Coverage (ECL over balance) by stage and scenario:</p>",
        table(["scenario", "stage 1", "stage 2", "stage 3"], cov, f"Balances: stage 1 {m(ead['stage1'], 0)}, stage 2 {m(ead['stage2'], 0)}, stage 3 {m(ead['stage3'], 0)}."),
        f"<p>The weighted ECL is {m(w['non_linearity_gap'])} above the ECL of the weighted-average macro path, and putting every stage 1 loan on a lifetime horizon would add {m(w['lifetime_gap'])}.</p>",
        figure("ecl_waterfall"),
        f"<p class=why>{inline(e.why['ecl-waterfall']['text']) if 'ecl-waterfall' in e.why else ''}</p>",
        figure("ecl_scenarios"),
        f"<p class=why>{inline(e.why['ecl-scenarios']['text'])}</p>",
    ]
    # satellite
    coef = [[k, f"{sat['coef'][k]:+.5f}", f"{sat['se'][k]:.5f}", f"{sat['z'][k]:+.1f}", f"{sat['p'][k]:.2g}"] for k in ("const", "unrate_change_12m", "hpi_change_12m_state")]
    out += [
        "<h3>5.2 Macro link</h3>",
        "<p>The satellite model is a binomial GLM of default within 12 months on two macro changes, with the scorecard log-odds as a fixed offset and an intercept: "
        "the scorecard keeps its ranking, the macro terms move the level. The changes are those <em>during</em> the default window, from the fourth quarter of the snapshot year to the fourth quarter "
        "of the next (unemployment rate in points, state house price index in percent), which is how the scenarios are applied, so fit and use match. "
        "It is fitted on December snapshots 2005 to 2012 with loan-clustered standard errors and checked out of time 2014 to 2018. "
        f"At zero macro change the intercept is {sat['coef']['const']:+.3f}; the scorecard with no macro effect would over-predict the development period.</p>",
        table(["term", "coefficient", "standard error", "z", "p"], coef,
              f"Both signs are as expected (unemployment up, house prices down raise the PD). The scorecard stored by Phase 2 is reproduced exactly (largest difference {max(sat['check_phase2'].values()):.1f})."),
        "<p>The earlier specification used the changes of the 12 months <em>before</em> the snapshot. Refitted on the same rows, it gives:</p>",
        table(["term", "before the snapshot (earlier)", "during the window (used)"],
              [[k, f"{sat['previous']['coef'][k]:+.5f} (se {sat['previous']['se'][k]:.5f})", f"{sat['coef'][k]:+.5f} (se {sat['se'][k]:.5f})"] for k in ("const", "unrate_change_12m", "hpi_change_12m_state")]
              + [["development mean, unemployment change", f"{sat['previous']['macro_mean']['unrate_change_12m']:+.3f}", f"{sat['macro_mean']['unrate_change_12m']:+.3f}"],
                 ["development mean, state HPI change", f"{sat['previous']['macro_mean']['hpi_change_12m_state']:+.3f}", f"{sat['macro_mean']['hpi_change_12m_state']:+.3f}"]],
              "The sign rule holds for both."),
        "<p>Out of time, mean PD per snapshot year: observed, scorecard alone, the earlier satellite, the satellite used, and (sensitivity only, section 5.7) the satellite with the intercept refitted on 2014 to 2017:</p>",
        table(["year", "unemployment change, pp", "state HPI change, %", "observed", "scorecard", "earlier", "used", "intercept 2014-17"], sat_rows(e, "oot")),
        "<p>Development period, same columns (the intercept column is not defined there):</p>",
        table(["year", "unemployment change, pp", "state HPI change, %", "observed", "scorecard", "earlier", "used"], [r[:7] for r in sat_rows(e, "dev")]),
        f"<h4>Long-run PD</h4><p>The long-run PD is the satellite evaluated at the mean macro conditions of the development period (unemployment change {lr['macro_mean']['unrate_change_12m']:+.2f} pp, state HPI change {lr['macro_mean']['hpi_change_12m_state']:+.2f}%). "
        f"Its multiplier on the scorecard odds is {lr['multiplier']:.3f}. Scenario years 4 and 5 revert linearly to it ({e.p['reversion_years']} years), and later years use it.</p>",
    ]
    ts = r["term_structure"]
    ys = range(len(ts["mean_annual_pd"]))
    out += [
        "<p>For an average stage 1 loan the baseline path has no visible jump when the scenario ends:</p>",
        table(["year"] + [str(y + 1) for y in ys],
              [["macro term, log-odds"] + [f"{ts['macro_term'][y]:+.3f}" for y in ys],
               ["mean annual PD"] + [pc(ts["mean_annual_pd"][y]) for y in ys],
               ["mean marginal default mass"] + [pc(x, 3) for x in ts["mean_marginal_mass"]]],
              f"Long-run annual PD of the average stage 1 loan: {pc(ts['long_run_pd_average_loan'], 3)}."),
    ]
    # curves
    ages = [f"{a}" if i < 7 else f"{a}+" for i, a in enumerate(cv["age_first"])]
    out += [
        "<h3>5.3 Seasoning and prepayment curves</h3>",
        "<p>Default hazard and prepayment rate by loan age (years), pooled from the oldest band until at least "
        f"{e.p['curve_min_defaults']} defaults. The raw hazard mixes ages and calendar years; the year-adjusted hazard comes from a logistic fit with age bands and observation-year dummies and is standardised to the development year mix. "
        "The engine uses the adjusted curve's ratios.</p>",
        table(["age, years"] + ages,
              [["raw default hazard"] + [pc(x) for x in cv["raw_hazard"]], ["year-adjusted default hazard"] + [pc(x) for x in cv["adjusted_hazard"]],
               ["prepayment rate"] + [pc(x) for x in cv["prepay"]]],
              "Age, calendar year and vintage are collinear in these data; the adjusted curve at older ages mostly describes the 2005 to 2007 vintages as they aged. The last band is flat beyond age 7."),
    ]
    pp = r["prepayment"]
    out += [
        "<p>Prepayment sensitivity (prepayment curve scaled):</p>",
        table(["prepayment scale", "weighted ECL", "lifetime, all loans"], [[k, m(v["total"]), m(v["lifetime_all"])] for k, v in sorted(pp.items(), key=lambda kv: float(kv[0]))],
              "Prepayment depends on age only, not on the rate incentive: a rate fall would speed it up, a rate rise slow it down."),
        "<p>Seasoning sensitivity (the raw default-hazard curve instead of the year-adjusted one; prepayment, LGD and macro terms unchanged):</p>",
        table(["default-hazard curve", "weighted ECL", "lifetime, all loans"],
              [["year-adjusted (used)", m(r["weighted"]["total"]), m(r["weighted"]["lifetime_all"])], ["raw", m(r["seasoning_raw"]["weighted"]["total"]), m(r["seasoning_raw"]["weighted"]["lifetime_all"])]],
              f"The raw curve falls after age {cv['age_first'][int(np.argmax(cv['raw_hazard']))]}; it mixes the calendar years in which each age was observed."),
        figure("ecl_grid"), f"<p class=why>{inline(e.why['ecl-grid']['text'])}</p>",
    ]
    # LGD scale
    k = r["severe_scale"]
    out += [
        "<h3>5.4 Loss given default in the scenarios</h3>",
        f"<p>LGD is predicted by the Phase 3 two-stage model for each loan and each default year, rolled forward with the scenario house price path. "
        f"For the severely adverse scenario the LGDs are multiplied by the smallest factor of at least 1 that brings the default-weighted mean LGD of the defaults in the model to the observed downturn LGD ({pc(r['target_downturn_lgd'])}): "
        f"the factor is {k['k']:.2f} (mean LGD {pc(k['mean_before'])} before, {pc(k['mean_after'])} after).</p>",
    ]
    # backtest
    gr = e.bt["grades"]
    rows = [[g["grade"], e.btp.n(f"bt.{g['grade']}.loans"), e.btp.n(f"bt.{g['grade']}.defaults"), f"{g['predicted_baseline']:,.1f}", f"{g['predicted_baseline_sens']:,.1f}",
             f"{g['predicted_long_run']:,.1f}"] for g in gr]
    rows.append(["all", e.btp.n("bt.loans"), e.btp.n("bt.defaults"), f"{e.bt['predicted']['baseline']:,.1f}", f"{e.bt['predicted_sensitivity']:,.1f}", f"{e.bt['predicted']['long_run']:,.1f}"])
    lg = e.bt["lgd"]
    cat = {c: e.btp.n(f"bt.cat.{c}") for c in e.bt["categories"]}
    out += [
        "<h3>5.5 Backtest on 2019</h3>",
        f"<p>The loans in stage 1 or 2 at 31 December 2018 and still alive are followed for twelve months. Realised defaults are the default episodes that start in 2019 (the same definition as everywhere else). "
        f"{e.btp.n('bt.defaults')} defaults were observed among {e.btp.n('bt.loans')} loans against {e.predicted:,.0f} predicted by the baseline PDs ({e.ratio:.2f} times). "
        f"The adverse scenario predicts {e.bt['predicted']['adverse']:,.0f}, the severely adverse {e.bt['predicted']['severely_adverse']:,.0f}, and the long-run scorecard {e.bt['predicted']['long_run']:,.0f}.</p>",
        table(["grade", "loans", "defaults", "predicted, baseline (headline)", "predicted, baseline with intercept 2014-17 (sensitivity)", "predicted, long-run scorecard"], rows,
              "Grades are those of the Phase 2 rating scale. Counts under 30 are shown as such."),
        f"<p>Outcome of the 2019 default episodes: cured {cat['cured']}, prepaid {cat['prepaid']}, liquidated {cat['liquidated']}; not yet resolved: {e.btp.n('bt.unresolved')}. "
        f"Realised default-weighted LGD on the resolved episodes is {pc(lg['realised_default_weighted'])} against {pc(lg['predicted_default_weighted'])} predicted by the model on the same loans "
        f"(EAD-weighted {pc(lg['realised_ead_weighted'])} against {pc(lg['predicted_ead_weighted'])}); the realised loss is {m(lg['realised_loss_usd'], 2)} against {m(lg['predicted_loss_same_loans_usd'], 2)} predicted. "
        f"{pc(e.bt['share_cured_or_prepaid'], 1)} of the resolved episodes cured or prepaid without a liquidation loss. The unresolved episodes are the longer workouts, so the realised figure is biased downwards.</p>",
        f"<p class=why>{inline(e.why['ecl-backtest']['text'])}</p>",
    ]
    # migration
    out += [
        "<h3>5.6 Stage migration, 2017 to 2018</h3>",
        figure("ecl_migration"), f"<p class=why>{inline(e.why['ecl-migration']['text'])}</p>",
    ]
    # sensitivity: the remedy considered for the over-prediction
    sn, hd = r["sensitivity"], r["weighted"]
    si = e.sat["intercept_sensitivity"]
    srows = [[names[x], m(sc[x]["ecl"]["total"]), m(sn["scenarios"][x]["total"]), f"{sn['expected_defaults_12m'][x]:,.0f}"] for x in names]
    srows.append(["**weighted**", f"**{m(hd['total'])}**", f"**{m(sn['weighted']['total'])}**", ""])
    out += [
        "<h3>5.7 Sensitivity: the intercept refitted on 2014 to 2017</h3>",
        f"<p>The remedy considered for the over-prediction of finding 1 is to refit the satellite intercept alone, slopes and offset fixed, on the out-of-time snapshots 2014 to 2017: their labels end by 2018-12, so they were known at the reporting date. "
        f"The intercept moves from {si['const_development']:+.3f} (development) to {si['const']:+.3f} (standard error {si['se']:.3f}; {si['n_rows']:,} loan-years, {si['defaults']:,} defaults). "
        f"This is a sensitivity, not the headline.</p>",
        table(["scenario", "ECL, headline", "ECL, intercept 2014-17", "defaults, 12 m (intercept 2014-17)"], srows,
              f"Weighted: {pc(sn['weighted']['total'] / hd['total'] - 1, 1)} against the headline. The severe LGD scale becomes {sn['severe_scale']:.2f} (headline {r['severe_scale']['k']:.2f}); the long-run odds multiplier {sn['multiplier']:.3f} (headline {lr['multiplier']:.3f})."),
        f"<p>On the 2019 backtest the baseline PDs with this intercept sum to {e.bt['predicted_sensitivity']:,.0f} defaults against {e.realised:,} realised ({e.bt['predicted_sensitivity'] / e.realised:.2f} times; headline {e.ratio:.2f} times). "
        "The reason not to adopt it as the headline: it calibrates to five calm years after the crisis, so it would take the cycle out of a long-run PD and understate what a downturn would cost. It stays a sensitivity, with the gap shown.</p>",
    ]
    return "\n".join(out)


def limitation_items(e: E) -> list[str]:
    pmms = pd_text.pmms_facts()
    return [
        "**US data, sample files.** Freddie Mac prime fixed-rate loans; the files are a sample, not the book of an institution. Levels do not carry over to other markets or products.",
        "**Simplified exposure.** The contractual annuity balance from the current balance, rate and legal term. No undrawn amounts, no payment holidays, no modifications in the cash flows.",
        "**Simple macro link.** Two covariates (the national change in unemployment and the state change in house prices) with about eight years of variation, one cycle. Fit and use match: both take the change from the fourth quarter of the snapshot year to the fourth quarter of the next. A fourth-quarter change cannot see intra-year timing.",
        "**The PD is calibrated to a long run that includes the crisis.** In calm years, such as 2019, it over-predicts: that is deliberate and is not tuned away (Phase 2).",
        "**Changes, not levels.** Because the link uses changes, years 2 and 3 of the adverse paths are below the baseline in PD: the recovery after the shock lowers the 12-month change. The ECL in later years of a stress is therefore understated against a model in levels.",
        "**Seasoning.** The age curve is flat beyond age 7 (no data), and the year-adjusted curve is confounded by vintage: ages 5 to 7 are seen only in the 2005 to 2007 vintages.",
        "**Prepayment depends only on age,** not on the rate incentive, so it does not respond to the scenarios. See the sensitivity in section 5.3.",
        "**LGD has no dated cash flows** (Phase 3), unfinished workouts are excluded and bias it downwards, and the severely adverse LGD is a single scale factor.",
        "**Stage 3 LGD has no recovery-period discounting.**",
        "**COVID.** The 2020 months are not in the sample used for fitting; the COVID moratoria lengthened some workouts and are not modelled.",
        "**Channel coding change.** Third-party channel codes were collapsed after a coding change in the source (Phase 2). The effect on the PD is reported in the PD section.",
        "**House price index.** The scenario house price index is the national series published as integers; the state paths use the national change. The index is held flat after the last published quarter.",
        f"**Mortgage rate series.** {pmms[0]}. {pmms[1]}",
    ]


def limitations(e: E) -> str:
    items = limitation_items(e)
    return "<ul>" + "".join(f"<li>{inline(t)}</li>" for t in items) + "</ul>"


def findings(e: E) -> str:
    r = e.r
    oot = e.sat["years"]["oot"]
    over = sum(y["predicted_satellite"] > y["observed"] for y in oot)
    cells = e.btp.data["cells"]
    ratios = {g["grade"]: g["predicted_baseline"] / cells[f"bt.{g['grade']}.defaults"]["v"] for g in e.bt["grades"] if cells[f"bt.{g['grade']}.defaults"]["v"]}
    worst = sorted(ratios, key=ratios.get, reverse=True)[:2]
    dev_y, old_y = e.sat["years"]["dev"], {y["year"]: y for y in e.sat["previous"]["years"]["dev"]}
    dev_fit = ", ".join(f"{y['year']} {pc(y['predicted_satellite'], 2)} / {pc(y['observed'], 2)}" for y in dev_y if y["year"] in (2006, 2007, 2009))
    old_fit = ", ".join(f"{y} {pc(old_y[y]['predicted_satellite'], 2)}" for y in (2006, 2007, 2009))
    cv, pp, k = r["curves"], r["prepayment"], r["severe_scale"]
    w, lg = r["weighted"], e.bt["lgd"]
    sc = r["scenarios"]
    adv3, base3 = sc["adverse"]["macro_term"][2], sc["baseline"]["macro_term"][2]
    pd_gap = (pp["0.5"]["total"] - pp["1.5"]["total"]) / w["total"]
    cov, sr = r["coverage"], r["seasoning_raw"]["weighted"]
    g = j("ecl_grid")["figure"]
    g_du, g_dh = g["weighted"][-1][0] / g["centre"] - 1, g["weighted"][0][-1] / g["centre"] - 1
    rows = [
        ["1", "high", "Baseline PDs over-predict 2019 defaults",
         f"{e.predicted:,.0f} predicted, {e.realised:,} realised ({e.ratio:.2f} times); the ratio is largest in grades {worst[0]} ({ratios[worst[0]]:.1f} times) and {worst[1]} ({ratios[worst[1]]:.1f} times); grades with fewer than 30 defaults are left out.",
         f"Stage 1 ECL and the stage 2 lifetime ECL are overstated in a calm year. The direction is conservative. Not tuned away; a through-the-cycle PD is the stated design (Phase 2). "
         f"Remedy considered (section 5.7): refit the satellite intercept on 2014 to 2017 ({e.sat['intercept_sensitivity']['const']:+.3f} against {e.sat['intercept_sensitivity']['const_development']:+.3f}): "
         f"weighted ECL {m(r['sensitivity']['weighted']['total'])} against {m(w['total'])} ({pc(r['sensitivity']['weighted']['total'] / w['total'] - 1, 0)}), 2019 predicted defaults {e.bt['predicted_sensitivity']:,.0f} "
         f"({e.bt['predicted_sensitivity'] / e.realised:.2f} times). Not adopted as the headline: it removes the crisis from a long-run PD and would understate a downturn."],
        ["2", "high", "Single cycle behind the macro link",
         f"Coefficients rest on 2005 to 2012 (about 8 annual points); in 2014 to 2018 the satellite still over-predicts the observed rate in {over} of {len(oot)} years (section 5.2).",
         "The scenario ECL is an extrapolation: the severely adverse path lies outside the range of the development data."],
        ["3", "high", "Changes, not levels: the link ignores how long a stress lasts",
         f"the macro term in year 3 is {adv3:+.3f} (adverse) against {base3:+.3f} (baseline): the recovery after the shock lowers the 12-month change, so the adverse PD falls below the baseline from year 3. "
         f"It also drives the grid (section 5.3): unemployment acts through the first year only ({pc(g_du, 0)} for a {g['unemployment_pp'][-1]}-point rise), house prices through the PD and the LGD ({pc(g_dh, 0)} for a {abs(g['hpi_pct'][-1])}% fall), "
         "so the comparison of the two shocks is a property of this specification.",
         "A stress that persists is under-represented from year 3 on, and the ranking of unemployment against house prices could change in a model in levels. Not testable with one cycle."],
        ["4", "medium", "LGD over-predicted in the 2019 backtest",
         f"realised {pc(lg['realised_default_weighted'], 1)}, predicted {pc(lg['predicted_default_weighted'], 1)} (default-weighted); the unresolved episodes bias the realised value down.",
         "Stage 3 and the stage 2 ECL are probably high; the size of the bias cannot be measured from resolved cases alone."],
        ["5", "medium", "Stage 3 LGD does not depend on the scenario",
         f"stage 3 coverage is {pc(cov['baseline']['stage3'])} in the baseline and {pc(cov['adverse']['stage3'])} in the adverse scenario (only the severely adverse differs, through the severe scale factor {k['k']:.2f}), "
         f"although house prices move during the workout; stage 3 is {pc(w['stage3'] / w['total'], 0)} of the weighted ECL.",
         "Almost half of the ECL does not respond to the house price path of the scenarios: the stage 3 LGD uses the house prices of the reporting date, so a house price shock in the grid cannot reach stage 3 either; the grid's house price effect comes from stages 1 and 2 only."],
        ["6", "medium", "Seasoning confounded with vintage",
         f"the raw hazard peaks at age {cv['age_first'][int(np.argmax(cv['raw_hazard']))]} ({pc(max(cv['raw_hazard']))}) and falls to {pc(cv['raw_hazard'][-1])}, the year-adjusted one keeps rising (to {pc(cv['adjusted_hazard'][-1])}). "
         f"Sensitivity (section 5.3): with the raw curve the weighted ECL is {m(sr['total'])} against {m(w['total'])} ({pc(sr['total'] / w['total'] - 1, 1)}) and the lifetime ECL of all loans {m(sr['lifetime_all'])} against {m(w['lifetime_all'])} ({pc(sr['lifetime_all'] / w['lifetime_all'] - 1, 0)}).",
         "The IFRS 9 figure is little affected, because stage 1 uses 12 months and stage 3 none; the lifetime figure of stage 2 and any move of loans to stage 2 depend on the choice. The adjusted curve is used; the choice is not testable with this data."],
        ["7", "medium", "Prepayment depends on age only",
         f"halving the prepayment curve raises the weighted ECL by {m(pp['0.5']['total'] - w['total'])} and a 50% faster curve lowers it by {m(w['total'] - pp['1.5']['total'])} ({pc(pd_gap, 0)} of the ECL between the two).",
         "ECL is sensitive to a rate move that the model does not see."],
        ["8", "medium", "Severely adverse LGD is a single scale factor",
         f"factor {k['k']:.2f}, set so the default-weighted mean LGD equals the observed downturn LGD ({pc(r['target_downturn_lgd'])}).",
         "The severe ECL inherits the factor; it is applied equally to every loan."],
        ["9", "medium", "Satellite fit by year is loose in the development period",
         f"development years, satellite against observed: {dev_fit}; the earlier timing (changes before the snapshot) predicted {old_fit} for the same years: the refit on the window of the default is not a better fit in 2006 and 2007.",
         "The macro link gets the direction of the cycle, not its timing; the scenario PDs carry that error."],
        ["10", "low", "Flat age-7 hazard beyond age 7", f"the oldest band starts at age {cv['age_first'][-1]}; later years use the same hazard.", "Affects the lifetime PD of long-lived loans only."],
        ["11", "low", "Stage 3 not discounted over the recovery period", f"stage 3 ECL is {m(w['stage3'])}, {pc(w['stage3'] / w['total'], 0)} of the total.", "Overstates stage 3 ECL slightly."],
        ["12", "low", "Staging by rule, no judgement", "stage 2 comes from three automatic triggers; the migration (5.6) shows where the stages move.", "No qualitative overlay is possible with loan data alone."],
    ]
    return table(["#", "rating", "finding", "evidence", "consequence"], rows, "high: moves the ECL of a stage by more than a quarter, or cannot be tested with the data; medium: material but bounded by a sensitivity shown; low: small or limited to a subset.", cls="left")


CSS = """
:root{color-scheme:light}
body{font:11pt/1.45 "Source Sans 3",system-ui,sans-serif;color:#17231c;background:#fff;margin:0}
main{max-width:960px;margin:0 auto;padding:24px}
h1{font:700 26pt/1.15 Inter,system-ui,sans-serif;margin:0 0 4px}
h2{font:700 17pt/1.2 Inter,system-ui,sans-serif;margin:28px 0 8px;border-bottom:2px solid #7a5b1f;padding-bottom:3px;break-after:avoid}
h3{font:700 13pt/1.2 Inter,system-ui,sans-serif;margin:18px 0 6px;break-after:avoid}h4,h5{margin:12px 0 4px;break-after:avoid}
p,li{max-width:84ch}table{border-collapse:collapse;font-size:9pt;margin:8px 0;width:100%}
th,td{border:1px solid #d7d2c4;padding:3px 6px;text-align:right;vertical-align:top}th:first-child,td:first-child{text-align:left}th{background:#f1ede2}
td:nth-child(n+3):is(:last-child){text-align:left}
figure{margin:12px 0;break-inside:avoid}figure svg{max-width:100%;height:auto}figcaption{font-size:9pt;color:#4a5a50}
.note,.sub{font-size:9pt;color:#4a5a50}.why{border-left:3px solid #7a5b1f;padding-left:8px;font-size:10pt}
code{font:9pt ui-monospace,monospace;background:#f1ede2;padding:0 3px}
.scroll{overflow-x:auto}tr{break-inside:avoid}.left th,.left td{text-align:left}
@page{size:A4;margin:14mm}
"""


def build() -> str:
    e = E()
    pdm = j("pd_results")
    body = [
        "<h1>Credit risk lab: model validation report</h1>",
        f"<p class=sub>IFRS 9 expected credit loss at {e.p['report_date']}. Freddie Mac Single-Family Loan-Level Dataset, sample files, vintages 2005 to 2016. Every number is read from <code>reports/json</code>; {pdm['min_cell']} is the smallest group published.</p>",
        "<h2>1. Executive summary</h2>", executive(e),
        "<h2>2. Data and definitions</h2>", data_section(e),
        "<h2>3. PD</h2>", pd_section(),
        "<h2>4. LGD</h2>", lgd_section(),
        "<h2>5. ECL</h2>", ecl_section(e),
        "<h2>6. Limitations</h2>", limitations(e),
        "<h2>7. Model risk findings</h2>", findings(e),
    ]
    fonts = ""
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Credit risk lab: model validation report</title><meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style>{fonts}</head><body><main>{"".join(body)}</main></body></html>'


def main() -> None:
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(config.ROOT)} ({OUT.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
