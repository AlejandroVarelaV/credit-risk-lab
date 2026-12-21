"""The "why" line under each dashboard chart -> reports/json/why.json.

Every number in a line comes from this repository: the house price series pulled by the macro step, loan counts published here through
crl.publish, or cells of the other result files. A line is written only when the numbers support what it says; otherwise it is listed under
"dropped" with the reason. Wording is "consistent with": these are associations, not tests of cause.

  python -m crl.why --profile real        (after the Phase 1, 2 and 3 result files)
"""
from __future__ import annotations

import argparse
import json

from crl import config, publish
from crl.figure_data import Cells
from crl.lgd import realised

STATE_NAMES = {"AZ": "Arizona", "FL": "Florida", "NV": "Nevada", "CA": "California"}
VINTAGE_GROUPS = {"2007": (2007, 2007), "2006_2008": (2006, 2008), "2009_2016": (2009, 2016)}


def pct(v: float, digits: int = 1) -> str:
    return f"{100 * v:.{digits}f}%"


def price_change(series: dict[str, float], first: str, last: str) -> float:
    """Change of a quarterly index between the quarters starting at `first` and `last` (YYYY-MM-DD)."""
    return series[last] / series[first] - 1


def peak_to_trough(series: dict[str, float]) -> dict:
    """Highest quarter of 2005-2008 and the lowest quarter after it, up to 2013."""
    peak = max((d for d in series if "2005" <= d[:4] <= "2008"), key=series.get)
    trough = min((d for d in series if peak < d and d[:4] <= "2013"), key=series.get)
    return {"peak": peak, "trough": trough, "change": series[trough] / series[peak] - 1}


def hpi(con, series_id: str) -> dict[str, float]:
    rows = con.execute("select strftime(ref_date, '%Y-%m-%d'), value from stg_macro where series_id = ?", [series_id]).fetchall()
    return {d: float(v) for d, v in rows if v is not None}


def underwater(con) -> Cells:
    """Loans of the PD panel by vintage group: ever above 100% updated LTV at an observation date, or not."""
    rows = con.execute("""select vintage, over, count(*) from (
        select loan_id, any_value(vintage) as vintage, coalesce(max(updated_ltv), 0) > 100 as over from mart_pd_panel group by loan_id
    ) group by 1, 2""").fetchall()
    c = Cells()
    for name, (first, last) in VINTAGE_GROUPS.items():
        over = sum(n for v, o, n in rows if first <= v <= last and o)
        rest = sum(n for v, o, n in rows if first <= v <= last and not o)
        total = c.add(f"uw.{name}.all", over + rest)
        c.relations.append([total, [c.add(f"uw.{name}.over", over), c.add(f"uw.{name}.not", rest)]])
    return c


def share(pub: dict, num: str, den: str) -> float | None:
    n, d = pub["cells"].get(num, {}).get("v"), pub["cells"].get(den, {}).get("v")
    return None if n is None or not d else n / d


class Lines:
    def __init__(self) -> None:
        self.kept: dict = {}
        self.dropped: list = []

    def add(self, chart: str, numbers: dict, supported, text) -> None:
        """`text` is a function of the numbers, called only when all are present and `supported` holds."""
        missing = [k for k, v in numbers.items() if v is None]
        if missing:
            self.dropped.append({"chart": chart, "reason": f"not published under suppression: {', '.join(missing)}"})
        elif not supported(numbers):
            self.dropped.append({"chart": chart, "reason": "the numbers do not support the explanation", "numbers": numbers})
        else:
            self.kept[chart] = {"text": text(numbers), "numbers": numbers}


