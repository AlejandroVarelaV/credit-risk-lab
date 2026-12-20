"""Aggregates behind the two charts and the table, published through crl.publish. Writes reports/json/<figure>.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from crl import config, publish

PERIODS = {"2008-2010": ("2008-01", "2010-12"), "2014-2018": ("2014-01", "2018-12")}
FROM_STATES = ["current", "30", "60", "90+"]
TO_STATES = [*FROM_STATES, "prepaid", "liquidated"]
CURVE_END = "2019-12"
HORIZON = 36


def curve_points(cum: list[int], forced: int = HORIZON, step: int = 3, min_cell: int = publish.MIN_CELL) -> list[int]:
    """Months to publish: between two published points the count rises by 0 or by at least min_cell, so no small group of loans
    can be read off the curve. `forced` (the table horizon) is kept by dropping earlier points if needed."""
    last = len(cum) - 1
    kept: list[int] = []

    def rise(m: int) -> int:
        return cum[m] - (cum[kept[-1]] if kept else 0)

    for m in sorted({*range(0, last + 1, step), last, *([forced] if forced <= last else [])}):
        if m == forced:
            while kept and 0 < rise(m) < min_cell:
                kept.pop()
            kept.append(m)
        elif rise(m) == 0 or rise(m) >= min_cell:
            kept.append(m)
    return kept


class Cells:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.loans: dict[str, int] = {}
        self.per: dict[str, int] = {}
        self.relations: list = []

    def add(self, cid: str, value: int, loans: int | None = None, per: int = 1) -> str:
        """A cell; `loans` = its distinct loans (default: the value, for cells that count loans), `per` = rows one loan can add."""
        self.values[cid] = int(value)
        if loans is not None and int(loans) != int(value):
            self.loans[cid] = int(loans)
        if per != 1:
            self.per[cid] = per
        return cid

    def publication(self, kind: str, figure: dict, fixed: tuple = ()) -> dict:
        pub = publish.make(self.values, self.relations, [], fixed=fixed, loans=self.loans, per=self.per)
        return {**pub, "kind": kind, "figure": figure}


def shown(pub: dict, cid: str) -> int | None:
    return pub["cells"][cid]["v"]


def rate(pub: dict, num: str, den: str) -> float | None:
    n, d = shown(pub, num), shown(pub, den)
    return None if n is None or not d else 100.0 * n / d


def default_table(q) -> dict:
    """% of loans with a default episode starting within 36 months of first payment (and by December 2019)."""
    end = config.ym_to_idx(CURVE_END)
    rows = q(f"""with l as (select loan_id, vintage, first_pay_idx from stg_orig),
        d as (select loan_id, min(start_idx) as start_idx from int_default_episodes where start_idx <= {end} group by 1)
        select vintage, count(*), count(*) filter (where d.start_idx - first_pay_idx <= {HORIZON}),
               count(*) filter (where first_pay_idx + {HORIZON} <= {end}),
               count(*) filter (where d.start_idx - first_pay_idx <= {HORIZON} and first_pay_idx + {HORIZON} <= {end})
        from l left join d using (loan_id) group by 1 order by 1""")
    c, out = Cells(), []
    for v, loans, defaulted, observable, defaulted_observable in rows:
        restricted = loans - observable >= publish.MIN_CELL  # fewer than that would be a small group: keep all loans
        n, k = (observable, defaulted_observable) if restricted else (loans, defaulted)
        pre = f"t.{v}."
        c.add(pre + "loans", n)
        c.add(pre + "defaulted", k)
        c.add(pre + "not", n - k)
        c.relations.append([pre + "loans", [pre + "defaulted", pre + "not"]])
        out.append({"vintage": v, "loans": pre + "loans", "defaulted": pre + "defaulted", "restricted": restricted})
    pub = c.publication("table", {"rows": out, "horizon": HORIZON, "end": CURVE_END})
    rates = {r["vintage"]: rate(pub, r["defaulted"], r["loans"]) for r in out}
    known = {v: x for v, x in rates.items() if x is not None}
    worst = sorted(known, key=known.get, reverse=True)[:3]
    pub["title"] = pub["alt"] = f"Share of loans that defaulted within {HORIZON} months of first payment, by vintage"
    pub["figure"]["worst"] = worst
    if not known:  # everything suppressed: nothing to conclude
        return pub

    def pooled(vints: list) -> float:
        chosen = [r for r in out if r["vintage"] in vints]
        return 100.0 * sum(shown(pub, r["defaulted"]) for r in chosen) / sum(shown(pub, r["loans"]) for r in chosen)

    others = [v for v in known if v not in worst]
    names = ", ".join(map(str, sorted(worst)))
    if others:
        pub["title"] = (f"The {names} vintages defaulted within {HORIZON} months at {pooled(worst):.1f}%, "
                        f"against {pooled(others):.1f}% for the other {len(others)}")
    else:
        pub["title"] = f"The {names} vintages defaulted within {HORIZON} months at {pooled(worst):.1f}%"
    lo, hi = min(known, key=known.get), max(known, key=known.get)
    pub["alt"] = (f"Share of loans that defaulted within {HORIZON} months of first payment, by vintage: highest {hi} at {known[hi]:.2f}%, "
                  f"lowest {lo} at {known[lo]:.2f}%.")
    return pub


def cumulative_curves(q, worst: list[int]) -> dict:
    end = config.ym_to_idx(CURVE_END)
    loans = dict(q("select vintage, count(*) from stg_orig group by 1"))
    starts = q(f"""with d as (select loan_id, min(start_idx) as start_idx from int_default_episodes where start_idx <= {end} group by 1)
        select o.vintage, greatest(d.start_idx - o.first_pay_idx, 0) as m, count(*) from d join stg_orig o using (loan_id) group by 1, 2""")
    c, series = Cells(), []
    for v in sorted(loans):
        # months every loan with a first payment up to March of the following year can have reached by the end date
        last = end - config.ym_to_idx(f"{v + 1}-03")
        by_month = {m: n for vv, m, n in starts if vv == v}
        cum, total = [], 0
        for m in range(last + 1):
            total += by_month.get(m, 0)
            cum.append(total)
        c.add(f"loans.{v}", loans[v])
        prev, points = None, []
        for m in curve_points(cum):
            cid = c.add(f"cum.{v}.{m}", cum[m])
            inc = c.add(f"inc.{v}.{m}", cum[m] - (c.values[prev] if prev else 0))
            c.relations.append([cid, [prev, inc] if prev else [inc]])
            prev = cid
            points.append([m, cid])
        never = c.add(f"never.{v}", loans[v] - (c.values[prev] if prev else 0))
        c.relations.append([f"loans.{v}", [prev, never] if prev else [never]])
        series.append({"vintage": v, "loans": f"loans.{v}", "points": points, "last_month": last})
    pub = c.publication("curves", {"series": series, "highlight": worst, "end": CURVE_END},
                        fixed=tuple(f"loans.{v}" for v in loans))
    at = {s["vintage"]: rate(pub, s["points"][-1][1], s["loans"]) for s in series if s["points"]}
    at36 = {s["vintage"]: rate(pub, cid, s["loans"]) for s in series for m, cid in s["points"] if m == HORIZON}
    at36 = {v: x for v, x in at36.items() if x is not None}
    pub["title"] = pub["alt"] = "Cumulative share of loans ever defaulted, by months since first payment"
    if not at36:
        return pub
    top = max(at36, key=at36.get)
    low = min(at36, key=at36.get)
    year = {s["vintage"]: next((cid for m, cid in s["points"] if m == 12), None) for s in series}
    early = rate(pub, year[top], f"loans.{top}") if year[top] else None
    times = f", {at36[top] / at36[low]:.0f} times the {low} share" if at36[low] else ""
    pub["title"] = f"{top} was the worst vintage: {at36[top]:.1f}% of its loans had defaulted by month {HORIZON}{times}"
    pub["alt"] = (f"Cumulative share of loans ever defaulted by months since first payment, to December 2019: vintage {top} reaches "
                  f"{at36[top]:.2f}% by month {HORIZON} and {at[top]:.2f}% at the end of its curve"
                  + (f", {early:.2f}% after one year." if early is not None else "."))
    return pub


def roll_rates(q, vintages: list[int]) -> dict:
    default_zb = ", ".join(f"'{z}'" for z in config.load_params("real")["default_zb_codes"])
    counts: dict = {}
    loans: dict = {}
    for v in vintages:  # one vintage at a time keeps the window in memory small; loans are disjoint between vintages
        rows = q(f"""with m as (
            select loan_id, year(period) * 12 + month(period) - 1 as i, zb_code,
                   case when status = '00' then 'current' when status = '01' then '30' when status = '02' then '60'
                        when status = 'RA' or try_cast(status as integer) >= 3 then '90+' end as state
            from stg_perf where vintage = {v}),
          t as (select loan_id, i, zb_code, state, lead(i) over w as ni, lead(zb_code) over w as nzb, lead(state) over w as nstate
                from m window w as (partition by loan_id order by i)),
          d as (select loan_id, state,
                       case {' '.join(f"when i between {config.ym_to_idx(a)} and {config.ym_to_idx(b)} then '{p}'" for p, (a, b) in PERIODS.items())} end as period,
                       case when nzb = '01' then 'prepaid' when nzb in ({default_zb}) then 'liquidated' when nzb is null then nstate end as dest
                from t where zb_code is null and state is not null and ni = i + 1)
          select period, state, dest, count(*), count(distinct loan_id) from d where period is not null and dest is not null
          group by grouping sets ((period, state, dest), (period, state))""")
        for period, state, dest, n, k in rows:
            counts[period, state, dest] = counts.get((period, state, dest), 0) + n
            loans[period, state, dest] = loans.get((period, state, dest), 0) + k
    c, panels = Cells(), []
    for p, (first, last) in PERIODS.items():
        months = config.ym_to_idx(last) - config.ym_to_idx(first) + 1
        grid = []
        for f in FROM_STATES:
            ids = [c.add(f"h.{p}.{f}.{t}", counts.get((p, f, t), 0), loans.get((p, f, t), 0), months) for t in TO_STATES]
            total = c.add(f"h.{p}.{f}.all", counts.get((p, f, None), 0), loans.get((p, f, None), 0), months)
            if c.values[total] != sum(c.values[i] for i in ids):
                raise ValueError("a row total does not add up")
            c.relations.append([total, ids])
            grid.append({"from": f, "total": total, "cells": ids})
        panels.append({"period": p, "rows": grid})
    pub = c.publication("heatmap", {"panels": panels, "to": TO_STATES})
    cure = [rate(pub, f"h.{p}.30.current", f"h.{p}.30.all") for p in PERIODS]
    early, late = PERIODS
    if None in cure:
        pub["title"] = f"Month-to-month delinquency moves, {early} and {late}"
        pub["alt"] = pub["title"] + "."
        return pub
    word = "less often" if cure[0] < cure[1] - 1 else "more often" if cure[0] > cure[1] + 1 else "about as often"
    pub["title"] = (f"Loans 30 days late returned to current {word} in {early} ({cure[0]:.0f}%) "
                    f"{'as' if word == 'about as often' else 'than'} in {late} ({cure[1]:.0f}%)")
    stay = [rate(pub, f"h.{p}.90+.90+", f"h.{p}.90+.all") for p in PERIODS]
    pub["alt"] = (f"Monthly transition shares between delinquency states: from 30 days late, {cure[0]:.1f}% returned to current in {early} "
                  f"and {cure[1]:.1f}% in {late}" + (f"; 90+ stayed 90+ in {stay[0]:.1f}% and {stay[1]:.1f}% of months." if None not in stay else "."))
    return pub


def build(profile: str, out: Path, root: Path | None = None) -> dict[str, dict]:
    p = config.paths(profile, root)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)

    def q(sql: str) -> list:
        return con.execute(sql).fetchall()

    table = default_table(q)
    pubs = {"default_rate_table": table, "cumulative_default": cumulative_curves(q, table["figure"]["worst"]),
            "roll_rates": roll_rates(q, config.vintages(profile))}
    con.close()
    out.mkdir(parents=True, exist_ok=True)
    for name, pub in pubs.items():
        if problems := publish.check(pub):
            raise SystemExit(f"{name} breaks the suppression rule: " + "; ".join(problems[:10]))
        text = json.dumps(pub, separators=(",", ":")) + "\n"
        if len(text.encode()) >= 1_000_000:
            raise SystemExit(f"{name}.json is over 1 MB")
        (out / f"{name}.json").write_text(text)
    return pubs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real", choices=config.PROFILES)
    a = ap.parse_args()
    out = config.ROOT / "reports" / "json" if a.profile == "real" else config.paths(a.profile)["base"] / "reports" / "json"
    for name, pub in build(a.profile, out).items():
        marks = [c["m"] for c in pub["cells"].values()]
        print(f"{name}: cells={len(marks)} <30={marks.count('<30')} s={marks.count('s')}\n  title: {pub['title']}")


if __name__ == "__main__":
    main()
