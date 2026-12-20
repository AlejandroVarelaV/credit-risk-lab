"""reports/json/project.json: the size of the data set and its release, from the ingest logs and config/layout.yml."""
from __future__ import annotations

import json

from crl import config, publish

OUT = config.ROOT / "reports" / "json" / "project.json"


def build(logs: list[dict], release: str) -> dict:
    obj = {"loans": sum(x["orig"]["rows"] for x in logs), "loan_months": sum(x["perf"]["rows"] for x in logs),
           "data_release": release.split(";")[0].strip()}
    if problems := publish.check_project(obj):
        raise SystemExit("project.json: " + "; ".join(problems))
    return obj


def main() -> None:
    parquet = config.paths("real")["parquet"]
    logs = [json.loads((parquet / f"ingest_log_{v}.json").read_text()) for v in config.vintages("real")]
    obj = build(logs, config.load_layout()["source_release"])
    OUT.write_text(json.dumps(obj, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(config.ROOT)}: {obj}")


if __name__ == "__main__":
    main()
