"""Raw zip -> Parquet, one vintage at a time (unzip to temp, write Parquet, delete the text files).

Everything is read as text and cast with TRY_CAST, so no error message can echo a raw value.
Only counts are logged. Output: <parquet>/{orig,perf}/vintage=YYYY/data.parquet (replaced on re-run).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
import zipfile
from pathlib import Path

from crl import config

CASTS = {"int": "BIGINT", "double": "DOUBLE"}


def _select(fields: list[dict]) -> tuple[str, str]:
    cols = ", ".join(f"'{f['name']}': 'VARCHAR'" for f in fields)
    sel = []
    for f in fields:
        n = f["name"]
        if f["type"] in CASTS:
            sel.append(f"TRY_CAST(NULLIF(TRIM({n}), '') AS {CASTS[f['type']]}) AS {n}")
        else:
            sel.append(f"NULLIF(TRIM({n}), '') AS {n}")
    return "{" + cols + "}", ", ".join(sel)


def ingest_vintage(profile: str, vintage: int, root: Path | None = None) -> dict:
    layout = config.load_layout()
    p = config.paths(profile, root)
    zpath = p["raw"] / f"sample_{vintage}.zip"
    if not zpath.exists():
        raise FileNotFoundError(f"missing {zpath.name}")
    work = p["tmp"] / f"ingest_{vintage}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    con = config.connect(":memory:", p["tmp"] / "duck")
    log = {"vintage": vintage}
    try:
        with zipfile.ZipFile(zpath) as z:
            for kind in ("orig", "perf"):
                name = f"sample_{kind}_{vintage}.txt"
                z.extract(name, work)
                fields = layout[kind]
                cols, sel = _select(fields)
                out = p["parquet"] / kind / f"vintage={vintage}"
                shutil.rmtree(out, ignore_errors=True)
                out.mkdir(parents=True)
                src = (
                    f"read_csv('{work / name}', delim='|', header=false, columns={cols}, "
                    "quote='', escape='', nullstr='', auto_detect=false, parallel=true)"
                )
                try:
                    n_cols = con.execute(
                        f"SELECT count(*) FROM (DESCRIBE SELECT * FROM read_csv('{work / name}', delim='|', "
                        "header=false, all_varchar=true, quote='', escape='', sample_size=100))"
                    ).fetchone()[0]
                    if n_cols != len(fields):
                        raise ValueError(f"{kind} {vintage}: file has {n_cols} columns, layout has {len(fields)}")
                    con.execute(f"COPY (SELECT {sel} FROM {src}) TO '{out / 'data.parquet'}' (FORMAT parquet, COMPRESSION zstd)")
                    chk = ", ".join(
                        f"sum(CASE WHEN NULLIF(TRIM({f['name']}), '') IS NOT NULL AND "
                        f"TRY_CAST(TRIM({f['name']}) AS {CASTS[f['type']]}) IS NULL THEN 1 ELSE 0 END) AS {f['name']}"
                        for f in fields if f["type"] in CASTS
                    )
                    bad_row = con.execute(f"SELECT {chk} FROM {src}").fetchone()
                except ValueError:
                    raise
                except Exception as e:  # never echo DuckDB's message: it can quote raw rows
                    raise RuntimeError(f"{kind} {vintage}: read failed ({type(e).__name__}); details suppressed") from None
                (work / name).unlink()
                n = con.execute(f"SELECT count(*) FROM read_parquet('{out / 'data.parquet'}')").fetchone()[0]
                names = [f["name"] for f in fields if f["type"] in CASTS]
                bad = {k: int(v) for k, v in zip(names, bad_row, strict=True) if v}
                if bad:  # TRY_CAST must not hide failures: column and count only, never the value
                    shutil.rmtree(out, ignore_errors=True)
                    detail = ", ".join(f"{k}={c}" for k, c in sorted(bad.items()))
                    raise ValueError(f"{kind} {vintage}: cast failures (non-empty in source, NULL after cast): {detail}")
                log[kind] = {"rows": n, "fields": n_cols, "cast_failures": bad}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        con.close()
    return log


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="fixture", choices=config.PROFILES)
    ap.add_argument("--vintage", type=int, action="append")
    a = ap.parse_args()
    for v in a.vintage or config.vintages(a.profile):
        t0 = time.time()
        log = ingest_vintage(a.profile, v)
        config.dump_json(config.paths(a.profile)["parquet"] / f"ingest_log_{v}.json", log)
        o, pf = log["orig"], log["perf"]
        print(f"vintage {v}: orig rows={o['rows']} fields={o['fields']} | perf rows={pf['rows']} fields={pf['fields']} "
              f"| cast failures={sum(o['cast_failures'].values()) + sum(pf['cast_failures'].values())} | {time.time() - t0:.1f}s")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ingest failed: {e}", file=sys.stderr)
        sys.exit(1)
