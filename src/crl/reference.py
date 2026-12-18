"""Independent plain-Python implementation of the default-episode definition (config/params.yml), used to cross-check the SQL."""
from __future__ import annotations


def ref_episodes(rows, P):
    """rows: [(period_idx, status, zb_code, mod_flag)] sorted. Returns [(seq, start, end, type, zb, modified)]."""
    out, in_ep, prev_idx, prev_cur, run = [], False, None, False, 0
    start = mods = None
    for idx, status, zb, mod in rows:
        cur = status == "00"
        run = run + 1 if (cur and prev_cur and prev_idx == idx - 1) else (1 if cur else 0)
        num = int(status) if status.isdigit() else None
        trig = (num is not None and num >= P["default_status_min"]) or status in P["default_status_codes"] or zb in P["default_zb_codes"]
        if not in_ep:
            if trig:
                in_ep, start, mods = True, idx, mod == "Y"
                if zb is not None:
                    out.append((len(out) + 1, start, idx, "censored" if zb in P["censor_zb_codes"] else "terminated", zb, mods))
                    in_ep = False
        else:
            mods = mods or mod == "Y"
            if zb is not None:
                out.append((len(out) + 1, start, idx, "censored" if zb in P["censor_zb_codes"] else "terminated", zb, mods))
                in_ep = False
            elif cur and run >= (P["cure_months_modified"] if mods else P["cure_months"]):
                out.append((len(out) + 1, start, idx, "cured", None, mods))
                in_ep = False
        prev_idx, prev_cur = idx, cur
    if in_ep:
        out.append((len(out) + 1, start, None, "open", None, mods))
    return out
