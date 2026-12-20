"""Aggregates behind the two charts and the table, published through crl.publish. Writes reports/json/<figure>.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from crl import config, publish

PERIODS = {"2008-2010": ("2008-01", "2010-12"), "2014-2018": ("2014-01", "2018-12")}
FROM_STATES = ["current", "30", "60", "90+"]
TO_STATES = [*FROM_STATES, "prepaid", "liquidated"]
CURVE_END = "2019-12"
HORIZON = 36
CRISIS = (2006, 2008)        # vintages pooled in the state map
POST_CRISIS = (2009, 2016)   # vintages the worst one is compared with
TILES = Path(__file__).parent / "viz" / "state_tiles.yml"
FOOTNOTE = f"· fewer than {publish.MIN_CELL} loans, or hidden so that such a count cannot be worked out."
SOURCE = "Source: Freddie Mac Single-Family Loan-Level Dataset, sample files."
STATE_WORDS = {"current": "current", "30": "30 days late", "60": "60 days late", "90+": "90+ days late"}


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


def table_comparison(counts: dict[int, tuple[int, int]]) -> tuple[str | None, list[int]]:
    """Title of the vintage table from {vintage: (loans, defaulted)}: crisis against post-crisis vintages, pooled, and the vintages in
    neither group. No title if a group is empty."""
    groups = [[v for v in counts if first <= v <= last] for first, last in (CRISIS, POST_CRISIS)]
    left_out = sorted(set(counts) - set(groups[0]) - set(groups[1]))
    if not all(groups):
        return None, left_out
    crisis, later = (100.0 * sum(counts[v][1] for v in g) / sum(counts[v][0] for v in g) for g in groups)
    return (f"{CRISIS[0]}-{CRISIS[1]} loans defaulted within {HORIZON} months at {crisis:.1f}%, "
            f"against {later:.1f}% for {POST_CRISIS[0]}-{POST_CRISIS[1]}"), left_out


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
    pub["subtitle"] = f"Loans that defaulted within {HORIZON} months of first payment, by vintage (% of loans)"
    starred = [str(r["vintage"]) for r in out if r["restricted"]]
    pub["note"] = " ".join(filter(None, [
        "Default means 90 days or more past due, or the loan ending in a loss event. Data to December 2019.",
        f"*{', '.join(starred)}: only loans old enough to have been watched for {HORIZON} months." if starred else "",
        FOOTNOTE if any(c["m"] for c in pub["cells"].values()) else "", SOURCE]))
    if not known:  # everything suppressed: nothing to conclude
        return pub
    cells = {r["vintage"]: (shown(pub, r["loans"]), shown(pub, r["defaulted"])) for r in out if r["vintage"] in known}
    title, left_out = table_comparison(cells)
    if title:
        pub["title"] = title
        if left_out:
            verb = "is" if len(left_out) == 1 else "are"
            pub["subtitle"] = (f"Loans that defaulted within {HORIZON} months of first payment (%). "
                               f"{', '.join(map(str, left_out))} {verb} left out of the comparison.")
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
    pub["subtitle"] = "Share of each vintage's loans that had ever defaulted, by months since first payment (% of loans)"
    pub["note"] = ("Default means 90 days or more past due, or the loan ending in a loss event. Each line stops where the data for that "
                   f"vintage is complete, at the latest December 2019. Coloured: the three highest at month {HORIZON}. " + SOURCE)
    if not at36:
        return pub
    top = max(at36, key=at36.get)
    year = {s["vintage"]: next((cid for m, cid in s["points"] if m == 12), None) for s in series}
    early = rate(pub, year[top], f"loans.{top}") if year[top] else None
    pub["title"] = curve_title(at36)
    pub["alt"] = (f"Cumulative share of loans ever defaulted by months since first payment, to December 2019: vintage {top} reaches "
                  f"{at36[top]:.2f}% by month {HORIZON} and {at[top]:.2f}% at the end of its curve"
                  + (f", {early:.2f}% after one year." if early is not None else "."))
    return pub


def curve_title(at36: dict[int, float]) -> str:
    """The worst vintage at the horizon against the range of the post-crisis vintages."""
    top = max(at36, key=at36.get)
    title = f"{top} was the worst vintage: {at36[top]:.1f}% of its loans had defaulted by month {HORIZON}"
    later = [x for v, x in at36.items() if POST_CRISIS[0] <= v <= POST_CRISIS[1] and v != top]
    if not later:
        return title
    lo, hi = f"{min(later):.1f}%", f"{max(later):.1f}%"
    span = lo if lo == hi else f"{lo} to {hi}"
    return f"{title}, against {span} for {POST_CRISIS[0]}-{POST_CRISIS[1]}"


def largest_gap(pub: dict) -> tuple | None:
    """(gap, from, to, share in the first period, share in the second) of the transition out of 30, 60 or 90+ whose share differs
    most between the two periods. Transitions with a hidden cell in either period are not candidates."""
    best = None
    first, second = pub["figure"]["panels"]
    for a, b in zip(first["rows"], second["rows"], strict=True):
        if a["from"] == "current":
            continue
        for to, x, y in zip(pub["figure"]["to"], a["cells"], b["cells"], strict=True):
            p, s = rate(pub, x, a["total"]), rate(pub, y, b["total"])
            if p is not None and s is not None and (best is None or abs(p - s) > best[0]):
                best = (abs(p - s), a["from"], to, p, s)
    return best


def roll_title(pub: dict, digits: int = 0) -> str:
    early, late = (panel["period"] for panel in pub["figure"]["panels"])
    best = largest_gap(pub)
    if best is None:
        return f"Month-to-month delinquency moves, {early} and {late}"
    _, start, to, p, s = best
    move = {"current": "returned to current", "prepaid": "were paid off", "liquidated": "were liquidated"}.get(to)
    if move is None:
        move = f"{'stayed' if to == start else 'moved to'} {STATE_WORDS[to]}"
    word = "more often" if p > s + 1 else "less often" if p < s - 1 else "about as often"
    return (f"Loans {STATE_WORDS[start]} {move} {word} in {early} ({p:.{digits}f}%) "
            f"{'as' if word == 'about as often' else 'than'} in {late} ({s:.{digits}f}%)")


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
    pub["title"] = roll_title(pub)
    pub["alt"] = "Monthly transition shares between delinquency states. " + roll_title(pub, 1) + "."
    pub["subtitle"] = "Where loans were one month later (% of each starting state)"
    pub["note"] = " ".join(["Each loan is followed from one month to the next. 90+ includes repossessed homes.",
                            FOOTNOTE, f"{SOURCE[:-1]}, vintages {vintages[0]}-{vintages[-1]}."])
    return pub


def state_counts(q) -> list[tuple]:
    """(state, vintage, loans, defaulted, observable, defaulted among observable): the vintage table's definition, by state."""
    end = config.ym_to_idx(CURVE_END)
    return q(f"""with d as (select loan_id, min(start_idx) as start_idx from int_default_episodes where start_idx <= {end} group by 1),
        l as (select loan_id, vintage, first_pay_idx, coalesce(state, '??') as state from stg_orig
              where vintage between {CRISIS[0]} and {CRISIS[1]})
        select state, vintage, count(*), count(*) filter (where d.start_idx - first_pay_idx <= {HORIZON}),
               count(*) filter (where first_pay_idx + {HORIZON} <= {end}),
               count(*) filter (where d.start_idx - first_pay_idx <= {HORIZON} and first_pay_idx + {HORIZON} <= {end})
        from l left join d using (loan_id) group by 1, 2 order by 1, 2""")


