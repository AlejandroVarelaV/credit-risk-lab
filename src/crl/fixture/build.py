"""Build helpers shared by tests and the leakage CLI: fixture -> parquet -> dbt, optionally truncated."""
from __future__ import annotations

import shutil
from pathlib import Path

import duckdb

from crl import config, dbt_run
from crl.fixture import generate


def truncate_perf(root: Path, last_period: str) -> None:
    """Delete every performance row with period > last_period (YYYYMM) from the Parquet files under root."""
    con = duckdb.connect()
    for v in config.vintages("fixture"):
        f = root / "parquet" / "perf" / f"vintage={v}" / "data.parquet"
        tmp = f.with_suffix(".tmp")
        con.execute(f"COPY (SELECT * FROM read_parquet('{f}') WHERE period <= '{last_period}') TO '{tmp}' (FORMAT parquet)")
        tmp.replace(f)
    con.close()


def copy_data(src: Path, dst: Path) -> Path:
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True)
    shutil.copytree(src / "parquet", dst / "parquet")
    shutil.copytree(src / "macro", dst / "macro")
    return dst


def build_dbt(root: Path, project: Path | None = None, select: list[str] | None = None) -> None:
    dbt_run.run_dbt(["run", *(select or [])], "fixture", project=project, data_dir=root, db=root / "crl.duckdb")


def build_fixture_root(root: Path, project: Path | None = None) -> Path:
    from ingest.ingest import ingest_vintage

    generate.generate(root)
    for v in config.vintages("fixture"):
        ingest_vintage("fixture", v, root)
    build_dbt(root, project)
    return root


def build_truncated(full_root: Path, root: Path, last_period: str, project: Path | None = None) -> Path:
    copy_data(full_root, root)
    truncate_perf(root, last_period)
    build_dbt(root, project)
    return root
