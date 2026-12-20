"""Ingest + dbt for ONE real vintage with peak RSS (/usr/bin/time -v), run time and swap/memory sampling. Prints one summary line.

  python -m crl.run_vintage 2012      -> exit 3 on a stop condition (available < 500 MB or swap growth > 300 MB in a step), 2 if killed or failed
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from crl import config

MIN_AVAILABLE_MB = 500        # stop if the lowest available memory drops below this
SWAP_GROWTH_LIMIT_MB = 300    # stop if swap grows more than this within one step
TIMINGS = config.ROOT / "data" / "timings.json"


def meminfo() -> dict:
    out = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":")
        out[k] = int(v.split()[0])
    return out


def timed(cmd: list[str], log: Path, watch: bool = True) -> dict:
    """Run cmd under /usr/bin/time -v, sampling /proc/meminfo every second. With `watch`, the command (its whole process group) is
    killed as soon as available memory drops below MIN_AVAILABLE_MB or swap grows by more than SWAP_GROWTH_LIMIT_MB since the start;
    the result then has breach=<reason> and rc -9."""
    base = meminfo()
    state = {"min_swap_free": base["SwapFree"], "min_avail": base["MemAvailable"], "stop": False, "breach": None}
    holder: dict = {}

    def sample():
        while not state["stop"]:
            m = meminfo()
            state["min_swap_free"] = min(state["min_swap_free"], m["SwapFree"])
            state["min_avail"] = min(state["min_avail"], m["MemAvailable"])
            reason = None
            if m["MemAvailable"] / 1024 < MIN_AVAILABLE_MB:
                reason = f"available memory {m['MemAvailable'] // 1024} MB < {MIN_AVAILABLE_MB} MB"
            elif (base["SwapFree"] - m["SwapFree"]) / 1024 > SWAP_GROWTH_LIMIT_MB:
                reason = f"swap grew {(base['SwapFree'] - m['SwapFree']) // 1024} MB > {SWAP_GROWTH_LIMIT_MB} MB"
            if watch and reason and "proc" in holder and not state["breach"]:
                state["breach"] = reason
                try:
                    os.killpg(holder["proc"].pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            time.sleep(1)

    th = threading.Thread(target=sample, daemon=True)
    th.start()
    with tempfile.NamedTemporaryFile("r", suffix=".time") as tf, open(log, "w") as lg:
        t0 = time.time()
        proc = subprocess.Popen(["/usr/bin/time", "-v", "-o", tf.name, *cmd], stdout=lg, stderr=subprocess.STDOUT, start_new_session=True)
        holder["proc"] = proc
        rc = proc.wait()
        wall = time.time() - t0
        txt = Path(tf.name).read_text()
    state["stop"] = True
    th.join()
    rss_lines = [ln for ln in txt.splitlines() if "Maximum resident" in ln]
    rss = int(rss_lines[0].split(":")[1]) if rss_lines else 0
    return {"rc": rc, "seconds": round(wall, 1), "peak_rss_mb": round(rss / 1024), "peak_rss_kb": rss,
            "swap_growth_mb": round((base["SwapFree"] - state["min_swap_free"]) / 1024),
            "min_mem_available_mb": round(state["min_avail"] / 1024), "swap_used_before_mb": round((base["SwapTotal"] - base["SwapFree"]) / 1024),
            "breach": state["breach"]}


def record(vintage: int, step: str, res: dict) -> None:
    data = json.loads(TIMINGS.read_text()) if TIMINGS.exists() else {}
    data.setdefault(str(vintage), {})[step] = res
    TIMINGS.write_text(json.dumps(data, indent=1, sort_keys=True))


def main(vintage: int) -> int:
    py = sys.executable
    logs = config.ROOT / "data" / "tmp" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stop = False
    for step, cmd in (
        ("ingest", [py, "-m", "ingest.ingest", "--profile", "real", "--vintage", str(vintage)]),
        ("dbt", [py, "-m", "crl.dbt_run", "--profile", "real", "--vintage", str(vintage), "--", "run", "--select", "+marts"]),
    ):
        res = timed(cmd, logs / f"{step}_{vintage}.log")
        record(vintage, step, res)
        print(f"vintage {vintage} {step}: rc={res['rc']} time={res['seconds']}s peak_rss={res['peak_rss_mb']}MB "
              f"swap_growth={res['swap_growth_mb']}MB min_available={res['min_mem_available_mb']}MB (swap in use before: {res['swap_used_before_mb']}MB)")
        if res["rc"]:  # includes a killed process (rc -9 / 137)
            print(f"  FAILED or killed; log: {logs / f'{step}_{vintage}.log'} (not printed: may contain DuckDB text)")
            return 2
        if res["min_mem_available_mb"] < MIN_AVAILABLE_MB or res["swap_growth_mb"] > SWAP_GROWTH_LIMIT_MB:
            print("  STOP CONDITION: available memory below 500 MB or swap growth above 300 MB in one step")
            stop = True
    return 3 if stop else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1])))