def lines(out: Lines, us: dict, states: dict, pubs: dict, uw: dict) -> None:
    fall = peak_to_trough(us)
    crisis = price_change(us, "2008-01-01", "2010-10-01")
    later = price_change(us, "2014-01-01", "2018-10-01")
    over = {k: share(uw, f"uw.{k}.over", f"uw.{k}.all") for k in VINTAGE_GROUPS}
    lgd = pubs["lgd_realised"]
    cure = {y: share(lgd, f"y.{y}.cured", f"y.{y}.all") for y in (2008, 2009, 2017)}
    cure_2017_plain = share(lgd, "dis3.2017.N.cured", "dis3.2017.N.all")

    out.add("curves", {"fall": fall["change"], "over_2007": over["2007"]}, lambda n: n["fall"] < 0 and n["over_2007"] > 0,
            lambda n: f"National house prices fell {pct(-n['fall'])} from their {fall['peak'][:4]} peak to their {fall['trough'][:4]} low, and "
                      f"{pct(n['over_2007'])} of 2007 loans owed more than the estimated value of the home at some observation date. That is "
                      "consistent with 2007 doing worst: a borrower in that position cannot repay by selling.")
    out.add("vintages", {"crisis": over["2006_2008"], "post": over["2009_2016"]}, lambda n: n["crisis"] > n["post"],
            lambda n: f"{pct(n['crisis'])} of 2006-2008 loans owed more than the estimated value of the home at some observation date, "
                      f"against {pct(n['post'])} of 2009-2016 loans, which were made after most of the fall in prices.")
    worst = {s: peak_to_trough(series)["change"] for s, series in states.items()}
    out.add("states", {"national": fall["change"], **worst}, lambda n: all(n[s] < n["national"] for s in worst),
            lambda n: "House prices fell " + ", ".join(f"{pct(-n[s])} in {STATE_NAMES.get(s, s)}" for s in worst)
                      + f", against {pct(-n['national'])} nationally: the states with the highest default rates had deeper price falls.")
    out.add("rolls", {"crisis": crisis, "later": later}, lambda n: n["crisis"] < 0 < n["later"],
            lambda n: f"National house prices changed by {pct(n['crisis'])} over 2008-2010 and by +{pct(n['later'])} over 2014-2018. Falling "
                      "prices leave a late borrower fewer ways to catch up or sell, consistent with more loans rolling to 90+ days then.")

    res = pubs["pd_results"]["figure"]
    cal = res["calibration"]["scorecard"]
    oot_key = next(k for k in cal if k.startswith("oot"))
    # the same figures as the calibration chart's title: mean row PD and default rate of the out-of-time years
    years = [v for k, v in res["by_year"]["scorecard"].items() if int(k) >= 2014]
    observed = sum(v["defaults"] for v in years) / sum(v["rows"] for v in years)
    predicted = sum(v["pd_sum"] for v in years) / sum(v["rows"] for v in years)
    auc = res["metrics"]["scorecard"]
    out.add("pd-roc", {"auc_in": auc["in_time"]["auc"], "auc_oot": auc["oot_all"]["auc"], "observed": observed, "predicted": predicted},
            lambda n: n["auc_in"] - n["auc_oot"] < 0.05 and n["predicted"] > 1.2 * n["observed"],
            lambda n: f"Ranking holds better than the level (AUC {n['auc_oot']:.3f} out of time, {n['auc_in']:.3f} in time, while the average PD was "
                      f"{pct(n['predicted'], 2)} against {pct(n['observed'], 2)} observed): a change in the market moves all loans' risk together "
                      "more than it reorders them.")
    top = min(cal[oot_key], key=lambda g: g["grade"])
    out.add("pd-calibration", {"later": later, "cure_2008": cure[2008], "cure_2017": cure[2017], "cure_2017_no_disaster": cure_2017_plain,
                               "grade1_observed": top["observed"], "grade1_predicted": top["predicted"]},
            lambda n: n["later"] > 0 and n["cure_2017_no_disaster"] > n["cure_2008"] and n["grade1_predicted"] > n["grade1_observed"],
            lambda n: "Grade PDs are long-run averages of development years that include the crisis. In 2014-2018 national prices rose "
                      f"{pct(n['later'])} and delinquent borrowers got out more often: {pct(n['cure_2017'])} of 2017 default episodes cured "
                      f"({pct(n['cure_2017_no_disaster'])} leaving out disaster episodes) against {pct(n['cure_2008'])} of 2008 ones. This is "
                      f"consistent with every grade over-predicting, the top one included ({pct(n['grade1_observed'], 3)} observed against "
                      f"{pct(n['grade1_predicted'], 3)}).")
    pts = pubs["pd_points"]
    var = next((x for x in pts["figure"]["variables"] if x["variable"] == "worst_status_12m"), None) if pts else None
    rates = [share(pts, b["defaults"], b["rows"]) for b in var["bins"]] if var else []
    rates = [r for r in rates if r is not None]
    out.add("pd-points", {"lowest": min(rates) if len(rates) > 1 else None, "highest": max(rates) if len(rates) > 1 else None},
            lambda n: n["highest"] > 2 * n["lowest"],
            lambda n: f"Payment history carries the most points because the groups are far apart: {pct(n['highest'])} of observations in the "
                      f"riskiest group defaulted within a year against {pct(n['lowest'], 2)} in the safest.")

    lgd_model = pubs["lgd_model"]["figure"]
    ncured, none = share(lgd, "cat.cured", "sample.all"), share(lgd, "hist.0", "sample.all")
    out.add("lgd-distribution", {"cured": ncured, "no_loss": none}, lambda n: n["no_loss"] >= n["cured"] > 0.3,
            lambda n: f"{pct(n['cured'])} of the defaults in the sample cured, and a cured default loses no balance by definition. With loans "
                      f"repaid in full, that is consistent with {pct(n['no_loss'])} costing nothing; the losses come from liquidations.")
    hold = lgd_model["by_bucket"]["dev_holdout"]
    low = hold["0"]["two_stage"]["dw"]["realised"]["v"]
    high = hold[str(len(lgd_model["bucket_labels"]) - 2)]["two_stage"]["dw"]["realised"]["v"]
    rank = lgd_model["metrics"]["dev_holdout"]["benchmark"]["severity"]["spearman"]["v"]
    out.add("lgd-ltv", {"low": low, "high": high, "severity_rank": rank}, lambda n: n["high"] > n["low"] and abs(n["severity_rank"]) < 0.1,
            lambda n: f"The mean loss in the development holdout rose from {pct(n['low'])} with updated LTV {lgd_model['bucket_labels'][0]} to "
                      f"{pct(n['high'])} with {lgd_model['bucket_labels'][-2]}. The rise is consistent with more defaults ending in a loss, not with larger "
                      f"losses: among loss cases, LTV groups barely order the size of the loss (rank correlation {n['severity_rank']:.2f}).")
    d = lgd_model["downturn"]["decomposition"]["dw"] or {}
    out.add("lgd-year", {"cure_2009": cure[2009], "cure_2017": cure[2017], "severity_down": d.get("s_down"), "severity_other": d.get("s_other"),
                         "crisis": crisis, "later": later},
            lambda n: n["crisis"] < 0 < n["later"] and n["cure_2017"] > n["cure_2009"] and n["severity_down"] > n["severity_other"],
            lambda n: f"Both. {pct(n['cure_2009'])} of 2009 default episodes cured against {pct(n['cure_2017'])} of 2017 ones, and a loss, when "
                      f"there was one, averaged {pct(n['severity_down'])} for defaults of the downturn years against {pct(n['severity_other'])} for "
                      f"the others. Prices changed {pct(n['crisis'])} over 2008-2010 and +{pct(n['later'])} over 2014-2018, consistent with both.")


