"""Aggregate-only report for one real vintage (cells with 1..29 loans are suppressed). Never prints a loan-level row."""
from __future__ import annotations

import json
import sys

from crl import config

MIN = 30
COMPONENTS = ["zb_removal_upb", "net_sales_proceeds", "delinquent_accrued_interest", "total_expenses", "legal_costs",
              "maintenance_costs", "taxes_insurance", "misc_expenses", "mi_recoveries", "non_mi_recoveries", "cramdown_costs",
              "reported_actual_loss"]


def sup(n):
    return "<30" if n is not None and 0 < n < MIN else ("NA" if n is None else str(n))


def table(title, header, rows):
    print(f"\n### {title}")
    print(" | ".join(header))
    for r in rows:
        print(" | ".join(str(x) for x in r))


def main(vintage: int) -> dict:
    p = config.paths("real")
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)
    q = lambda s: con.execute(s).fetchall()  # noqa: E731
    out: dict = {"vintage": vintage}
    log = json.loads((p["parquet"] / f"ingest_log_{vintage}.json").read_text())

    print(f"## a. rows ingested, vintage {vintage}")
    print(f"origination rows={log['orig']['rows']} (expected 50000), columns={log['orig']['fields']} (expected 31)")
    print(f"performance rows={log['perf']['rows']} (expected 3206738), columns={log['perf']['fields']} (expected 35)")

    print("\n## c. cast failures, missing codes, RA / XX, gaps")
    print(f"cast failures at ingest: orig={log['orig']['cast_failures'] or 0}, perf={log['perf']['cast_failures'] or 0}")
    table("missing-value codes converted to NULL (loans)", ["field", "loans", "missing_code"],
          [(f, n, sup(m)) for f, n, m in q(f"select field, n_loans, n_missing_code from qa_missing_codes where vintage = {vintage} order by 1")])
    table("status RA / XX", ["status", "months", "loans"],
          [(s, sup(m), sup(n)) for s, m, n in q("select status, count(*), count(distinct loan_id) from stg_perf where status in ('RA','XX') group by 1 order by 1")])
    g = q("with l as (select loan_id, max(period_idx) - min(period_idx) + 1 - count(*) as miss from int_loan_months group by 1) "
          "select count(*), sum((miss > 0)::int), sum(miss) from l")[0]
    print(f"missing-month gaps: loans={g[0]}, loans with at least one gap={sup(g[1])}, total missing months={sup(g[2])}")
    zbm = q("select count(*), sum((zb_date is distinct from period)::int) from stg_perf where zb_code is not null")[0]
    print(f"zero balance rows={zbm[0]}, zb_date <> period rows={sup(zbm[1])}")
    sg = q("select sum((mi_recoveries>0)::int), sum((non_mi_recoveries>0)::int), sum((net_sales_proceeds>0)::int), "
           "sum((total_expenses<0 or legal_costs<0 or maintenance_costs<0 or taxes_insurance<0 or misc_expenses<0)::int) from mart_lgd_defaults")[0]
    print(f"loss_signs warning, episodes with: mi_recoveries>0 {sup(sg[0])}, non_mi_recoveries>0 {sup(sg[1])}, "
          f"net_sales_proceeds>0 {sup(sg[2])}, any expense<0 {sup(sg[3])}")

    table("d. PD reconciliation (loan-quarters)", ["outcome", "n"], q("select outcome, n from pd_panel_reconciliation order by n desc"))
    tot = q("select sum(n), sum(case when outcome='kept' then n else 0 end) from pd_panel_reconciliation")[0]
    print(f"candidates={tot[0]}, kept={tot[1]}, excluded={tot[0] - tot[1]}, rows in mart_pd_panel={q('select count(*) from mart_pd_panel')[0][0]}")

    table("e. default_12m by observation year (kept rows)", ["year", "rows", "defaults", "rate_%"],
          [(y, n, d, f"{100.0 * d / n:.3f}") if n >= MIN else (y, "<30", "<30", "NA")
           for y, n, d in q("select year(obs_date), count(*), sum(default_12m) from mart_pd_panel group by 1 order by 1")])

    table("f. default episodes (int_default_episodes) by end type", ["end_type", "episodes"],
          [(t, sup(n)) for t, n in q("select end_type, count(*) from int_default_episodes group by 1 order by 1")])
    table("f. LGD episodes by outcome", ["outcome", "episodes"], [(o, sup(n)) for o, n in q("select outcome, count(*) from mart_lgd_defaults group by 1 order by 2 desc")])
    table("f. LGD outcome x loss_status", ["outcome", "loss_status", "episodes"],
          [(o, s, sup(n)) for o, s, n in q("select outcome, loss_status, count(*) from mart_lgd_defaults group by 1,2 order by 1,2")])
    table("f. LGD episodes by default year", ["year", "episodes"], [(y, sup(n)) for y, n in q("select year(default_date), count(*) from mart_lgd_defaults group by 1 order by 1")])

    print("\n## g. liquidated episodes by zero balance code: count of null / zero / negative / positive")
    codes = [c for (c,) in q("select distinct end_zb_code from mart_lgd_defaults where outcome='liquidated' order by 1")]
    for c in codes:
        n = q(f"select count(*) from mart_lgd_defaults where outcome='liquidated' and end_zb_code='{c}'")[0][0]
        if n < MIN:
            print(f"zero balance code {c}: <30 episodes, suppressed")
            continue
        rows = []
        for comp in COMPONENTS:
            r = q(f"select sum(({comp} is null)::int), sum(({comp} = 0)::int), sum(({comp} < 0)::int), sum(({comp} > 0)::int) "
                  f"from mart_lgd_defaults where outcome='liquidated' and end_zb_code='{c}'")[0]
            rows.append((comp, *[sup(int(x or 0)) if x else 0 for x in r]))
        table(f"zero balance code {c} (episodes={n})", ["component", "null", "zero", "negative", "positive"], rows)

    print("\n## h. recomputed vs reported actual loss")
    pop = ("outcome='liquidated' and reported_actual_loss is not null and reported_actual_loss <> 0 "
           "and loss_status not in ('defect','too_recent')")
    n, ok = q(f"select count(*), sum((abs(recomputed_actual_loss - reported_actual_loss) <= 1)::int) from mart_lgd_defaults where {pop}")[0]
    print(f"share population (liquidated, reported non-null and non-zero, excl. defect/too_recent): n={n}, within $1={ok}, share={ok / n:.6f}")
    alt = q(f"select sum((abs((recomputed_actual_loss - 2*coalesce(delinquent_accrued_interest,0)) - reported_actual_loss) <= 1)::int) from mart_lgd_defaults where {pop}")[0][0]
    print(f"diagnostic only: within $1 if delinquent accrued interest entered with the opposite sign: {alt} of {n}")
    z = q("select count(*), sum((abs(recomputed_actual_loss) > 1)::int) from mart_lgd_defaults where outcome='liquidated' and reported_actual_loss = 0 "
          "and loss_status not in ('defect','too_recent')")[0]
    print(f"reported zeros (liquidated, excl. defect/too_recent): {sup(z[0])}; of which recomputed more than $1 from 0: {sup(z[1])}")
    print("liquidated episodes with reported loss null, by loss_status: " + str(
        [(s, sup(c)) for s, c in q("select loss_status, count(*) from mart_lgd_defaults where outcome='liquidated' and reported_actual_loss is null group by 1 order by 1")]))

    table("i. median of reported loss / zero balance removal UPB, by zero balance code",
          ["zb_code", "episodes", "median", "p25", "p75"],
          [(c, n, f"{m:.4f}", f"{a:.4f}", f"{b:.4f}") for c, n, m, a, b in q(
              "select end_zb_code, count(*), median(reported_actual_loss / zb_removal_upb), quantile_cont(reported_actual_loss / zb_removal_upb, 0.25), "
              "quantile_cont(reported_actual_loss / zb_removal_upb, 0.75) from mart_lgd_defaults where outcome='liquidated' and reported_actual_loss is not null "
              "and zb_removal_upb > 0 group by 1 having count(*) >= 30 order by 1")])

    table("j. sign of delinquent accrued interest, by zero balance code", ["zb_code", "episodes", "null", "zero", "negative", "positive"],
          [(c, n, sup(a), sup(b), sup(d), sup(e)) for c, n, a, b, d, e in q(
              "select end_zb_code, count(*), sum((delinquent_accrued_interest is null)::int), sum((delinquent_accrued_interest = 0)::int), "
              "sum((delinquent_accrued_interest < 0)::int), sum((delinquent_accrued_interest > 0)::int) from mart_lgd_defaults "
              "where outcome='liquidated' group by 1 having count(*) >= 30 order by 1")])
    con.close()
    return out


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2006)
