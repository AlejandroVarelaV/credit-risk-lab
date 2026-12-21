"""Stop point 2 evidence on real data: counts only (groups under 30 loans are shown as <30). Run through crl.memwatch."""
from __future__ import annotations

import argparse
from datetime import date

from crl import config
from crl.pd import splits


def counts(profile: str) -> None:
    p = config.load_params(profile)["pd"]
    con = splits.connect_rows(profile)
    c = lambda n, k: "<30" if k < 30 else f"{n:,}"  # noqa: E731
    print("== split totals (split, first obs, last obs, rows, loans, defaults, disaster defaults)")
    for s, a, b, n, k, d, dis in splits.split_totals(con):
        print(f"{s:12s} {a} {b} rows={n:,} loans={k:,} defaults={d:,} disaster_defaults={dis:,}")
    print("loans on both sides of the in-time split:", splits.loans_on_both_sides(con), "| holdout loans:", f"{splits.holdout_loan_count(con):,}")
    first = lambda s: date.fromisoformat(s)  # noqa: E731
    print("gap months dev_last -> oot_first:", splits.months_between(first(p["dev_last_obs"]), first(p["oot_first_obs"])),
          "ok:", splits.gap_ok(first(p["dev_last_obs"]), first(p["oot_first_obs"]), p["min_gap_months"]))
    print("== per split and observation year (rows, loans, defaults, default rate, disaster defaults)")
    for s, y, n, k, d, dl, dis in splits.split_summary(con):
        print(f"{s:12s} {y} rows={c(n, k)} loans={c(k, k)} defaults={c(d, dl) if d else 0} "
              f"rate={100 * d / n:.2f}% disaster={dis if dl >= 30 else '<30'}")
    rows = con.execute("select obs_year, count(*), sum(default_12m) from r where split like 'dev%' group by 1 order by 1").fetchall()
    rates = [d / n for _, n, d in rows]
    print("annual dev default rates %:", {y: round(100 * r, 3) for (y, _, _), r in zip(rows, rates, strict=True)})
    print(f"long-run target (mean of annual rates) = {sum(rates) / len(rates):.5f}; pooled = {sum(d for *_, d in rows) / sum(n for _, n, _ in rows):.5f}")
    print("non-December rows:", con.execute("select count(*) from r where month(obs_date) <> 12").fetchone()[0],
          "| duplicate loan-year:", con.execute("select count(*) from (select 1 from r group by loan_id, obs_year having count(*) > 1)").fetchone()[0])




