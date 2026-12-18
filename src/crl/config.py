"""Paths, parameters and layout loading shared by ingest, fixture, dbt wrapper and tests."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ("real", "fixture")


def load_params(profile: str = "real") -> dict:
    params = yaml.safe_load((ROOT / "config" / "params.yml").read_text())
    overrides = params.pop("profile_overrides", {}).get(profile, {})
    params = copy.deepcopy(params)
    params.update(overrides)
    return params


def load_layout() -> dict:
    return yaml.safe_load((ROOT / "config" / "layout.yml").read_text())


def data_root(profile: str) -> Path:
    return ROOT / "data" if profile == "real" else ROOT / "data" / "fixture"


def paths(profile: str, root: Path | None = None) -> dict[str, Path]:
    base = Path(root) if root else data_root(profile)
    return {
        "base": base,
        "raw": ROOT / "data" / "raw" if profile == "real" else base / "raw",
        "parquet": base / "parquet",
        "macro": base / "macro",
        "tmp": base / "tmp" if profile != "real" else ROOT / "data" / "tmp",
        "db": base / "crl.duckdb",
    }


def vintages(profile: str) -> list[int]:
    return list(range(2005, 2017)) if profile == "real" else [2006, 2007, 2008]


def ym_to_idx(ym: str) -> int:
    """'2018-12' or '201812' -> months since year 0 (0-based month)."""
    s = ym.replace("-", "")
    return int(s[:4]) * 12 + int(s[4:6]) - 1


def idx_to_yyyymm(idx: int) -> str:
    return f"{idx // 12:04d}{idx % 12 + 1:02d}"


def duck_settings(tmp: Path) -> dict:
    tmp.mkdir(parents=True, exist_ok=True)
    return {
        "memory_limit": "1000MB",
        "threads": 4,
        "preserve_insertion_order": False,
        "temp_directory": str(tmp),
    }


def connect(db: str | Path = ":memory:", tmp: Path | None = None, read_only: bool = False):
    import duckdb

    con = duckdb.connect(str(db), read_only=read_only)
    s = duck_settings(tmp or ROOT / "data" / "tmp")
    con.execute(f"SET memory_limit='{s['memory_limit']}'")
    con.execute(f"SET threads={s['threads']}")
    con.execute("SET preserve_insertion_order=false")
    con.execute(f"SET temp_directory='{s['temp_directory']}'")
    return con


def dump_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str))
