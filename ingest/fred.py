"""Pull UNRATE, USSTHPI, the state all-transactions indices and the Freddie Mac PMMS rates (MORTGAGE30US, MORTGAGE15US) from FRED
(public CSV endpoint, no key). A series missing from an existing cache is pulled alone and appended with its own pull date.

Cached in <macro>/macro.parquet with the pull date. CSUSHPINSA is deliberately NOT used (copyrighted).
Series that FRED does not publish for a state in the data are reported by the dbt fallback logic.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import urllib.error
import urllib.request

from crl import config

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
FORBIDDEN = {"CSUSHPINSA"}
# FRED's MORTGAGE30US / MORTGAGE15US are the Freddie Mac PMMS series. If FRED refuses the request (it answered 403 on 2026-12-20),
# the same weekly rates come from Freddie Mac's own history file, stored under the FRED ids and marked in macro_pull.json.
PMMS_URL = "https://www.freddiemac.com/pmms/docs/PMMS_history.csv"
PMMS_COLUMN = {"MORTGAGE30US": "pmms30", "MORTGAGE15US": "pmms15"}


def fetch_pmms_freddie(sid: str) -> list[tuple[str, float]] | None:
    import csv
    import io

    try:
        req = urllib.request.Request(PMMS_URL, headers={"User-Agent": "credit-risk-lab/1.0"})  # the site refuses urllib's default agent
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode()
    except urllib.error.HTTPError:
        return None
    rows = []
    for rec in csv.DictReader(io.StringIO(text)):
        v = (rec.get(PMMS_COLUMN[sid]) or "").strip()
        if v:
            m, d, y = rec["date"].split("/")
            rows.append((f"{int(y):04d}-{int(m):02d}-{int(d):02d}", float(v)))
    return rows


def series_ids(params: dict) -> list[str]:
    m = params["macro"]
    ids = [m["unemployment"], m["national_hpi"]] + [s + m["state_hpi_suffix"] for s in m["states"]] + [m["pmms_30y"], m["pmms_15y"]]
    assert not FORBIDDEN & set(ids)
    return ids


def fetch(sid: str) -> list[tuple[str, float]] | None:
    try:
        with urllib.request.urlopen(URL.format(sid=sid), timeout=60) as r:
            text = r.read().decode()
    except urllib.error.HTTPError:
        return None
    rows = []
    for line in text.splitlines()[1:]:
        d, _, v = line.partition(",")
        if v and v != ".":
            rows.append((d, float(v)))
    return rows


def check_against_fred(profile: str = "real") -> dict:
    """Retry FRED for the two PMMS series and compare with the cached Freddie Mac values: maximum absolute difference over the shared dates.
    The outcome (or the failure to reach FRED) is written to macro_pull.json under `fred_check`; the cache itself is not touched."""
    p = config.paths(profile)
    cached = p["macro"] / "macro_pull.json"
    out = json.loads(cached.read_text())
    con = config.connect(":memory:", p["tmp"] / "duck")
    check: dict = {"date": dt.date.today().isoformat(), "series": {}}
    for sid in PMMS_COLUMN:
        rows = fetch(sid)
        if not rows:
            check["series"][sid] = {"reachable": False}
            continue
        have = {str(d): v for d, v in con.execute(f"select ref_date, value from read_parquet('{p['macro'] / 'macro.parquet'}') where series_id = '{sid}'").fetchall()}  # noqa: E501
        shared = [(have[d], v) for d, v in rows if d in have]
        check["series"][sid] = {"reachable": True, "fred_rows": len(rows), "cached_rows": len(have), "shared_dates": len(shared),
                                "max_abs_difference": max(abs(a - b) for a, b in shared) if shared else None}
    out["fred_check"] = check
    config.dump_json(cached, out)
    return check


def pull(profile: str = "real", refresh: bool = False) -> dict:
    """Pull the FRED series once and keep them, with the pull date. A later run reuses the cache unless `refresh` is set."""
    params = config.load_params(profile)
    p = config.paths(profile)
    cached = p["macro"] / "macro_pull.json"
    parquet = p["macro"] / "macro.parquet"
    if not refresh and cached.exists() and parquet.exists():
        out = json.loads(cached.read_text())
        con = config.connect(":memory:", p["tmp"] / "duck")
        have = {r[0] for r in con.execute(f"select distinct series_id from read_parquet('{parquet}')").fetchall()}
        todo = [s for s in series_ids(params) if s not in have]
        if not todo:
            return {**out, "from_cache": True}
        today = dt.date.today().isoformat()
        con.execute(f"create table m as select series_id, ref_date, value, pull_date from read_parquet('{parquet}')")
        added = {}
        for sid in todo:
            rows, source = fetch(sid), "FRED"
            if not rows and sid in PMMS_COLUMN:
                rows, source = fetch_pmms_freddie(sid), "Freddie Mac PMMS history file (FRED was not reachable)"
            if not rows:
                out.setdefault("series_missing", []).append(sid)
                continue
            con.executemany("INSERT INTO m VALUES (?, ?, ?, ?)", [(sid, d, v, today) for d, v in rows])
            added[sid] = {"pull_date": today, "source": source}
        con.execute(f"COPY m TO '{parquet}' (FORMAT parquet)")
        out.update(series_requested=len(series_ids(params)), added_series=out.get("added_series", {}) | added)
        config.dump_json(cached, out)
        return out
    p["macro"].mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    con = config.connect(":memory:", p["tmp"] / "duck")
    con.execute("CREATE TABLE m (series_id VARCHAR, ref_date DATE, value DOUBLE, pull_date DATE)")
    missing = []
    for sid in series_ids(params):
        rows = fetch(sid)
        if not rows:
            missing.append(sid)
            continue
        con.executemany("INSERT INTO m VALUES (?, ?, ?, ?)", [(sid, d, v, today) for d, v in rows])
    con.execute(f"COPY m TO '{p['macro'] / 'macro.parquet'}' (FORMAT parquet)")
    out = {"pull_date": today, "series_requested": len(series_ids(params)), "series_missing": missing}
    config.dump_json(p["macro"] / "macro_pull.json", out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real", choices=config.PROFILES)
    ap.add_argument("--refresh", action="store_true", help="pull again instead of using the cache")
    ap.add_argument("--check-fred", action="store_true", help="compare the cached PMMS series with FRED's MORTGAGE30US / MORTGAGE15US")
    a = ap.parse_args()
    if a.profile == "fixture":
        raise SystemExit("fixture macro series are generated by `make fixture` (no network)")
    print(check_against_fred(a.profile) if a.check_fred else pull(a.profile, a.refresh))