def build(profile: str) -> dict:
    params = config.load_params(profile)
    out_dir = realised.out_dir(profile)
    pubs = {n: json.loads((out_dir / f"{n}.json").read_text()) for n in ("lgd_realised", "lgd_model", "pd_results", "pd_points")}
    worst = json.loads((out_dir / "state_map.json").read_text())
    rates = [(worst["cells"][s["defaulted"]]["v"] / worst["cells"][s["loans"]]["v"], s["code"]) for s in worst["figure"]["states"]
             if s["loans"] and worst["cells"][s["defaulted"]]["v"] is not None and worst["cells"][s["loans"]]["v"]]
    codes = [code for _, code in sorted(rates, reverse=True)[:3]]
    paths = config.paths(profile)
    con = config.connect(paths["db"], paths["tmp"] / "duck", read_only=True)
    us = hpi(con, params["macro"]["national_hpi"])
    states = {c: hpi(con, c + params["macro"]["state_hpi_suffix"]) for c in codes}
    cells = underwater(con)
    pub = cells.publication("results", {})
    collected = Lines()
    lines(collected, us, states, pubs, pub)
    pub["figure"] = {"lines": collected.kept, "dropped": collected.dropped,
                     "house_prices": {"series": params["macro"]["national_hpi"], **peak_to_trough(us)}}
    if problems := publish.check(pub):
        raise SystemExit("why.json breaks the suppression rule: " + "; ".join(problems[:10]))
    (out_dir / "why.json").write_text(json.dumps(pub, separators=(",", ":"), default=float) + "\n")
    return pub


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    pub = build(ap.parse_args().profile)
    print(f"why: {len(pub['figure']['lines'])} lines, {len(pub['figure']['dropped'])} dropped")
