"""Publication with primary and complementary suppression. Every published count is a named cell, every margin a declared relation.

The threshold counts DISTINCT LOANS. A cell whose unit is a loan-quarter, an episode or a transition may hold more rows than loans:
`loans` gives the distinct loans of each cell and `per` how many rows one loan can contribute to it.

Attacker model: a cell marked "<30" has 1..29 loans, so 1..29*per rows; a cell marked "s" (hidden only to protect another one) is known
to be >= 0. A hidden cell is recoverable if the relations and the shown cells leave it a single possible integer value.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linprog

MIN_CELL = 30


def _bounds(mark: str, min_cell: int, per: int = 1) -> tuple:
    return (1, (min_cell - 1) * per) if mark == "<30" else (0, None)


def recoverable(values: dict, marks: dict, relations: list, min_cell: int = MIN_CELL, first_only: bool = False, per: dict | None = None) -> list[str]:
    """values: shown cells only need to be present. relations: [total_id, [part_ids]]. Returns hidden ids with one possible value."""
    hidden = sorted(marks)
    col = {c: i for i, c in enumerate(hidden)}
    rows, rhs = [], []
    for total, parts in relations:
        row, const = np.zeros(len(hidden)), 0.0
        for cell, sign in [(total, 1)] + [(p, -1) for p in parts]:
            if cell in col:
                row[col[cell]] += sign
            else:
                const -= sign * values[cell]
        if row.any():
            rows.append(row)
            rhs.append(const)
    bounds = [_bounds(marks[c], min_cell, (per or {}).get(c, 1)) for c in hidden]
    a_eq, b_eq = (np.array(rows), np.array(rhs)) if rows else (None, None)
    # every solution of one problem is feasible for all cells, so it also widens the range seen for the others
    low, high = np.full(len(hidden), np.inf), np.full(len(hidden), -np.inf)

    def free(i: int) -> bool:
        return np.isfinite(low[i]) and math.ceil(low[i] - 1e-6) < math.floor(high[i] + 1e-6)

    bad = []
    for i, cell in enumerate(hidden):
        obj = np.zeros(len(hidden))
        obj[i] = 1
        for sign in (1, -1):
            if free(i):
                break
            res = linprog(sign * obj, A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs")
            if res.status == 3:  # unbounded: not recoverable
                high[i] = np.inf
                low[i] = min(low[i], 0)
                break
            if res.status != 0:
                raise ValueError(f"relations are inconsistent (solver status {res.status})")
            low, high = np.minimum(low, res.x), np.maximum(high, res.x)
        unbounded = high[i] == np.inf
        if not unbounded and not free(i):
            bad.append(cell)
            if first_only:
                break
    return bad


def suppress(values: dict, relations: list, min_cell: int = MIN_CELL, fixed: tuple = (), loans: dict | None = None,
             per: dict | None = None) -> dict:
    """Return {cell_id: "<30" | "s"}. First every cell with 1..min_cell-1 distinct loans (`loans`, default: the value itself), then
    further cells until none is recoverable, then every further cell that turns out not to be needed is shown again.
    `fixed` cells are public knowledge and are never hidden."""
    for total, parts in relations:
        if values[total] != sum(values[p] for p in parts):
            raise ValueError(f"relation does not hold for total cell {total}")
    fixed = set(fixed)
    loans = loans or {}
    marks = {c: "<30" for c, v in values.items() if 0 < loans.get(c, v) < min_cell}
    if fixed & set(marks):
        raise ValueError("a public cell holds a small count")
    totals = {t for t, _ in relations}
    # a cell that follows from public cells alone is public too: hiding it would protect nothing
    grew = True
    while grew:
        grew = False
        for total, parts in relations:
            unknown = [c for c in (total, *parts) if c not in fixed]
            if len(unknown) == 1 and unknown[0] not in marks:
                fixed.add(unknown[0])
                grew = True
    while bad := recoverable(values, marks, relations, min_cell, per=per):
        def usable(c: str, shown=marks) -> bool:
            return c not in shown and c not in fixed

        def candidates(touching: set) -> list:
            return [c for t, parts in relations if touching & {t, *parts} for c in (t, *parts) if usable(c)]

        cand = candidates({bad[0]}) or candidates(set(bad)) or candidates(set(marks)) or [c for c in values if usable(c)]
        if not cand:
            raise ValueError(f"cannot protect suppressed cell(s): {', '.join(bad[:5])}")
        marks[min(cand, key=lambda c: (values[c] == 0, c in totals, values[c], c))] = "s"
    for c in sorted((c for c, m in marks.items() if m == "s"), key=lambda c: (c not in totals, -values[c], c)):
        trial = {k: m for k, m in marks.items() if k != c}
        if not recoverable(values, trial, relations, min_cell, first_only=True, per=per):
            marks = trial
    return marks


def make(values: dict, relations: list, tables: list, min_cell: int = MIN_CELL, fixed: tuple = (), loans: dict | None = None,
         per: dict | None = None) -> dict:
    loans, per = loans or {}, per or {}
    marks = suppress(values, relations, min_cell, fixed, loans, per)
    cells = {c: {"v": None, "m": marks[c]} if c in marks else {"v": int(v), "m": None} for c, v in values.items()}
    # only shown cells carry their loan count (it is at least min_cell); a hidden cell must not leak one
    return {"min_cell": min_cell, "cells": cells, "relations": relations, "tables": tables,
            "loans": {c: int(loans[c]) for c in loans if c not in marks and loans[c] != values[c]},
            "per": {c: k for c, k in per.items() if k != 1 and c in marks}}


def check(pub: dict) -> list[str]:
    """Rules a published file must satisfy. Empty list = fine."""
    n, cells, out = pub["min_cell"], pub["cells"], []
    if n < MIN_CELL:
        out.append(f"min_cell {n} is below {MIN_CELL}")
    for cid, c in cells.items():
        if c["m"] is None and 0 < c["v"] and pub.get("loans", {}).get(cid, c["v"]) < n:
            out.append(f"{cid}: shows a cell with fewer than {n} loans")
        if c["m"] is not None and c["v"] is not None:
            out.append(f"{cid}: suppressed but its value is in the file")
    if out:
        return out
    values = {k: c["v"] for k, c in cells.items() if c["m"] is None}
    marks = {k: c["m"] for k, c in cells.items() if c["m"] is not None}
    for total, parts in pub["relations"]:
        if not ({total, *parts} & set(marks)) and values[total] != sum(values[p] for p in parts):
            out.append(f"{total}: shown cells do not add up")
    return out + [f"{c}: recoverable from totals or margins" for c in recoverable(values, marks, pub["relations"], n, per=pub.get("per"))]


PROJECT_FIELDS = {"loans": int, "loan_months": int, "data_release": str}


def check_project(obj: dict) -> list[str]:
    """project.json holds the size of the data set and its release, nothing else. Empty list = fine."""
    if set(obj) != set(PROJECT_FIELDS):
        return [f"fields must be exactly {sorted(PROJECT_FIELDS)}"]
    out = [f"{k}: must be {t.__name__}" for k, t in PROJECT_FIELDS.items() if type(obj[k]) is not t]
    return out or [f"{k}: fewer than {MIN_CELL}" for k, t in PROJECT_FIELDS.items() if t is int and obj[k] < MIN_CELL]


def text(pub: dict, cell) -> str:
    """Render one table entry. A rate is shown only when both of its cells are shown."""
    if isinstance(cell, str):
        return cell
    if "rate" in cell:
        num, den = (pub["cells"][c] for c in cell["rate"])
        return "s" if num["m"] or den["m"] or not den["v"] else f"{100.0 * num['v'] / den['v']:.3f}"
    c = pub["cells"][cell["cell"]]
    return c["m"] or str(c["v"])


def render(pub: dict) -> str:
    out = ["# Phase 1 checks", "",
           f"`<30`: a count that covers 1 to {pub['min_cell'] - 1} distinct loans. "
           "`s`: hidden so that no `<30` cell can be recovered from totals or margins.", ""]
    for t in pub["tables"]:
        out += [f"## {t['title']}", "", *([t["note"], ""] if t.get("note") else [])]
        out += ["| " + " | ".join(t["columns"]) + " |", "|" + "---|" * len(t["columns"])]
        out += ["| " + " | ".join(text(pub, c) for c in row) + " |" for row in t["rows"]]
        out.append("")
    return "\n".join(out)