def bins_report(profile: str) -> None:
    import json

    import numpy as np
    import pandas as pd

    from crl.pd import binning, psi
    from crl.pd.extract import out_path
    from crl.pd.run_binning import load_split

    p = config.load_params(profile)["pd"]
    specs = json.loads((out_path(profile).parent / "bins.json").read_text())
    df = load_split(profile)
    y = df["default_12m"].to_numpy()
    tot = len(df)
    disc = set(p["discrete_behavioural"])
    print(f"== training rows {tot:,}, defaults {int(y.sum()):,} ({100 * y.mean():.2f}%)")
    print(f"== IV table. DROP iv<{p['iv_drop_below']}, FLAG iv>{p['iv_flag_above']}. checks: monotone (declared direction), WoE sign, "
          f"bin size (continuous: >=5% rows; discrete: >=100 defaults and >=100 non-defaults)")
    order = sorted(specs, key=lambda v: -specs[v]["iv"])
    fails = []
    for v in order:
        s = specs[v]
        st = "DROP" if s["iv"] < p["iv_drop_below"] else ("FLAG>0.5" if s["iv"] > p["iv_flag_above"] else "keep")
        mono = {None: "-", True: "ok", False: "FAILED"}[s["monotone_ok"]]
        woe = {None: "-", True: "ok", False: "FAILED"}[s["woe_ok"]]
        if v in disc:
            size_ok = s["min_bin_defaults"] >= p["discrete_min_defaults"] and s["min_bin_nondefaults"] >= p["discrete_min_nondefaults"]
            size = f"min defaults {s['min_bin_defaults']:,}, min non-defaults {s['min_bin_nondefaults']:,}"
            size_ok = size_ok or len(s["bins"]) == 1
        else:
            size_ok = s["min_bin_share"] >= p["min_bin_share"] - 1e-9
            size = f"min bin {100 * s['min_bin_share']:.2f}% of rows"
        if mono == "FAILED" or woe == "FAILED" or not size_ok:
            fails.append(v)
        miss = "; ".join(f"{m['name']}: {m['n_raw']:,} rows, {m['bad_raw']:,} defaults" + (f" -> merged into bin {m['merged_into']}" if m["merged_into"] is not None else "")  # noqa: E501
                         for m in s["missing"] if m["n_raw"])
        print(f"{v:28s} iv={s['iv']:.4f} bins={len(s['bins'])} dir={s['monotone']:+d} monotone={mono} woe_sign={woe} size_ok={size_ok} ({size}) {st}"
              f"{'  | ' + miss if miss else ''}{'  NOTE: ' + s['note'] if s['note'] else ''}")
    print("== RULE FAILURES (monotone, WoE sign, bin size):", fails or "none")

    def show(v):
        s = specs[v]
        print(f"-- {v} (iv {s['iv']:.4f}, direction {s['monotone']:+d})   bin | rows | share | defaults | rate | WoE")
        for i, b in enumerate(s["bins"]):
            d = "<30" if b["bad"] < 30 or b["n"] < 30 else f"{b['bad']:,}"
            print(f"   {binning.label(s, i):38s} {b['n']:>9,} {100 * b['n'] / tot:5.1f}% {d:>7} {100 * b['bad'] / b['n']:6.2f}% {b['woe']:+.3f}")
        for m in s["missing"]:
            if m["merged_into"] is None and m["n"]:
                d = "<30" if m["bad"] < 30 else f"{m['bad']:,}"
                print(f"   {'(' + m['name'] + ')':38s} {m['n']:>9,} {100 * m['n'] / tot:5.1f}% {d:>7} {100 * m['bad'] / m['n']:6.2f}% {m['woe']:+.3f}")
            elif m["merged_into"] is not None and m["n_raw"]:
                print(f"   ({m['name']}: {m['n_raw']:,} rows, {m['bad_raw']} defaults, merged into the bin above with index {m['merged_into']})")

    print("== bins of the changed variables")
    for v in ["current_status", "n_30plus_12m", "worst_status_12m", "previously_defaulted", "modified_flag", "dti", "orig_spread"]:
        show(v)

    keep = {v: specs[v] for v in specs if specs[v]["iv"] >= p["iv_drop_below"]}
    W = binning.woe_matrix(keep, df, p["dti_missing_split"])
    kept, pairs = binning.correlation_screen(keep, W, p["corr_max"])
    print(f"== correlation screen on {len(keep)} variables with IV>={p['iv_drop_below']}: pairs with |corr|>{p['corr_max']}")
    for r in pairs:
        print(f"   {r['a']} (iv {r['iv_a']:.3f}) ~ {r['b']} (iv {r['iv_b']:.3f}): |corr|={r['corr']:.3f}")
    print("   kept after screen:", kept)
    print("   dropped by screen:", [v for v in keep if v not in kept])
    cm = W[kept].corr().abs().to_numpy()
    print(f"   largest |corr| among kept: {np.max(cm - np.eye(len(kept))):.3f}")

    print("== PSI of orig_rate vs orig_spread by observation year (reference: all dev_train rows; deciles of the reference; bands <0.1 stable, 0.1-0.25 moderate, >0.25 large)")  # noqa: E501
    cols = ["orig_rate", "orig_spread", "obs_year"]
    allrows = pd.concat([df[cols].assign(split="dev"), load_split(profile, "dev_holdout", cols).assign(split="dev"),
                         load_split(profile, "oot", cols).assign(split="oot")])
    for v in ("orig_rate", "orig_spread"):
        spec = psi.reference_bins(df[v])
        out = []
        for yr, g in allrows.groupby("obs_year"):
            val = psi.psi_value(spec, df[v], g[v])
            out.append(f"{yr}: {val:.3f}")
        print(f"   {v:12s} " + "  ".join(out))
    for v in ("orig_rate", "orig_spread"):
        g = allrows.groupby("obs_year")[v].agg(["mean", "std"])
        print(f"   {v} mean by year: " + "  ".join(f"{yr}: {r['mean']:.2f}" for yr, r in g.iterrows()))
    del allrows

    print("== null share per candidate:", {k: float(v) for k, v in df[p["candidates"]].isna().mean().round(4).items() if v > 0})
    h = df["harp_indicator"]
    miss = df["dti"].isna().to_numpy()
    harp = (h == "Y").to_numpy()
    print(f"== DTI missing: HARP {int((miss & harp).sum()):,} rows ({100 * y[miss & harp].mean():.2f}% default), other {int((miss & ~harp).sum()):,} rows ({100 * y[miss & ~harp].mean():.2f}%)")  # noqa: E501


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("part", choices=["counts", "bins"])
    ap.add_argument("--profile", default="real")
    a = ap.parse_args()
    {"counts": counts, "bins": bins_report}[a.part](a.profile)