def split_states(pooled: dict[str, list[int]], tiles: dict) -> tuple[list[str], list[str]]:
    """(states published on their own, states pooled into one "rest" total). A state stands on its own with at least MIN_CELL loans and
    defaults. The rest must hold no small count and must not sit at its ceiling (which would give every member away), so further states
    join it, fewest defaults first, until both hold."""
    n = publish.MIN_CELL

    def fine(x: int) -> bool:
        return x == 0 or x >= n

    own = sorted((s for s, (loans, k) in pooled.items() if s in tiles and loans >= n and k >= n and fine(loans - k)),
                 key=lambda s: (pooled[s][1], s))
    rest = sorted(set(pooled) - set(own))
    while own and rest:
        loans, k = (sum(pooled[s][i] for s in rest) for i in (0, 1))
        pinned = k and all(pooled[s][1] < n for s in rest) and k >= (n - 1) * len(rest)
        if all(map(fine, (loans, k, loans - k))) and not pinned:
            break
        rest.append(own.pop(0))
    return sorted(own), sorted(rest)


def state_map(rows: list[tuple], tiles: dict) -> dict:
    """Publication of defaults by state, crisis vintages pooled, with the national totals as margins."""
    by_vintage: dict[int, list[int]] = {}
    for _, v, loans, _, observable, _ in rows:
        t = by_vintage.setdefault(v, [0, 0])
        t[0] += loans
        t[1] += observable
    restricted = {v for v, (loans, observable) in by_vintage.items() if loans - observable >= publish.MIN_CELL}
    pooled: dict[str, list[int]] = {}
    for state, v, loans, defaulted, observable, defaulted_observable in rows:
        n, k = (observable, defaulted_observable) if v in restricted else (loans, defaulted)
        t = pooled.setdefault(state, [0, 0])
        t[0] += n
        t[1] += k
    if unknown := sorted(set(pooled) - set(tiles) - {"??"}):
        raise ValueError(f"state codes without a tile: {', '.join(unknown)}")
    own, rest = split_states(pooled, tiles)
    c = Cells()

    def cells(prefix: str, loans: int, defaulted: int) -> dict:
        ids = {name: c.add(f"{prefix}.{name}", value) for name, value in (("loans", loans), ("defaulted", defaulted), ("not", loans - defaulted))}
        c.relations.append([ids["loans"], [ids["defaulted"], ids["not"]]])
        return ids

    ids = {code: cells(f"s.{code}", *pooled[code]) for code in own}
    others = cells("s.rest", sum(pooled[x][0] for x in rest), sum(pooled[x][1] for x in rest))
    total = cells("s.all", sum(n for n, _ in pooled.values()), sum(k for _, k in pooled.values()))
    for name in ("loans", "defaulted", "not"):
        c.relations.append([total[name], [*(ids[code][name] for code in own), others[name]]])
    # the national counts are the sums of the vintage table rows, so a reader has them already
    national = tuple(total.values())
    public = national if all(c.values[x] == 0 or c.values[x] >= publish.MIN_CELL for x in national) else (total["loans"],)
    states = [{"code": code, **tiles[code], "loans": ids.get(code, {}).get("loans"), "defaulted": ids.get(code, {}).get("defaulted")}
              for code in sorted(pooled) if code in tiles]
    pub = c.publication("tiles", {"states": states, "vintages": list(CRISIS), "horizon": HORIZON,
                                  "national": {"loans": total["loans"], "defaulted": total["defaulted"]}}, fixed=public)
    span = f"{CRISIS[0]}-{CRISIS[1]}"
    pub["subtitle"] = f"Loans of {span} that defaulted within {HORIZON} months of first payment, by property state (% of loans)"
    pub["note"] = (f"Outlined with ·: fewer than {publish.MIN_CELL} loans or {publish.MIN_CELL} defaults, or pooled so that such a count "
                   "cannot be worked out. One square per state, in an approximate US layout. " + SOURCE)
    pub["title"] = pub["alt"] = f"Share of {span} loans that defaulted within {HORIZON} months, by state"
    rates = {s["code"]: state_rate(pub, s) for s in states}
    known = sorted((s for s in states if rates[s["code"]] is not None), key=lambda s: (-rates[s["code"]], s["code"]))
    national = rate(pub, "s.all.defaulted", "s.all.loans")
    if not known or national is None:
        return pub
    named = [f"{s['name']} ({rates[s['code']]:.1f}%)" for s in known[:3]]
    listed = named[0] if len(named) == 1 else ", ".join(named[:-1]) + " and " + named[-1]
    pub["title"] = f"{listed} had the highest {span} default rates, against {national:.1f}% nationally"
    pub["alt"] = (f"Tile map of the United States. Share of {span} loans that defaulted within {HORIZON} months of first payment: "
                  f"{listed} are highest; the national rate is {national:.1f}%. {len(states) - len(known)} states or territories are outlined and not shown.")
    return pub


def state_rate(pub: dict, state: dict) -> float | None:
    """A state has a colour only with at least MIN_CELL loans and MIN_CELL defaults, both shown."""
    if not state["loans"]:
        return None
    n, k = shown(pub, state["loans"]), shown(pub, state["defaulted"])
    return None if n is None or k is None or n < publish.MIN_CELL or k < publish.MIN_CELL else 100.0 * k / n


def build(profile: str, out: Path, root: Path | None = None) -> dict[str, dict]:
    p = config.paths(profile, root)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)

    def q(sql: str) -> list:
        return con.execute(sql).fetchall()

    table = default_table(q)
    pubs = {"default_rate_table": table, "cumulative_default": cumulative_curves(q, table["figure"]["worst"]),
            "roll_rates": roll_rates(q, config.vintages(profile)),
            "state_map": state_map(state_counts(q), yaml.safe_load(TILES.read_text()))}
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
