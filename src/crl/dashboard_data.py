"""Copy the published JSON the site needs from reports/json/, and the design tokens, to dashboard/src/data/, byte for byte."""
from __future__ import annotations

import shutil

from crl import config

SRC = config.ROOT / "reports" / "json"
DST = config.ROOT / "dashboard" / "src" / "data"
TOKENS = config.ROOT / "src" / "crl" / "viz" / "tokens.json"
FILES = [
    "cumulative_default.json",
    "default_rate_table.json",
    "ecl_grid.json",
    "ecl_portfolio.json",
    "ecl_results.json",
    "ecl_waterfall.json",
    "ecl_why.json",
    "lgd_by_year.json",
    "lgd_distribution.json",
    "lgd_ltv.json",
    "pd_calibration.json",
    "pd_points.json",
    "pd_roc.json",
    "phase1_checks.json",
    "project.json",
    "roll_rates.json",
    "state_map.json",
    "why.json",
]


REPORT = config.ROOT / "reports" / "validation_report.pdf"
PUBLIC = config.ROOT / "dashboard" / "public"


def main() -> None:
    DST.mkdir(parents=True, exist_ok=True)
    if REPORT.exists():  # printed by dashboard/scripts/print_report.mjs; the site links to it
        shutil.copyfile(REPORT, PUBLIC / REPORT.name)
        print(f"copied {REPORT.name}")
    for source in [*(SRC / name for name in FILES), TOKENS]:
        shutil.copyfile(source, DST / source.name)
        print(f"copied {source.name}")


if __name__ == "__main__":
    main()
