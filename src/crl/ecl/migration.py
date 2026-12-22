"""Stage migration from the prior reporting date to the reporting date: loans of the 2017 portfolio by 2017 stage and where they are a year later
(stage 1, 2, 3 or out: prepaid, defaulted and left the book, other exit, no record). Loan level (git-ignored): data/ecl/migration.parquet.

  python -m crl.ecl.migration --profile real
"""
from __future__ import annotations

import argparse

import pandas as pd

from crl import config
from crl.ecl.portfolio import ecl_dir

DEST = ["1", "2", "3", "prepaid", "default_exit", "other_exit", "no_record"]


def main(profile: str) -> pd.DataFrame:
    p = config.load_params(profile)
    e = p["ecl"]
    t17, t18 = config.ym_to_idx(e["prior_report_date"]), config.ym_to_idx(e["report_date"])
    staged = pd.read_parquet(ecl_dir(profile) / "staged.parquet", columns=["loan_id", "t_idx", "stage"])
    a, b = staged[staged["t_idx"] == t17], staged[staged["t_idx"] == t18]
    m = a.merge(b[["loan_id", "stage"]], on="loan_id", how="left", suffixes=("_2017", "_2018"), validate="one_to_one")
    pth = config.paths(profile)
    con = config.connect(pth["db"], pth["tmp"] / "duck", read_only=True)
    con.register("loans17", m[m["stage_2018"].isna()][["loan_id"]])
    z = con.execute(f"select l.loan_id, max(p.zb_code) as zb from loans17 l left join int_loan_months p on p.loan_id = l.loan_id "
                    f"and p.zb_code is not null and p.period_idx between {t17 + 1} and {t18} group by l.loan_id").df()
    con.close()
    m = m.merge(z, on="loan_id", how="left")
    exit_kind = pd.Series("no_record", index=m.index)
    exit_kind[m["zb"].eq(p["prepaid_zb_code"])] = "prepaid"
    exit_kind[m["zb"].isin(p["default_zb_codes"])] = "default_exit"
    exit_kind[m["zb"].notna() & ~m["zb"].eq(p["prepaid_zb_code"]) & ~m["zb"].isin(p["default_zb_codes"])] = "other_exit"
    m["dest"] = m["stage_2018"].astype("Int64").astype("string").where(m["stage_2018"].notna(), exit_kind)
    m.rename(columns={"stage_2017": "origin"})[["loan_id", "origin", "dest"]].to_parquet(ecl_dir(profile) / "migration.parquet", index=False)
    print(f"migration[{profile}]: {len(m):,} loans of the {e['prior_report_date']} portfolio")
    return m


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    main(ap.parse_args().profile)
