"""Stop 1: stage the portfolio at both reporting dates, reconcile stage 3 with the open episodes, and publish the counts.

  python -m crl.memwatch ecl_stage -- python -m crl.ecl.stage1 --profile real

Loan-level output (git-ignored): data/ecl/staged.parquet. Published (suppressed with the joint solver): reports/json/ecl_portfolio.json.
Every count is a named cell; every total is a declared relation; dollar amounts follow the count of their cell.
"""
from __future__ import annotations

import argparse
import json
from itertools import combinations

import numpy as np
import pandas as pd

from crl import config, publish
from crl.ecl import pd_score, staging
from crl.ecl.portfolio import as_results, ecl_dir, json_dir

SUBSETS = ["".join(c) for n in (1, 2, 3) for c in combinations("DSP", n)]       # D S P DS DP SP DSP
ID_COLS = ["loan_id", "t_idx", "report_date"]


def read_pf(profile: str) -> pd.DataFrame:
    return pd.read_parquet(ecl_dir(profile) / "mart_ecl_portfolio.parquet")


def stage_all(profile: str) -> pd.DataFrame:
    """One row per loan and reporting date (terminated loans left out), with the PDs, the trigger flags and the stage."""
    params = config.load_params(profile)
    p = params["ecl"]
    specs, sc, pdp = pd_score.load_model(profile)
    pf = read_pf(profile)
    pf = pf[pf["exclusion_reason_t"].ne("terminated_at_t")].reset_index(drop=True)
    first = pd.read_parquet(ecl_dir(profile) / "mart_ecl_first_dec.parquet").reset_index(drop=True)
    for name, frame in (("portfolio", pf), ("first December", first)):
        for c in pdp.get("collapse_categories", {}):
            for target, members in pdp["collapse_categories"][c].items():
                frame[c] = frame[c].where(~frame[c].isin(members), target)
        for c in ("purpose", "occupancy", "property_type", "channel", "state", "harp_indicator"):
            if c in frame:
                frame[c] = frame[c].astype("category")
        print(f"{name}: {len(frame):,} rows")
    pf["z_now"], pf["pd_now"] = pd_score.score(pf, specs, sc, pdp)
    first["z_first"], first["pd_first"] = pd_score.score(first, specs, sc, pdp)
    first = first.rename(columns={"t_idx": "first_dec_idx"})[["loan_id", "first_dec_idx", "z_first", "pd_first"]]
    if first["loan_id"].duplicated().any():
        raise ValueError("a loan has two first-December rows")
    df = pf.merge(first, on="loan_id", how="left", validate="many_to_one")
    if df["first_dec_idx"].isna().any():
        raise ValueError(f"{int(df['first_dec_idx'].isna().sum())} portfolio rows have no first-December snapshot")
    flags = staging.stage(df, p)
    df = pd.concat([df, flags], axis=1)
    df["trigger_set"] = staging.trigger_set(df)
    return df


