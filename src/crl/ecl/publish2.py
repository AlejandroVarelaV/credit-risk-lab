"""Publish the ECL tables and figure data: reports/json/ecl_{results,backtest,migration,grid,waterfall,scenarios,why}.json.

Counts are suppressed cells (publish.make) in ecl_backtest.json and ecl_migration.json; every other number is an amount, a rate or a coefficient. Titles and
"why" lines are generated from the numbers in the result files; a line is written only when its numbers exist.

  python -m crl.ecl.publish2 --profile real
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from crl import config, publish
from crl.ecl import scenarios
from crl.ecl.portfolio import as_results, ecl_dir, json_dir
from crl.ecl.run_ecl import SCENARIOS
from crl.figure_data import SOURCE
from crl.lgd.lgd_publish import finish, pct

WORDS = {"baseline": "Baseline", "adverse": "Adverse", "severely_adverse": "Severely adverse"}
DEST_LABEL = {"1": "stage 1", "2": "stage 2", "3": "stage 3", "prepaid": "prepaid", "default_exit": "defaulted and left", "other_exit": "other exit",
              "no_record": "no record"}


def money(v: float) -> str:
    return f"${v / 1e6:,.1f} m"


def load(profile: str, name: str) -> dict:
    return json.loads((ecl_dir(profile) / name).read_text())


def write(profile: str, name: str, pub: dict) -> None:
    if problems := publish.check(pub):
        raise SystemExit(f"{name}: " + "; ".join(problems))
    (json_dir(profile) / name).write_text(json.dumps(pub, indent=1, sort_keys=True))


def portfolio_ead(profile: str) -> dict:
    pub = json.loads((json_dir(profile) / "ecl_portfolio.json").read_text())
    return {s: pub["figure"]["ead"][f"st.2018.{s}.n"] for s in (1, 2, 3)}


def results(profile: str) -> dict:
    r, ead = load(profile, "ecl_results.json"), portfolio_ead(profile)
    cur, sat = load(profile, "curves.json"), load(profile, "satellite.json")["fit"]
    tables = {}
    for name in SCENARIOS:
        e = r["scenarios"][name]["ecl"]
        tables[name] = {"ecl": {k: e[k] for k in ("stage1", "stage2", "stage3", "total", "lifetime_all")}, "mean_lgd": r["scenarios"][name]["mean_lgd"],
                        "expected_defaults_12m": r["scenarios"][name]["expected_defaults_12m"], "macro_term": r["scenarios"][name]["m"]}
    coverage = {name: {s: (None if ead[i + 1] is None else tables[name]["ecl"][s] / ead[i + 1]) for i, s in enumerate(("stage1", "stage2", "stage3"))}
                for name in SCENARIOS}
    total_ead = sum(v for v in ead.values() if v is not None) if all(v is not None for v in ead.values()) else None
    payload = {"report_date": r["report_date"], "weights": r["weights"], "ead": {f"stage{s}": ead[s] for s in (1, 2, 3)}, "ead_total": total_ead,
               "scenarios": tables, "coverage": coverage, "weighted": r["weighted"], "severe_scale": r["severe_scale"],
               "target_downturn_lgd": r["target_downturn_lgd"],
               "weighted_coverage": None if total_ead is None else r["weighted"]["total"] / total_ead,
               "sensitivity": r["sensitivity"], "seasoning_raw": {k: v for k, v in r["seasoning_raw"].items() if k == "weighted"},
               "prepayment": {k: v["weighted"] for k, v in r["prepayment"].items()}, "term_structure": r["term_structure"],
               "curves": {"age_first": [b["age_first"] for b in cur["bands"]], "raw_hazard": [b["hazard"] for b in cur["bands"]],
                          "adjusted_hazard": cur["year_adjusted"]["adjusted_hazard"], "log_odds": cur["year_adjusted"]["log_odds"],
                          "prepay": [b["prepay"] for b in cur["bands"]], "year_effects": dict(zip(map(str, cur["year_adjusted"]["years"]),
                                                                                                 cur["year_adjusted"]["year_effects"], strict=True))},
               "long_run": {"multiplier": r["term_structure"]["long_run_multiplier"], "macro_mean": sat["macro_mean"], "intercept": sat["coef"]["const"]}}
    return as_results(publish.make({}, [], []), **payload)


def backtest(profile: str) -> dict:
    b = load(profile, "backtest.json")
    values, relations = {}, []
    for g in b["grades"]:
        values[f"bt.{g['grade']}.loans"], values[f"bt.{g['grade']}.defaults"] = g["loans"], g["defaults"]
    values["bt.loans"], values["bt.defaults"] = b["at_risk_loans"], b["defaults"]
    relations += [["bt.loans", [f"bt.{g['grade']}.loans" for g in b["grades"]]], ["bt.defaults", [f"bt.{g['grade']}.defaults" for g in b["grades"]]]]
    for c, n in b["categories"].items():
        values[f"bt.cat.{c}"] = n
    relations.append(["bt.defaults", [f"bt.cat.{c}" for c in b["categories"]]])
    values["bt.resolved"], values["bt.unresolved"] = b["resolved"], b["unresolved"]
    relations.append(["bt.defaults", ["bt.resolved", "bt.unresolved"]])
    pub = publish.make(values, relations, [], loans=values)
    hidden = {k for k, c in pub["cells"].items() if c["m"]}
    payload = {"grades": [{"grade": g["grade"], "predicted_baseline": g["predicted_baseline"], "predicted_long_run": g["predicted_long_run"],
                           "predicted_baseline_sens": g["predicted_baseline_sens"], "grade_pd_long_run": g["grade_pd_long_run"]} for g in b["grades"]],
               "predicted": {k: b[f"predicted_{k}"] for k in ("baseline", "adverse", "severely_adverse", "long_run")},
               "predicted_sensitivity": b["predicted_baseline_intercept_2014_2017"],
               "lgd": {k: (None if "bt.resolved" in hidden else v) for k, v in b["lgd"].items() if k != "loans"},
               "predicted_12m_el_usd": b["predicted_12m_el_usd"], "share_cured_or_prepaid": b["realised_share_cured_or_prepaid"],
               "categories": list(b["categories"])}
    return as_results(pub, **payload)


def migration(profile: str, portfolio: dict) -> dict:
    import pandas as pd

    m = pd.read_parquet(ecl_dir(profile) / "migration.parquet")
    dests = ["1", "2", "3", "prepaid", "default_exit", "other_exit", "no_record"]
    values, relations = {}, []
    for o in (1, 2, 3):
        sub = m[m["origin"] == o]
        values[f"mig.{o}.all"] = len(sub)
        for d in dests:
            values[f"mig.{o}.{d}"] = int((sub["dest"] == d).sum())
        relations.append([f"mig.{o}.all", [f"mig.{o}.{d}" for d in dests]])
    for d in dests:
        values[f"mig.all.{d}"] = int((m["dest"] == d).sum())
        relations.append([f"mig.all.{d}", [f"mig.{o}.{d}" for o in (1, 2, 3)]])
    values["mig.all.all"] = len(m)
    relations += [["mig.all.all", [f"mig.{o}.all" for o in (1, 2, 3)]], ["mig.all.all", [f"mig.all.{d}" for d in dests]]]
    # stage totals of the two reporting dates are public (ecl_portfolio.json): the 2017 row totals and the 2018 stage columns
    public = [f"mig.{o}.all" for o in (1, 2, 3) if portfolio["cells"][f"st.2017.{o}.n"]["v"] == values[f"mig.{o}.all"]]
    public += [f"mig.all.{d}" for d in ("1", "2", "3") if portfolio["cells"][f"st.2018.{d}.n"]["v"] == values[f"mig.all.{d}"]]
    pub = publish.make(values, relations, [], fixed=tuple(public), loans=values, keep=tuple(f"mig.{o}.{d}" for o in (1, 2, 3) for d in dests))
    c = pub["cells"]

    def share(o: int, d: str):
        n, t = c[f"mig.{o}.{d}"]["v"], c[f"mig.{o}.all"]["v"]
        return None if n is None or not t else n / t

    s2 = {d: share(2, d) for d in ("1", "2", "3")}
    title = "Migration between stages in one year"
    if all(v is not None for v in s2.values()):
        title = (f"A year later {pct(s2['1'], 0)} of stage 2 loans are back in stage 1, {pct(s2['2'], 0)} are still in stage 2 and "
                 f"{pct(s2['3'], 0)} have moved to stage 3")
    figure = {"origins": [1, 2, 3], "destinations": dests, "labels": DEST_LABEL}
    return finish(pub, "ecl_migration", figure, title, "Where the loans of each stage at 31 December 2017 stood on 31 December 2018, share of the loans of the stage",
                  f"Loans that left the book: prepaid, defaulted and liquidated or otherwise terminated during 2018. Counts under 30 loans are not drawn. {SOURCE}",
                  f"Stacked bars by stage in 2017 of the stage or exit of the same loans in 2018. {title}.")


def waterfall(res: dict) -> dict:
    sc = res["scenarios"]
    base, adv, sev = (sc[n]["ecl"]["total"] for n in SCENARIOS)
    w = res["weights"]
    steps = [{"label": "Baseline", "value": base, "kind": "total"},
             {"label": f"Adverse, {pct(w['adverse'], 0)} weight", "value": w["adverse"] * (adv - base), "kind": "delta", "scenario_ecl": adv},
             {"label": f"Severely adverse, {pct(w['severely_adverse'], 0)} weight", "value": w["severely_adverse"] * (sev - base), "kind": "delta",
              "scenario_ecl": sev},
             {"label": "Weighted", "value": res["weighted"]["total"], "kind": "total"}]
    gap = res["weighted"]["total"] - base
    title = f"Weighting the three scenarios puts the provision at {money(res['weighted']['total'])}, {pct(gap / base, 0)} above the baseline {money(base)}"
    pub = publish.make({}, [], [])
    return finish(pub, "ecl_waterfall", {"steps": steps}, title,
                  "Expected credit loss at 31 December 2018: the baseline, then the weighted uplift of each scenario over it",
                  f"Weighted ECL = baseline + {pct(w['adverse'], 0)} x (adverse - baseline) + {pct(w['severely_adverse'], 0)} x (severely adverse - baseline). "
                  f"Scenario ECL: adverse {money(adv)}, severely adverse {money(sev)}. {SOURCE}",
                  f"Waterfall of expected credit loss from baseline to the probability-weighted figure. {title}.")


def scenario_paths(profile: str) -> dict:
    df, meta = scenarios.load()
    paths = {n: g[["quarter", "unemployment", "hpi"]].to_dict("records") for n, g in df.groupby("scenario", sort=False)}
    last = df[(df["scenario"] == "history") & (df["quarter"] == "2018Q4")].iloc[0]
    sev = df[df["scenario"] == "severely_adverse"]
    peak = sev.loc[sev["unemployment"].idxmax()]
    trough = sev.loc[sev["hpi"].idxmin()]
    fall = trough["hpi"] / last["hpi"] - 1
    title = f"The severely adverse path takes unemployment from {last['unemployment']:.1f}% to {peak['unemployment']:.1f}% and house prices down {pct(-fall, 0)}"
    hist = [r for r in paths["history"] if r["quarter"] >= "2016Q1"]
    pub = publish.make({}, [], [])
    return finish(pub, "ecl_scenarios", {"history": hist, "paths": {n: paths[n] for n in SCENARIOS}, "source": meta, "labels": WORDS}, title,
                  "Unemployment rate and house price index, history and the three Federal Reserve 2019 supervisory scenarios, quarterly",
                  "Source: Board of Governors of the Federal Reserve System, 2019 Supervisory Scenarios, Tables 1.A to 4.A (domestic variables). "
                  f"The house price index is published to the nearest integer. {SOURCE}",
                  f"Two line charts, unemployment rate and house price index, 2016 to 2022 for three scenarios. {title}.")


def grid(profile: str) -> dict:
    g = load(profile, "grid.json")
    us, hs = g["unemployment_pp"], g["hpi_pct"]
    weighted = [[g["cells"][f"{u}|{h}"]["weighted"] for h in hs] for u in us]
    baseline = [[g["cells"][f"{u}|{h}"]["baseline"] for h in hs] for u in us]
    centre = weighted[0][0]
    du, dh = weighted[-1][0] - centre, weighted[0][-1] - centre
    harder = "house prices" if dh > du else "unemployment"
    title = (f"In this model, a {us[-1]}-point rise in unemployment adds {money(du)} to the weighted ECL, a {abs(hs[-1])}% fall in house prices adds {money(dh)}: "
             f"{harder} hurt more")
    pub = publish.make({}, [], [])
    return finish(pub, "ecl_grid", {"unemployment_pp": us, "hpi_pct": hs, "weighted": weighted, "baseline_only": baseline, "ead": g["ead"], "centre": centre},
                  title, "Probability-weighted ECL at 31 December 2018 for shocks to unemployment (rows) and house prices (columns)",  # noqa: E501
                  "Each cell shifts all three scenario paths from 2019Q1: unemployment plus the shock, the house price index times (1 + shock). The centre equals the "
                  f"headline ECL. {SOURCE}",
                  f"Heatmap of weighted ECL by unemployment shock and house price shock. {title}.")


def why(profile: str, res: dict, bt: dict, gridpub: dict, curves: dict) -> dict:
    """One line per figure, each with the numbers it quotes; a line whose numbers are missing is dropped."""
    lines, dropped = {}, {}
    sc = res["scenarios"]
    base, adv, sev = (sc[n]["ecl"]["total"] for n in SCENARIOS)
    lines["ecl-waterfall"] = {"text": f"The severely adverse ECL is {sev / base:.1f} times the baseline, but it carries a {pct(res['weights']['severely_adverse'], 0)} weight, "
                                      f"so it adds {money(res['weights']['severely_adverse'] * (sev - base))} to the baseline {money(base)}. Two things drive the gap: PD rises "
                                      f"(year-1 odds x{np.exp(sc['severely_adverse']['m'][0] - sc['baseline']['m'][0]):.1f}) and LGD is scaled "
                                      f"{res['severe_scale']['k']:.2f} times to reach the {pct(res['target_downturn_lgd'])} downturn LGD.",
                              "numbers": {"ratio": sev / base, "weight": res["weights"]["severely_adverse"], "k": res["severe_scale"]["k"]}}
    g = gridpub["figure"]
    centre = g["weighted"][0][0]
    lines["ecl-grid"] = {"text": f"This comparison depends on the link in changes rather than levels: unemployment acts through the PD of the first year only, house prices through the PD "
                                 f"and, for a {abs(g['hpi_pct'][-1])}% fall, the LGD of every loan. A {g['unemployment_pp'][-1]}-point rise adds {pct(g['weighted'][-1][0] / centre - 1, 0)}, "
                                 f"a {abs(g['hpi_pct'][-1])}% fall adds {pct(g['weighted'][0][-1] / centre - 1, 0)}. A model in levels would let a lasting rise in unemployment keep "
                                 "raising the PD in every later year, and the ranking could change; the two shocks are also different in size, so the ranking is not a statement about the economy.",
                         "numbers": {"du": g["weighted"][-1][0] / centre - 1, "dh": g["weighted"][0][-1] / centre - 1}}
    pred, real = bt["figure"]["predicted"]["baseline"], bt["cells"]["bt.defaults"]["v"]
    if real:
        lines["ecl-backtest"] = {"text": f"In 2019 the baseline PDs summed to {pred:,.0f} defaults against {real:,} realised ({pred / real:.1f} times): the PDs rest on a "
                                         "calibration that includes the crisis years, and a ratio this far above 1 is consistent with a calm year. A calm year cannot show how "
                                         "the model behaves when losses rise.", "numbers": {"predicted": pred, "realised": real}}
    else:
        dropped["ecl-backtest"] = "the realised default count is hidden"
    mig = json.loads((json_dir(profile) / "ecl_migration.json").read_text())["cells"]
    n3, a3 = mig["mig.3.2"]["v"], mig["mig.3.all"]["v"]
    if n3 is not None and a3:
        lines["ecl-migration"] = {"text": f"{pct(n3 / a3, 0)} of the loans in stage 3 a year earlier are in stage 2 now: after a default is cured, a loan stays in stage 2 for "
                                          "twelve months of probation.", "numbers": {"share": n3 / a3}}
    else:
        dropped["ecl-migration"] = "the stage 3 to stage 2 cell is hidden"
    sev_peak = max(r["unemployment"] for r in json.loads((json_dir(profile) / "ecl_scenarios.json").read_text())["figure"]["paths"]["severely_adverse"])
    lines["ecl-scenarios"] = {"text": f"The paths are the Federal Reserve's 2019 stress test scenarios, built for banks' capital, not for IFRS 9: the severely adverse path peaks at "
                                      f"{sev_peak:.1f}% unemployment. Only 13 quarters are defined, so later years revert to the long-run PD within 2 years.",
                              "numbers": {"peak": sev_peak}}
    pub = publish.make({}, [], [])
    return as_results(pub, lines=lines, dropped=dropped)


def main(profile: str) -> None:
    res = load(profile, "ecl_results.json")
    portfolio = json.loads((json_dir(profile) / "ecl_portfolio.json").read_text())
    write(profile, "ecl_results.json", results(profile))
    write(profile, "ecl_backtest.json", backtest(profile))
    write(profile, "ecl_migration.json", migration(profile, portfolio))
    write(profile, "ecl_waterfall.json", waterfall(res))
    write(profile, "ecl_scenarios.json", scenario_paths(profile))
    gp = grid(profile)
    write(profile, "ecl_grid.json", gp)
    bt = json.loads((json_dir(profile) / "ecl_backtest.json").read_text())
    write(profile, "ecl_why.json", why(profile, res, bt, gp, load(profile, "curves.json")))
    print("published ecl_results, ecl_backtest, ecl_migration, ecl_waterfall, ecl_scenarios, ecl_grid, ecl_why")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
