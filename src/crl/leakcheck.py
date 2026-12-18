"""Truncation test: delete every performance row after T, rebuild, and compare int_features_at_t for observations <= T.

Compares the whole candidate set (eligible and excluded rows, with the exclusion reason) and every feature column.
Prints aggregates only. Exit code 1 if anything differs.

  python -m crl.leakcheck --project dbt --cutoff 2013-06
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from crl import config
from crl.fixture import build


def compare(db_a: Path, db_b: Path, table: str, where: str, keys: list[str], tmp: Path | None = None) -> dict:
    """Compare `table` of two databases on rows matching `where` (written with alias x). Aggregates only."""
    con = config.connect(":memory:", tmp or config.ROOT / "data" / "tmp" / "duck")
    con.execute(f"ATTACH '{db_a}' AS a (READ_ONLY)")
    con.execute(f"ATTACH '{db_b}' AS b (READ_ONLY)")
    con.execute(f"CREATE TABLE fa AS SELECT * FROM a.{table} x WHERE {where}")
    con.execute(f"CREATE TABLE fb AS SELECT * FROM b.{table} x WHERE {where}")
    cols = [r[0] for r in con.execute("SELECT column_name FROM (DESCRIBE SELECT * FROM fa)").fetchall()]
    on = " AND ".join(f"x.{k} = y.{k}" for k in keys)
    n_a = con.execute("SELECT count(*) FROM fa").fetchone()[0]
    n_b = con.execute("SELECT count(*) FROM fb").fetchone()[0]
    only_a = con.execute(f"SELECT count(*) FROM fa x WHERE NOT EXISTS (SELECT 1 FROM fb y WHERE {on})").fetchone()[0]
    only_b = con.execute(f"SELECT count(*) FROM fb y WHERE NOT EXISTS (SELECT 1 FROM fa x WHERE {on})").fetchone()[0]
    check = [c for c in cols if c not in keys]
    sums = ", ".join(f"sum((x.{c} IS DISTINCT FROM y.{c})::int) AS {c}" for c in check)
    row = con.execute(f"SELECT {sums} FROM fa x JOIN fb y ON {on}").fetchone()
    differing = {c: int(v) for c, v in zip(check, row, strict=True) if v}
    con.close()
    return {"rows_full": n_a, "rows_truncated": n_b, "only_in_full": only_a, "only_in_truncated": only_b,
            "columns_with_differences": differing, "identical": not (only_a or only_b or differing or n_a != n_b)}


def truncation_test(project: Path | None, cutoff: str, work: Path, full_root: Path | None = None) -> dict:
    """cutoff 'YYYY-MM'. Returns the comparison dict. `work` is a scratch folder."""
    work.mkdir(parents=True, exist_ok=True)
    full = full_root or build.build_fixture_root(work / "full", project)
    if full_root is not None and project is not None:
        build.build_dbt(full, project)
    trunc = build.build_truncated(full, work / "truncated", cutoff.replace("-", ""), project)
    t_idx = config.ym_to_idx(cutoff)
    where = f"x.t_idx <= {t_idx}"
    return compare(full / "crl.duckdb", trunc / "crl.duckdb", "int_features_at_t", where, ["loan_id", "obs_date"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=str(config.ROOT / "dbt"))
    ap.add_argument("--cutoff", default="2013-06")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as td:
        res = truncation_test(Path(a.project), a.cutoff, Path(td))
    print(f"truncation test (T = {a.cutoff}, project = {a.project}): {'PASS' if res['identical'] else 'FAIL'}")
    for k, v in res.items():
        print(f"  {k}: {v}")
    sys.exit(0 if res["identical"] else 1)


if __name__ == "__main__":
    main()