def term_and_rate(df: pd.DataFrame, p: dict) -> dict:
    """Remaining months to legal maturity against orig_term - age, and current rate against original rate. Statistics only."""
    computed = df["orig_term"] - df["months_since_first_payment"]
    rem = df["remaining_months"]
    both = rem.notna() & computed.notna()
    diff = (rem - computed)[both]
    differ = diff != 0
    mode = float(diff.mode().iloc[0]) if len(diff) else 0.0         # a constant offset of the file's convention (age counted from the first payment)
    beyond = diff[diff != mode] - mode                              # loans that differ from the computed term by more than that convention
    rd = (df["current_rate"] - df["orig_rate_check"])
    rate_both = df["current_rate"].notna() & df["orig_rate_check"].notna()
    rdiff = rd[rate_both & (rd.abs() > 1e-9)]
    q = lambda s, qq: float(np.quantile(s, qq)) if len(s) >= publish.MIN_CELL else None      # noqa: E731
    return {
        "loans": len(df), "rem_null": int(rem.isna().sum()), "rem_le0": int((rem <= 0).sum()), "rem_differ": int(differ.sum()),
        "rem_diff_signed_median": q(diff[differ], 0.5), "rem_abs_diff_median": q(diff[differ].abs(), 0.5),
        "rem_abs_diff_p90": q(diff[differ].abs(), 0.9),
        "rem_convention_offset": mode, "rem_beyond_offset": int(len(beyond)), "rem_beyond_signed_median": q(beyond, 0.5),
        "rem_beyond_abs_median": q(beyond.abs(), 0.5), "rem_beyond_abs_p90": q(beyond.abs(), 0.9),
        "rem_beyond_longer": int((beyond > 0).sum()), "rem_beyond_shorter": int((beyond < 0).sum()),
        "rem_longer_than_computed": int((diff[differ] > 0).sum()), "rem_shorter_than_computed": int((diff[differ] < 0).sum()),
        "rate_null": int(df["current_rate"].isna().sum()), "rate_differ": int(len(rdiff)),
        "rate_diff_pp_median": q(rdiff, 0.5), "rate_abs_diff_pp_median": q(rdiff.abs(), 0.5), "rate_abs_diff_pp_p90": q(rdiff.abs(), 0.9),
        "rate_lower": int((rdiff < 0).sum()), "rate_higher": int((rdiff > 0).sum()),
        "min_remaining_applied": int(((rem.isna()) | (rem < p["min_remaining_months"])).sum()),
    }


def reconcile(profile: str, t_idx: int) -> dict:
    """Independent counts from the stored episodes and loan months (not from the mart)."""
    pth = config.paths(profile)
    con = config.connect(pth["db"], pth["tmp"] / "duck", read_only=True)
    q = f"""
    with m as (select * from int_loan_months where period_idx = {t_idx}),
    o as (select distinct e.loan_id from int_default_episodes e where e.start_idx <= {t_idx} and (e.end_idx is null or e.end_idx > {t_idx}))
    select count(*) as records,
           count(*) filter (where m.zb_code is not null) as terminated,
           count(*) filter (where m.zb_code is null and o.loan_id is not null) as open_alive,
           count(*) filter (where m.zb_code is not null and o.loan_id is not null) as open_terminated,
           count(*) filter (where m.zb_code is null and m.status_rank >= 3 and o.loan_id is null) as default_status_not_open,
           count(*) filter (where m.zb_code is null and m.status = 'RA') as ra,
           coalesce(sum(m.upb) filter (where m.zb_code is null and m.status = 'RA'), 0) as ra_ead
    from m left join o using (loan_id)"""
    out = dict(zip(["records", "terminated", "open_alive", "open_terminated", "default_status_not_open", "ra", "ra_ead"],
                   con.execute(q).fetchone(), strict=True))
    con.close()
    return {k: round(float(v), 2) if k == "ra_ead" else int(v) for k, v in out.items()}


