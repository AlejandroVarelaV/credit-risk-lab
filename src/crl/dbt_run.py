"""Run dbt with every definition parameter taken from config/params.yml.

Usage: python -m crl.dbt_run --profile fixture [--vintage 2006] [--project dbt] [--data-dir D] [--db F] CMD [dbt args]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from crl import config


def dbt_env(profile: str, data_dir: Path | None = None, db: Path | None = None) -> dict:
    p = config.paths(profile, data_dir)
    env = dict(os.environ)
    env["CRL_DB"] = str(db or p["db"])
    env["CRL_TMP"] = str(p["tmp"] / "duck")
    Path(env["CRL_TMP"]).mkdir(parents=True, exist_ok=True)
    env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    return env


def dbt_vars(profile: str, vintage: int | None, data_dir: Path | None = None, extra: dict | None = None) -> dict:
    params = config.load_params(profile)
    p = config.paths(profile, data_dir)
    params.update(
        profile=profile,
        vintage=vintage if vintage else "all",
        data_dir=str(p["base"]),
    )
    params.update(extra or {})
    return params


def run_dbt(cmd: list[str], profile: str, vintage: int | None = None, project: Path | None = None,
            data_dir: Path | None = None, db: Path | None = None, extra_vars: dict | None = None,
            check: bool = True) -> subprocess.CompletedProcess:
    project = Path(project) if project else config.ROOT / "dbt"
    p = config.paths(profile, data_dir)
    scratch = p["tmp"] / "dbt" / project.name
    scratch.mkdir(parents=True, exist_ok=True)
    args = [
        sys.executable, "-m", "dbt.cli.main", *cmd,
        "--project-dir", str(project), "--profiles-dir", str(project),
        "--target-path", str(scratch / "target"), "--log-path", str(scratch / "logs"),
        "--vars", json.dumps(dbt_vars(profile, vintage, data_dir, extra_vars)),
        "--no-use-colors",
    ]
    res = subprocess.run(args, env=dbt_env(profile, data_dir, db), capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"dbt {' '.join(cmd)} failed (rc={res.returncode})\n{res.stdout[-4000:]}\n{res.stderr[-2000:]}")
    return res


def build(profile: str, vintages: list[int] | None = None, project: Path | None = None,
          data_dir: Path | None = None, db: Path | None = None, extra_vars: dict | None = None,
          echo: bool = False) -> None:
    """Persisted models vintage by vintage, then views for all vintages (cheap), no tests."""
    def run(cmd, v=None):
        return _echo(run_dbt(cmd, profile, v, project, data_dir, db, extra_vars), echo)

    for v in vintages or [None]:
        run(["run", "--select", "+marts"], v)
    if vintages:
        run(["run", "--select", "staging", "intermediate", "--exclude", "tag:persisted"], None)


def _echo(res, echo):
    if echo:
        print(res.stdout)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="fixture", choices=config.PROFILES)
    ap.add_argument("--vintage", type=int)
    ap.add_argument("--project")
    ap.add_argument("--data-dir")
    ap.add_argument("--db")
    ap.add_argument("--all-vintages", action="store_true", help="loop build over the profile vintages, then run views for all")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    kw = dict(profile=a.profile, project=a.project, data_dir=Path(a.data_dir) if a.data_dir else None,
              db=Path(a.db) if a.db else None)
    if a.cmd and a.cmd[0] == "--":
        a.cmd = a.cmd[1:]
    if a.all_vintages:
        for v in config.vintages(a.profile):
            r = run_dbt(["run", "--select", "+marts"] + a.cmd, vintage=v, check=False, **kw)
            print(r.stdout[-3000:])
            if r.returncode:
                sys.exit(r.returncode)
        r = run_dbt(["run", "--select", "staging", "intermediate", "--exclude", "tag:persisted"] + a.cmd, check=False, **kw)
    else:
        r = run_dbt(a.cmd, vintage=a.vintage, check=False, **kw)
    print(r.stdout)
    if r.returncode:
        print(r.stderr, file=sys.stderr)
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
