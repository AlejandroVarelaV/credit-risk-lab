"""Run one real-data step under the memory monitor and record its time and peak memory.

  python -m crl.memwatch STEP -- python -m crl.pd.extract --profile real

Prints `free -h` first. The step is killed if available memory drops below 500 MB or swap grows by more than 300 MB (the thresholds of
crl.run_vintage). Exit code: the step's, or 3 on a breach. Results go to data/pd_timings.json.
"""
from __future__ import annotations

import json
import subprocess
import sys

from crl import config
from crl.run_vintage import MIN_AVAILABLE_MB, SWAP_GROWTH_LIMIT_MB, timed

TIMINGS = config.ROOT / "data" / "pd_timings.json"


def main(argv: list[str]) -> int:
    step, cmd = argv[0], argv[argv.index("--") + 1:]
    print(subprocess.run(["free", "-h"], capture_output=True, text=True).stdout, end="")
    logs = config.ROOT / "data" / "tmp" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    res = timed(cmd, logs / f"pd_{step}.log")
    data = json.loads(TIMINGS.read_text()) if TIMINGS.exists() else {}
    data[step] = res
    TIMINGS.write_text(json.dumps(data, indent=1, sort_keys=True))
    print(f"{step}: rc={res['rc']} time={res['seconds']}s peak_rss={res['peak_rss_mb']}MB swap_growth={res['swap_growth_mb']}MB "
          f"min_available={res['min_mem_available_mb']}MB")
    if res["breach"] or res["min_mem_available_mb"] < MIN_AVAILABLE_MB or res["swap_growth_mb"] > SWAP_GROWTH_LIMIT_MB:
        print(f"STOP CONDITION: {res['breach'] or 'memory/swap limit'}")
        return 3
    if res["rc"]:
        print(f"FAILED; log: {logs / f'pd_{step}.log'} (not printed on real data)")
    return res["rc"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
