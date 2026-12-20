"""Build reports/json/phase1_checks.json and reports/phase1_checks.md from the real database.

Every cell knows how many DISTINCT LOANS it holds (the suppression threshold) and how many rows one loan can add to it. A margin gets its
own loan count from GROUPING SETS: the loans of two cells overlap, so the loans of a total are not the sum of its parts.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from crl import config, publish

JSON_PATH = config.ROOT / "reports" / "json" / "phase1_checks.json"
MD_PATH = config.ROOT / "reports" / "phase1_checks.md"

OUTCOMES = ["liquidated", "prepaid", "cured", "censored_unresolved"]
YEARS = [2016, 2017, 2018]
ORDER = ["HARP", "Default episodes", "default_12m by observation year, split", "LGD episodes: outcome by", "PD panel: loan-quarters", "PD panel: from",
         "default_12m by observation year (", "LGD episodes by outcome", "Liquidated", "Merged"]
QUARTERS_PER_YEAR, QUARTERS_ALL = 4, 56  # quarter-ends a loan can contribute to a cell (one year, or 2005-2018)


class Builder:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.loans: dict[str, int] = {}
        self.per: dict[str, int] = {}
        self.relations: list = []
        self.tables: list = []

    def cell(self, cid: str, value=None, loans=None, per: int = 1) -> dict:
        """A cell. `loans` defaults to the value (the cell counts loans). per = rows one loan can contribute."""
        if value is not None:
            self.values[cid] = int(value)
            if loans is not None and int(loans) != int(value):
                self.loans[cid] = int(loans)
            if per != 1:
                self.per[cid] = per
        return {"cell": cid}

    def rel(self, total: str, parts: list[str]) -> None:
        if self.values[total] != sum(self.values[p] for p in parts):
            raise ValueError(f"margin {total} does not add up")
        self.relations.append([total, parts])

    def total(self, total: str, parts: list[str]) -> None:
        """A margin over cells whose loans are disjoint (different vintages, or loan counts): values and loans simply add."""
        if total not in self.values:
            self.cell(total, sum(self.values[p] for p in parts), sum(self.loans.get(p, self.values[p]) for p in parts),
                      per=max(self.per.get(p, 1) for p in parts))
        self.rel(total, parts)


def grouped(q, base: str, dims: list[str], sets: list[tuple]) -> dict:
    """{(dim values, None for a margin): (rows, distinct loans)}. `base` selects loan_id and the dims (never NULL)."""
    gs = ", ".join("(" + ", ".join(s) + ")" for s in sets)
    out = {}
    for row in q(f"select {', '.join(dims)}, count(*), count(distinct loan_id) from ({base}) group by grouping sets ({gs})"):
        out[tuple(row[:len(dims)])] = (row[len(dims)], row[len(dims) + 1])
    return out


def harp_table(q, b: Builder) -> None:
    # DTI totals and "DTI present" are deliberately not published: with the HARP count they would give away the small non-HARP cells
    cols = ["loans", "harp", "non_harp", "dti_missing_harp", "dti_missing_non_harp"]
    rows = q("""select vintage, count(*),
        count(*) filter (where harp_indicator = 'Y'), count(*) filter (where harp_indicator is distinct from 'Y'),
        count(*) filter (where dti is null and harp_indicator = 'Y'), count(*) filter (where dti is null and harp_indicator is distinct from 'Y')
        from stg_orig group by 1 order by 1""")
    out, vints = [], []
    for v, *n in rows:
        vints.append(v)
        ids = {c: f"harp.{v}.{c}" for c in cols}
        out.append([str(v), *[b.cell(ids[c], x) for c, x in zip(cols, n, strict=True)]])
        b.rel(ids["loans"], [ids["harp"], ids["non_harp"]])
        if n[1] == n[3]:  # every HARP loan lacks DTI, as the guide says, so a reader knows the two counts are equal
            b.rel(ids["harp"], [ids["dti_missing_harp"]])
    for c in cols:
        b.total(f"harp.all.{c}", [f"harp.{v}.{c}" for v in vints])
    out.append(["all", *[b.cell(f"harp.all.{c}") for c in cols]])
    b.tables.append({"title": "HARP indicator and missing DTI by vintage (loans)",
                     "note": "HARP = `harp_indicator` Y (Relief Refinance). The guide says DTI is Not Available for all HARP loans.",
                     "columns": ["vintage", "loans", "HARP", "non-HARP", "DTI missing, HARP", "DTI missing, non-HARP"], "rows": out})


def lgd_table(q, b: Builder) -> None:
    per = config.load_params("real")["max_episodes_per_loan"]
    base = """select loan_id, case when outcome = 'liquidated' then 'liquidated' else 'other' end as o,
        case when loss_status in ('defect', 'not_applicable') then loss_status else 'loss' end as s from mart_lgd_defaults"""
    rows, cols = ["liquidated", "other"], ["loss", "defect", "not_applicable"]
    g = grouped(q, base, ["o", "s"], [("o", "s"), ("o",), ("s",), ()])
    for o in [*rows, None]:
        for s in [*cols, None]:
            n, k = g.get((o, s), (0, 0))
            b.cell(f"lgd.{o or 'all'}.{s or 'all'}", n, k, per)
    for o in rows:
        b.rel(f"lgd.{o}.all", [f"lgd.{o}.{s}" for s in cols])
    for s in cols:
        b.rel(f"lgd.all.{s}", [f"lgd.{o}.{s}" for o in rows])
    b.rel("lgd.all.all", [f"lgd.{o}.all" for o in rows])
    b.rel("lgd.all.all", [f"lgd.all.{s}" for s in cols])
    labels = {"liquidated": "liquidated", "other": "prepaid, cured, censored or unresolved", "all": "all"}
    b.tables.append({"title": "LGD episodes: outcome by loss status",
                     "note": "`with a loss status` covers observed, true_zero, too_recent, suspect_zero and missing_components.",
                     "columns": ["outcome", "with a loss status", "defect", "not_applicable", "all"],
                     "rows": [[labels[o], *[b.cell(f"lgd.{o}.{s}") for s in [*cols, "all"]]] for o in [*rows, "all"]]})


DISASTER_MONTHS = "select loan_id, year(period) * 12 + month(period) - 1 as period_idx from stg_perf where disaster_flag = 'Y'"


def disaster_episode_table(q, b: Builder) -> None:
    per = config.load_params("real")["max_episodes_per_loan"]
    base = f"""with d as ({DISASTER_MONTHS}),
        e as (select l.loan_id, l.episode_id, year(l.default_date) as y, l.outcome, m.start_idx, coalesce(m.end_idx, 999999) as last_idx
              from mart_lgd_defaults l join int_episode_merged m using (loan_id, episode_id)
              where year(l.default_date) between {YEARS[0]} and {YEARS[-1]}),
        x as (select e.y, e.outcome, e.loan_id, e.episode_id, count(d.loan_id) > 0 as flag
              from e left join d on d.loan_id = e.loan_id and d.period_idx between e.start_idx and e.last_idx group by all)
        select y, loan_id, case when flag then 'Y' else 'N' end as f,
               case when outcome in ('censored', 'unresolved') then 'censored_unresolved' else outcome end as o from x"""
    g = grouped(q, base, ["y", "f", "o"], [("y", "f", "o"), ("y", "f"), ("y", "o"), ("y",)])
    out = []
    for y in YEARS:
        for f in ["Y", "N", None]:
            for o in [*OUTCOMES, None]:
                n, k = g.get((y, f, o), (0, 0))
                b.cell(f"dis.{y}.{f or 'all'}.{o or 'all'}", n, k, per)
        for f in ["Y", "N"]:
            b.rel(f"dis.{y}.{f}.all", [f"dis.{y}.{f}.{o}" for o in OUTCOMES])
        for o in [*OUTCOMES, "all"]:
            b.rel(f"dis.{y}.all.{o}", [f"dis.{y}.Y.{o}", f"dis.{y}.N.{o}"])
        b.rel(f"dis.{y}.all.all", [f"dis.{y}.all.{o}" for o in OUTCOMES])
        out += [[str(y), label, *[b.cell(f"dis.{y}.{f}.{o}") for o in [*OUTCOMES, "all"]]] for f, label in (("Y", "Y"), ("N", "no"), ("all", "all"))]
    b.tables.append({"title": "Default episodes starting 2016-2018: disaster flag by outcome",
                     "note": "Flag Y: `Delinquency Due to Disaster` is Y in at least one month of the (merged) episode.",
                     "columns": ["default year", "disaster flag", "liquidated", "prepaid", "cured", "censored or unresolved", "all"], "rows": out})


def pd_cells(q, b: Builder) -> list[int]:
    """Panel rows, defaults and non-defaults per observation year: loan-quarters, with the distinct loans behind them."""
    years = q("""select year(obs_date), count(*), count(distinct loan_id), count(*) filter (where default_12m = 1),
        count(distinct loan_id) filter (where default_12m = 1), count(*) filter (where default_12m = 0),
        count(distinct loan_id) filter (where default_12m = 0) from mart_pd_panel group by 1 order by 1""")
    for y, n, nl, d, dl, z, zl in years:
        pre = f"pd.{y}."
        b.cell(pre + "rows", n, nl, QUARTERS_PER_YEAR)
        b.cell(pre + "defaults", d, dl, QUARTERS_PER_YEAR)
        b.cell(pre + "nodefault", z, zl, QUARTERS_PER_YEAR)
        b.rel(pre + "rows", [pre + "defaults", pre + "nodefault"])
    return [y for y, *_ in years]


def disaster_pd_table(q, b: Builder) -> None:
    rows = q(f"""with d as ({DISASTER_MONTHS}),
        p as (select loan_id, obs_date, year(obs_date) as y, default_12m, year(obs_date) * 12 + month(obs_date) - 1 as t
              from mart_pd_panel where year(obs_date) between {YEARS[0]} and {YEARS[-1]}),
        first_ep as (select p.loan_id, p.obs_date, e.start_idx, coalesce(e.end_idx, 999999) as last_idx
              from p join int_default_episodes e on e.loan_id = p.loan_id and e.start_idx between p.t + 1 and p.t + 12
              where p.default_12m = 1 qualify row_number() over (partition by p.loan_id, p.obs_date order by e.start_idx) = 1),
        flagged as (select f.loan_id, f.obs_date, count(d.loan_id) > 0 as flag
              from first_ep f left join d on d.loan_id = f.loan_id and d.period_idx between f.start_idx and f.last_idx group by all)
        select p.y, count(*) filter (where flag), count(distinct p.loan_id) filter (where flag),
                    count(*) filter (where not flag), count(distinct p.loan_id) filter (where not flag)
        from p left join flagged f using (loan_id, obs_date) group by 1 order by 1""")
    out = []
    for y, w, wl, wo, wol in rows:
        pre = f"pd.{y}."
        b.cell(pre + "flag", w, wl, QUARTERS_PER_YEAR)
        b.cell(pre + "noflag", wo, wol, QUARTERS_PER_YEAR)
        b.rel(pre + "defaults", [pre + "flag", pre + "noflag"])  # also checks every default found its episode
        out.append([str(y), b.cell(pre + "rows"), b.cell(pre + "defaults"), {"rate": [pre + "defaults", pre + "rows"]},
                    b.cell(pre + "flag"), {"rate": [pre + "flag", pre + "rows"]}, b.cell(pre + "noflag"), {"rate": [pre + "noflag", pre + "rows"]}])
    b.tables.append({"title": "default_12m by observation year, split by the disaster flag of the default episode (loan-quarters)",
                     "note": "The episode is the first one starting in t+1..t+12. The flag looks at the whole episode. Rates are % of all rows of the year.",
                     "columns": ["year", "rows", "defaults", "rate %", "flag Y", "rate %", "no flag", "rate %"], "rows": out})


def censored_table(q, b: Builder) -> None:
    # codes 16 and 96 are published together: separately, single vintages hold fewer than 30 loans
    rec = {(v, o): (n, k, vl) for v, o, n, k, vl in q("select vintage, outcome, n, loans, vintage_loans from pd_panel_reconciliation")}
    vints = sorted({v for v, _ in rec})
    for v in vints:
        pre = f"cen.{v}."
        def get(o, v=v):
            return rec.get((v, o), (0, 0, 0))

        candidates = sum(n for (vv, _), (n, _, _) in rec.items() if vv == v)
        loans_candidates = max(vl for (vv, _), (_, _, vl) in rec.items() if vv == v)
        both = get("censored_code_16")[0] + get("censored_code_96")[0]
        loans_both = get("censored_code_16")[1] + get("censored_code_96")[1]  # a loan has one zero balance code
        b.cell(pre + "candidates", candidates, loans_candidates, QUARTERS_ALL)
        b.cell(pre + "both", both, loans_both, QUARTERS_ALL)
        # a lower bound for the loans of the rest: only used to compare with the threshold
        b.cell(pre + "other", candidates - both, max(loans_candidates - loans_both, 0), QUARTERS_ALL)
        b.rel(pre + "candidates", [pre + "both", pre + "other"])
    for c in ["candidates", "both", "other"]:
        b.total(f"cen.all.{c}", [f"cen.{v}.{c}" for v in vints])
    b.rel("cen.all.candidates", ["cen.all.both", "cen.all.other"])
    b.tables.append({"title": "PD panel: loan-quarters excluded as censored (zero balance codes 16 and 96)",
                     "columns": ["vintage", "candidates", "excluded (16 or 96)", "% of candidates"],
                     "rows": [[str(v), b.cell(f"cen.{v}.candidates"), b.cell(f"cen.{v}.both"), {"rate": [f"cen.{v}.both", f"cen.{v}.candidates"]}]
                              for v in [*vints, "all"]]})


def pipeline_tables(q, b: Builder) -> dict:
    """What the explanation page needs beyond the other tables. Shares cell ids with them, so margins are protected together."""
    per = config.load_params("real")["max_episodes_per_loan"]
    rec = {o: (n, k) for o, n, k in q("select outcome, sum(n), sum(loans) from pd_panel_reconciliation group by 1")}
    parts = {"kept": "kept", "open": "in_open_default_episode", "terminated": "terminated_at_t", "no_record": "no_record_at_t",
             "stops": "censored_record_stops"}
    for k, v in parts.items():
        n, loans = rec.get(v, (0, 0))
        b.cell(f"funnel.{k}", n, loans, QUARTERS_ALL)
    b.rel("cen.all.candidates", ["funnel.kept", "funnel.open", "funnel.terminated", "cen.all.both", "funnel.no_record", "funnel.stops"])
    b.tables.append({"title": "PD panel: from candidate loan-quarters to kept rows", "columns": ["step", "loan-quarters"], "rows": [
        [label, b.cell(cid)] for label, cid in [
            ("candidates", "cen.all.candidates"), ("in an open default episode", "funnel.open"), ("terminated in that month", "funnel.terminated"),
            ("censored: code 16 or 96 within 12 months", "cen.all.both"), ("censored: records stop", "funnel.stops"),
            ("no record that month", "funnel.no_record"), ("kept", "funnel.kept")]]})

    years = pd_cells(q, b)
    b.rel("funnel.kept", [f"pd.{y}.rows" for y in years])
    b.tables.append({"title": "default_12m by observation year (loan-quarters)", "columns": ["year", "rows", "defaults", "rate %"], "rows": [
        [str(y), b.cell(f"pd.{y}.rows"), b.cell(f"pd.{y}.defaults"), {"rate": [f"pd.{y}.defaults", f"pd.{y}.rows"]}] for y in years]})

    other = ["prepaid", "cured", "censored", "unresolved"]
    n = {o: (c, k) for o, c, k in q("select outcome, count(*), count(distinct loan_id) from mart_lgd_defaults group by 1")}
    for o in other:
        b.cell(f"out.{o}", *n.get(o, (0, 0)), per)
    b.rel("lgd.other.all", [f"out.{o}" for o in other])
    b.tables.append({"title": "LGD episodes by outcome", "columns": ["outcome", "episodes"],
                     "rows": [["liquidated", b.cell("lgd.liquidated.all")], *[[o, b.cell(f"out.{o}")] for o in other], ["all", b.cell("lgd.all.all")]]})

    zeros = {s: (c, k) for s, c, k in q("""select loss_status, count(*), count(distinct loan_id) from mart_lgd_defaults
        where outcome = 'liquidated' and reported_actual_loss = 0 and loss_status in ('true_zero', 'suspect_zero') group by 1""")}
    rest_loans = q("""select count(distinct loan_id) from mart_lgd_defaults where outcome = 'liquidated'
        and loss_status not in ('defect', 'not_applicable', 'true_zero', 'suspect_zero')""")[0][0]
    b.cell("zero.true", *zeros.get("true_zero", (0, 0)), per)
    b.cell("zero.suspect", *zeros.get("suspect_zero", (0, 0)), per)
    b.cell("zero.rest", b.values["lgd.liquidated.loss"] - b.values["zero.true"] - b.values["zero.suspect"], rest_loans, per)
    b.rel("lgd.liquidated.loss", ["zero.true", "zero.suspect", "zero.rest"])
    b.tables.append({"title": "Liquidated episodes with a reported loss of zero", "columns": ["loss status", "episodes"],
                     "rows": [["true_zero", b.cell("zero.true")], ["suspect_zero", b.cell("zero.suspect")]]})

    chains, chain_loans, in_mart, in_mart_loans = q("""select count(*), count(distinct m.loan_id), count(l.loan_id), count(distinct l.loan_id)
        from int_episode_merged m left join mart_lgd_defaults l using (loan_id, episode_id)
        where m.end_type = 'open' and m.n_episodes_merged > 1""")[0]
    b.cell("bug.chains", chains, chain_loans, per)
    b.cell("bug.in_mart", in_mart, in_mart_loans, per)
    b.tables.append({"title": "Merged episodes still open (the population of the open-episode bug)", "columns": ["where", "episodes"],
                     "rows": [["all default years", b.cell("bug.chains")], ["of which in mart_lgd_defaults", b.cell("bug.in_mart")]]})

    tol = config.load_params("real")["recon_tolerance_usd"]
    share = q(f"""select 100.0 * count(*) filter (where abs(recomputed_actual_loss - reported_actual_loss) <= {tol}) / count(*)
        from mart_lgd_defaults where outcome = 'liquidated' and reported_actual_loss <> 0 and loss_status not in ('defect', 'too_recent')""")[0][0]
    return {"recompute_within_tolerance_pct": share}


def reference_stats(vintages: list[int], results: Path) -> dict:
    """Totals of the episode check against the plain-Python implementation, read from the files `make checks` wrote."""
    files = [results / f"check_reference_{v}.json" for v in vintages]
    if missing := [f.name for f in files if not f.exists()]:
        raise SystemExit(f"missing {', '.join(missing)}: run `make checks` first")
    checks = [json.loads(f.read_text()) for f in files]
    return {k: sum(c[k] for c in checks) for k in ("episodes", "loans", "mismatches")}


def definitions() -> dict:
    """The definition parameters the public page states in words."""
    p = config.load_params("real")
    vints = config.vintages("real")
    return {"default_days": p["default_status_min"] * 30, "cure_months": p["cure_months"], "cure_months_modified": p["cure_months_modified"],
            "pd_horizon_months": p["horizon_months"], "min_cell": publish.MIN_CELL, "first_vintage": vints[0], "last_vintage": vints[-1]}


def public_cells(values: dict) -> tuple:
    """Cells a reader knows without this publication, so hiding them protects nothing: the sample size per vintage and no HARP loans
    before the programme (zero counts)."""
    return tuple(c for c, v in values.items()
                 if c.startswith("harp.") and (c.endswith(".loans") or (v == 0 and c.rsplit(".", 1)[1] in ("harp", "dti_missing_harp"))))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real", choices=config.PROFILES)
    a = ap.parse_args()
    p = config.paths(a.profile)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)

    def q(sql: str) -> list:
        return con.execute(sql).fetchall()

    b = Builder()
    for build_table in (harp_table, disaster_episode_table, lgd_table, censored_table):
        build_table(q, b)
    stats = pipeline_tables(q, b)
    disaster_pd_table(q, b)
    con.close()
    if a.profile == "real":
        stats |= {"reference": reference_stats(config.vintages("real"), config.ROOT / "data" / "results"), "definitions": definitions()}
    b.tables.sort(key=lambda t: next(i for i, start in enumerate(ORDER) if t['title'].startswith(start)))
    pub = {**publish.make(b.values, b.relations, b.tables, fixed=public_cells(b.values), loans=b.loans, per=b.per), "stats": stats}
    if problems := publish.check(pub):
        raise SystemExit("publication breaks the suppression rule: " + "; ".join(problems[:10]))
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(pub, indent=1) + "\n")
    MD_PATH.write_text(publish.render(pub))
    marks = [c["m"] for c in pub["cells"].values()]
    print(f"cells={len(marks)} primary(<30 loans)={marks.count('<30')} complementary(s)={marks.count('s')}")


if __name__ == "__main__":
    main()
