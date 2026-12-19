"""Pooled aggregate report over every ingested real vintage. Aggregates only; cells with 1..29 loans are suppressed."""
from __future__ import annotations

import json

from crl import config

MIN = 30


def sup(n):
    return "NA" if n is None else ("<30" if 0 < n < MIN else str(n))


def table(title, header, rows):
    print(f"\n### {title}")
    print(" | ".join(header))
    for r in rows:
        print(" | ".join(str(x) for x in r))


def main() -> None:
    p = config.paths("real")
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    timings = json.loads((config.ROOT / "data" / "timings.json").read_text())
    vints = sorted(int(v) for (v,) in q("select distinct vintage from mart_pd_panel"))

    rows = []
    for v in vints:
        lg = json.loads((p["parquet"] / f"ingest_log_{v}.json").read_text())
        t = timings.get(str(v), {})
        rows.append((v, lg["orig"]["rows"], lg["perf"]["rows"], f"{lg['orig']['fields']}/{lg['perf']['fields']}",
                     sum(lg["orig"]["cast_failures"].values()) + sum(lg["perf"]["cast_failures"].values()),
                     t.get("ingest", {}).get("seconds"), t.get("dbt", {}).get("seconds"),
                     max(t.get("ingest", {}).get("peak_rss_mb", 0), t.get("dbt", {}).get("peak_rss_mb", 0)),
                     t.get("dbt", {}).get("min_mem_available_mb", "NA"), t.get("dbt", {}).get("swap_growth_mb", "NA")))
    table("a. per vintage: ingest and dbt", ["vintage", "orig rows", "perf rows", "cols orig/perf", "cast failures", "ingest s", "dbt s",
                                              "peak RSS MB", "min avail MB (dbt)", "swap growth MB (dbt)"], rows)
    print("(2006 timings: dbt step was `run` of all models; later vintages `run --select +marts`)")

    outcomes = ["kept", "in_open_default_episode", "terminated_at_t", "censored_code_16", "censored_code_96", "censored_record_stops", "no_record_at_t"]
    rec = {(v, o): n for v, o, n in q("select vintage, outcome, n from pd_panel_reconciliation")}
    rows = []
    for v in vints:
        cand = sum(rec.get((v, o), 0) for o in outcomes)
        rows.append((v, cand, *[rec.get((v, o), 0) for o in outcomes]))
    cand = sum(r[1] for r in rows)
    rows.append(("total", cand, *[sum(r[2 + i] for r in rows if r[0] != "total") for i in range(len(outcomes))]))
    table("b. PD reconciliation per vintage (loan-quarters): candidates = kept + excluded", ["vintage", "candidates", *outcomes], [(r[0], *[sup(x) for x in r[1:]]) for r in rows])
    print("mart_pd_panel rows = kept: " + str(q("select count(*) from mart_pd_panel")[0][0]))

    rows = []
    for v in vints:
        c = q(f"select count(*) from mart_pd_panel where vintage={v}")[0][0]
        k16, k96 = rec.get((v, "censored_code_16"), 0), rec.get((v, "censored_code_96"), 0)
        cand_v = sum(rec.get((v, o), 0) for o in outcomes)
        rows.append((v, k16, k96, f"{100.0 * (k16 + k96) / cand_v:.3f}", c))
    k16t, k96t = sum(r[1] for r in rows), sum(r[2] for r in rows)
    rows.append(("total", k16t, k96t, f"{100.0 * (k16t + k96t) / cand:.3f}", ""))
    table("code 16 and 96 excluded loan-quarters by vintage", ["vintage", "code 16", "code 96", "% of candidates (16+96)", "kept rows"],
          [(r[0], sup(r[1]), sup(r[2]), r[3], r[4]) for r in rows])

    table("c. default_12m by observation year, pooled", ["year", "rows", "defaults", "rate_%"],
          [(y, n, d, f"{100.0 * d / n:.3f}") for y, n, d in q("select year(obs_date), count(*), sum(default_12m) from mart_pd_panel group by 1 order by 1")])
    table("c. default_12m by observation year, split by previously_defaulted", ["year", "previously_defaulted", "rows", "defaults", "rate_%"],
          [(y, pd_, sup(n), sup(d), f"{100.0 * d / n:.3f}" if n >= MIN and d >= MIN else "NA")
           for y, pd_, n, d in [(a, b, c, d) for a, b, c, d in q(
               "select year(obs_date), previously_defaulted, count(*), sum(default_12m) from mart_pd_panel group by 1,2 order by 1,2")]])

    bal = q("with f as (select l.vintage, l.upb, l.zb_code, l.period_idx - o.first_pay_idx as m from int_loan_months l join stg_orig o using (loan_id)) "
            "select vintage, count(*), sum((upb = 0 and zb_code is null)::int), sum((upb is null)::int) from f where m between 0 and 12 group by 1 order by 1")
    table("d. balance check, months 0-12 after first payment (UPB is rounded to $1,000 up to month 5, not masked): rows with balance 0 and no zero balance code, null balance",
          ["vintage", "rows", "balance=0 and no zb code", "balance null"], [(v, n, sup(z), sup(nu)) for v, n, z, nu in bal])
    miss = {}
    for v, f, n, m in q("select vintage, field, n_loans, n_missing_code from qa_missing_codes order by 1,2"):
        miss.setdefault(f, {})[v] = (n, m)
    table("d. missing-value codes per vintage (loans; <30 suppressed)", ["field", *map(str, vints)],
          [(f, *[sup(miss[f].get(v, (0, None))[1]) for v in vints]) for f in sorted(miss)])
    status = {}
    for v, s, n in q("select vintage, status, count(*) from stg_perf where status in ('RA','XX') group by 1,2"):
        status.setdefault(s, {})[v] = n
    table("d. RA / XX loan-months per vintage", ["status", *map(str, vints)], [(s, *[sup(status[s].get(v, 0)) for v in vints]) for s in sorted(status)])
    gaps = {v: (g, m) for v, g, m in q("with l as (select vintage, loan_id, max(period_idx)-min(period_idx)+1-count(*) as miss from int_loan_months group by 1,2) "
                                       "select vintage, sum((miss>0)::int), sum(miss) from l group by 1")}
    table("d. missing-month gaps per vintage", ["vintage", "loans with a gap", "missing months"], [(v, sup(gaps[v][0]), sup(gaps[v][1])) for v in sorted(gaps)])

    table("e. LGD outcome x loss_status, pooled", ["outcome", "loss_status", "episodes"],
          [(o, s, sup(n)) for o, s, n in q("select outcome, loss_status, count(*) from mart_lgd_defaults group by 1,2 order by 1,2")])
    table("e. LGD episodes by default year (pooled)", ["year", "episodes"], [(y, sup(n)) for y, n in q("select year(default_date), count(*) from mart_lgd_defaults group by 1 order by 1")])
    pop = ("outcome='liquidated' and reported_actual_loss is not null and reported_actual_loss <> 0 and loss_status not in ('defect','too_recent')")
    n, ok = q(f"select count(*), sum((abs(recomputed_actual_loss - reported_actual_loss) <= 1)::int) from mart_lgd_defaults where {pop}")[0]
    print(f"\ne. recompute share within $1: {ok} of {n} = {ok / n:.6f} (population: liquidated, reported loss non-null and non-zero, excl. defect/too_recent)")
    z = q("select count(*), sum((abs(recomputed_actual_loss) > 1)::int) from mart_lgd_defaults where outcome='liquidated' and reported_actual_loss = 0 "
          "and loss_status not in ('defect','too_recent')")[0]
    print(f"e. reported zeros: {sup(z[0])}; of which recomputed more than $1 from 0: {sup(z[1])}")
    table("e. negative reported losses (gains), liquidated episodes, by zero balance code", ["zb_code", "liquidated", "reported < 0"],
          [(c, n, sup(g)) for c, n, g in q("select end_zb_code, count(*), sum((reported_actual_loss < 0)::int) from mart_lgd_defaults "
                                           "where outcome='liquidated' group by 1 order by 1")])
    print("e. negative reported losses, total: " + sup(q("select sum((reported_actual_loss < 0)::int) from mart_lgd_defaults where outcome='liquidated'")[0][0]))
    table("e. MI / non-MI recoveries NULL (treated as 0 in the recompute), liquidated excl. defect/too_recent, by zero balance code",
          ["zb_code", "episodes", "mi_recoveries NULL", "non_mi_recoveries NULL", "both NULL"],
          [(c, n, sup(a), sup(b), sup(d)) for c, n, a, b, d in q(
              "select end_zb_code, count(*), sum((mi_recoveries is null)::int), sum((non_mi_recoveries is null)::int), "
              "sum((mi_recoveries is null and non_mi_recoveries is null)::int) from mart_lgd_defaults "
              "where outcome='liquidated' and loss_status not in ('defect','too_recent') group by 1 order by 1")])

    cols = ["zb_removal_upb", "net_sales_proceeds", "delinquent_accrued_interest", "total_expenses", "reported_actual_loss"]
    cond = " or ".join(f"{c} is null" for c in cols)
    pat = q("select end_zb_code, loss_status, " + ", ".join(f"sum(({c} is null)::int)" for c in cols) + f", count(*) from mart_lgd_defaults "
            f"where outcome='liquidated' and loss_status not in ('defect','too_recent') and ({cond}) group by 1,2 order by 1,2")
    if pat:
        table("f. liquidated, not defect/too_recent, with a NULL required component: PATTERN (stop)", ["zb_code", "loss_status", *cols, "episodes"],
              [(a, b, *[sup(x) for x in rest[:-1]], sup(rest[-1])) for a, b, *rest in pat])
    else:
        print("\nf. liquidated episodes with a NULL required component that are not defect or too_recent: none")
    table("f. NULL counts by component, pooled, liquidated excl. defect/too_recent",
          ["component", "null"], [(c, sup(q(f"select sum(({c} is null)::int) from mart_lgd_defaults where outcome='liquidated' and loss_status not in ('defect','too_recent')")[0][0]))
                                  for c in cols + ["mi_recoveries", "non_mi_recoveries", "legal_costs", "maintenance_costs", "taxes_insurance", "misc_expenses"]])

    table("h. final mart row counts", ["model", "rows"], [(m, q(f"select count(*) from {m}")[0][0]) for m in
                                                          ["mart_pd_panel", "mart_lgd_defaults", "pd_panel_reconciliation", "int_default_episodes"]])
    table("h. rows by vintage", ["vintage", "mart_pd_panel", "mart_lgd_defaults", "int_default_episodes"],
          [(v, q(f"select count(*) from mart_pd_panel where vintage={v}")[0][0], q(f"select count(*) from mart_lgd_defaults where vintage={v}")[0][0],
            q(f"select count(*) from int_default_episodes where vintage={v}")[0][0]) for v in vints])
    con.close()


if __name__ == "__main__":
    main()