def build(profile: str) -> dict:
    params = config.load_params(profile)
    p = params["ecl"]
    df = stage_all(profile)
    dates = {"2018": config.ym_to_idx(p["report_date"]), "2017": config.ym_to_idx(p["prior_report_date"])}
    values, ead, stats, relations = {}, {}, {}, []
    rec_all = {}
    for y, t in dates.items():
        d = df[df["t_idx"] == t]
        rec = reconcile(profile, t)
        rec_all[y] = rec
        values[f"pf.{y}.records"], values[f"pf.{y}.terminated"], values[f"pf.{y}.n"] = rec["records"], rec["terminated"], len(d)
        relations.append([f"pf.{y}.records", [f"pf.{y}.terminated", f"pf.{y}.n"]])
        for s in (1, 2, 3):
            g = d[d["stage"] == s]
            values[f"st.{y}.{s}.n"], ead[f"st.{y}.{s}.n"] = len(g), float(g["ead"].sum())
        relations.append([f"pf.{y}.n", [f"st.{y}.{s}.n" for s in (1, 2, 3)]])
        ead[f"pf.{y}.n"] = float(d["ead"].sum())
        g2 = d[d["stage"] == 2]
        for sub in SUBSETS:
            values[f"tr.{y}.{sub}"] = int((g2["trigger_set"] == sub).sum())
        relations.append([f"st.{y}.2.n", [f"tr.{y}.{sub}" for sub in SUBSETS]])
        for letter in "DSP":
            values[f"tr.{y}.any_{letter}"] = int(sum(values[f"tr.{y}.{s}"] for s in SUBSETS if letter in s))
            relations.append([f"tr.{y}.any_{letter}", [f"tr.{y}.{s}" for s in SUBSETS if letter in s]])
        values[f"sicr_na.{y}"] = int((~d["sicr_applicable"]).sum())
        values[f"sicr_na_stage12.{y}"] = int((~d["sicr_applicable"] & (d["stage"] < 3)).sum())
        values[f"ra.{y}"], ead[f"ra.{y}"] = rec["ra"], rec["ra_ead"]
        values[f"ra_in_pf.{y}"] = int((d["status"] == "RA").sum())
        values[f"recon.{y}.open_alive"] = rec["open_alive"]
        values[f"recon.{y}.open_terminated"] = rec["open_terminated"]
        values[f"recon.{y}.default_status_not_open"] = rec["default_status_not_open"]
        values[f"zero_ead.{y}"] = int((d["ead"].fillna(0) <= 0).sum())
        stats[y] = term_and_rate(d, p)
        for k in ("rem_null", "rem_le0", "rem_differ", "rem_beyond_offset", "rem_beyond_longer", "rem_beyond_shorter",
                  "rem_longer_than_computed", "rem_shorter_than_computed", "rate_null", "rate_differ",
                  "rate_lower", "rate_higher", "min_remaining_applied"):
            values[f"tm.{y}.{k}"] = stats[y].pop(k)
        relations.append([f"tm.{y}.rem_differ", [f"tm.{y}.rem_longer_than_computed", f"tm.{y}.rem_shorter_than_computed"]])
        relations.append([f"tm.{y}.rem_beyond_offset", [f"tm.{y}.rem_beyond_longer", f"tm.{y}.rem_beyond_shorter"]])
        relations.append([f"tm.{y}.rate_differ", [f"tm.{y}.rate_lower", f"tm.{y}.rate_higher"]])
        values[f"tm.{y}.loans"] = stats[y].pop("loans")
        for s in (1, 2, 3):                                  # mean probabilities by stage: only for stages with >= 30 loans
            g = d[d["stage"] == s]
            stats[y][f"mean_pd_stage{s}"] = float(g["pd_now"].mean()) if len(g) >= publish.MIN_CELL else None
    recon_fail = [y for y, r in rec_all.items() if values[f"st.{y}.3.n"] != r["open_alive"]]
    keep = (*(f"st.{y}.{s}.n" for y in dates for s in (2, 3)), *(f"tr.{y}.any_{k}" for y in dates for k in "DSP"),
            *(f"tr.{y}.{sub}" for sub in ("S", "D", "P", "DS", "SP", "DSP", "DP") for y in dates), *(f"ra.{y}" for y in dates))
    pub = publish.make(values, relations, [], loans={k: v for k, v in values.items()}, keep=keep)
    hidden = {k for k, c in pub["cells"].items() if c["m"]}
    off = publish.amounts_hidden(ead, hidden, relations)
    pub = as_results(pub, ead={k: (None if k in off else v) for k, v in ead.items()}, stats=stats, stage3_reconciles=not recon_fail)
    if problems := publish.check(pub):
        raise SystemExit("; ".join(problems))
    out = json_dir(profile) / "ecl_portfolio.json"
    out.write_text(json.dumps(pub, indent=1, sort_keys=True))
    keep = [*ID_COLS, "stage", "stage3", "dpd30", "sicr", "probation", "sicr_applicable", "trigger_set", "pd_now", "pd_first", "z_now", "z_first",
            "ead", "remaining_months", "current_rate", "orig_rate_check", "orig_term", "months_since_first_payment", "status", "vintage"]
    df[keep].to_parquet(ecl_dir(profile) / "staged.parquet", index=False)
    print(f"stage1[{profile}]: {len(df):,} rows staged; stage 3 reconciles with open episodes: {not recon_fail}")
    return pub


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    build(ap.parse_args().profile)
