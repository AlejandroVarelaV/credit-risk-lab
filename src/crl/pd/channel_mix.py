"""Channel mix of the PD rows by observation year and by origination year (vintage), and default rates by channel in vintage groups.

Only counts leave this module (aggregates over many loans). The vintage is read from the loan identifier inside the query and is never printed or stored
per loan. Writes data/pd/work/channel_mix.json."""
from __future__ import annotations

import argparse
import json

from crl import config
from crl.pd.extract import out_path
from crl.pd.prepare import work_dir

GROUPS = [("2005-2007", 2005, 2007), ("2008", 2008, 2008), ("2009 and later", 2009, 9999)]


def main(profile: str) -> None:
    f = out_path(profile)
    con = config.connect(":memory:")
    src = f"read_parquet('{f}')"
    out: dict = {"by_year": {}, "by_vintage": {}, "groups": {}}
    for yr, ch, n in con.execute(f"select obs_year, channel, count(*) from {src} group by 1, 2").fetchall():
        out["by_year"].setdefault(str(yr), {})[str(ch)] = int(n)
    vint = "2000 + cast(substr(loan_id, 2, 2) as int)"
    for v, ch, n in con.execute(f"select {vint}, channel, count(*) from {src} group by 1, 2").fetchall():
        out["by_vintage"].setdefault(str(v), {})[str(ch)] = int(n)
    for name, lo, hi in GROUPS:
        for ch, n, d in con.execute(f"select channel, count(*), sum(default_12m) from {src} where split <> 'oot' and {vint} between {lo} and {hi} group by 1").fetchall():  # noqa: E501
            out["groups"].setdefault(name, {})[str(ch)] = {"rows": int(n), "defaults": int(d)}
    (work_dir(profile) / "channel_mix.json").write_text(json.dumps(out, indent=1, sort_keys=True))
    print(f"channel mix: {len(out['by_year'])} observation years, {len(out['by_vintage'])} vintages")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real")
    main(ap.parse_args().profile)
