"""Publication with primary and complementary suppression. Every published count is a named cell, every margin a declared relation.

The threshold counts DISTINCT LOANS. A cell whose unit is a loan-quarter, an episode or a transition may hold more rows than loans:
`loans` gives the distinct loans of each cell and `per` how many rows one loan can contribute to it.

Attacker model: a cell marked "<30" has 1..29 loans, so 1..29*per rows; a cell marked "s" (hidden only to protect another one) is known
to be >= 0. A hidden cell is recoverable if the relations and the shown cells leave it a single possible integer value.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

from crl import config

MIN_CELL = 30
MACRO_PULL = config.ROOT / "data" / "macro" / "macro_pull.json"                  # written by the macro pull, not in git
MACRO_PROVENANCE = config.ROOT / "reports" / "json" / "macro_provenance.json"    # its publishable part, tracked
PMMS_SERIES = ("MORTGAGE15US", "MORTGAGE30US")


def _bounds(mark: str, min_cell: int, per: int = 1) -> tuple:
    return (1, (min_cell - 1) * per) if mark == "<30" else (0, None)


def recoverable(values: dict, marks: dict, relations: list, min_cell: int = MIN_CELL, first_only: bool = False, per: dict | None = None,
                only: set | None = None) -> list[str]:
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
        if only is not None and cell not in only:
            continue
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


def determined(values: dict, public: set, relations: list) -> set:
    """Non-public cells whose value follows from the public ones by the equations alone (unit vector in the row space)."""
    cols = sorted({c for t, parts in relations for c in (t, *parts)} - public)
    rows = [[(c == t) - (c in parts) for c in cols] for t, parts in relations if set(cols) & {t, *parts}]
    if not rows:
        return set()
    _, s, vt = np.linalg.svd(np.array(rows, float), full_matrices=False)
    basis = vt[: int((s > 1e-9).sum())]
    return {c for i, c in enumerate(cols) if (basis[:, i] ** 2).sum() > 1 - 1e-9}


def keepable(values: dict, relations: list, wanted: tuple, fixed: set, protected: dict, min_cell: int, per: dict | None) -> set:
    """`fixed` plus every cell of `wanted`, taken in order, that can stay visible: no protected cell becomes recoverable even when every
    cell not yet kept is hidden. `protected`: {cell: mark} of the cells that must stay hidden."""
    kept = set(fixed)
    for c in wanted:
        if c in kept or c in protected:
            continue
        marks = {k: protected.get(k, "s") for k in values if k not in kept and k != c}
        if not recoverable(values, marks, relations, min_cell, first_only=True, per=per, only=set(protected)):
            kept.add(c)
    return kept


def suppress(values: dict, relations: list, min_cell: int = MIN_CELL, fixed: tuple = (), loans: dict | None = None,
             per: dict | None = None, hidden: dict | None = None, prefer: tuple | dict = (), keep: tuple = ()) -> dict:
    """Return {cell_id: "<30" | "s"}.
    `hidden`: cells already hidden by an earlier publication, with its marks; they stay hidden and protected. `prefer`: cells to keep
    visible if any other choice
    protects the small ones (a preference, never a requirement); a dict {cell: rank} keeps the higher ranks
    in preference to the lower. First every cell with 1..min_cell-1 distinct loans (`loans`, default: the value itself), then
    further cells until none is recoverable, then every further cell that turns out not to be needed is shown again.
    `fixed` cells are public knowledge and are never hidden."""
    for total, parts in relations:
        if values[total] != sum(values[p] for p in parts):
            raise ValueError(f"relation does not hold for total cell {total}")
    fixed, hidden = set(fixed), hidden or {}
    rank = dict(prefer) if isinstance(prefer, dict) else {c: 1 for c in prefer}
    loans = loans or {}
    marks = {c: "<30" for c, v in values.items() if 0 < loans.get(c, v) < min_cell}
    marks.update(hidden)
    if fixed & set(marks):
        raise ValueError("a public cell holds a small count")
    if keep:
        fixed = keepable(values, relations, keep, fixed, dict(marks), min_cell, per)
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
    if hidden:
        # with an earlier publication in the system, public cells can pin a cell through a chain of equations, not only through one
        known = determined(values, fixed, relations)
        if leaked := sorted(known & set(marks)):
            raise ValueError(f"already recoverable from public cells: {', '.join(leaked[:5])}")
        fixed |= known
    while bad := recoverable(values, marks, relations, min_cell, per=per):
        def usable(c: str, shown=marks) -> bool:
            return c not in shown and c not in fixed

        def candidates(touching: set) -> list:
            return [c for t, parts in relations if touching & {t, *parts} for c in (t, *parts) if usable(c)]

        cand = candidates({bad[0]}) or candidates(set(bad)) or candidates(set(marks)) or [c for c in values if usable(c)]
        if not cand:
            raise ValueError(f"cannot protect suppressed cell(s): {', '.join(bad[:5])}")
        marks[min(cand, key=lambda c: (rank.get(c, 0), values[c] == 0, c in totals, values[c], c))] = "s"
    for c in sorted((c for c, m in marks.items() if m == "s" and c not in hidden), key=lambda c: (-rank.get(c, 0), c not in totals, -values[c], c)):
        trial = {k: m for k, m in marks.items() if k != c}
        if not recoverable(values, trial, relations, min_cell, first_only=True, per=per):
            marks = trial
    return marks


def make(values: dict, relations: list, tables: list, min_cell: int = MIN_CELL, fixed: tuple = (), loans: dict | None = None,
         per: dict | None = None, hidden: dict | None = None, prefer: tuple | dict = (), keep: tuple = ()) -> dict:
    loans, per = loans or {}, per or {}
    marks = suppress(values, relations, min_cell, fixed, loans, per, hidden, prefer, keep)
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


def macro_provenance(meta: dict) -> dict:
    """Where the PMMS rates came from and how they compare with FRED: the fields of the pull metadata that the README and the validation report quote."""
    added = meta.get("added_series", {})
    series = {s: {"source": added.get(s, {}).get("source", "FRED"), "pull_date": added.get(s, {}).get("pull_date", meta.get("pull_date"))}
              for s in PMMS_SERIES}
    fc = meta.get("fred_check")
    if fc:
        fc = {"date": fc["date"], "series": {s: {"reachable": x["reachable"], "shared_dates": x.get("shared_dates"),
                                                 "max_abs_difference": x.get("max_abs_difference")} for s, x in fc["series"].items()}}
    return {"series": series, "fred_check": fc or None}


def check_macro_provenance(obj: dict) -> list[str]:
    """macro_provenance.json holds the two PMMS series and the FRED comparison, nothing else. Empty list = fine."""
    if set(obj) != {"series", "fred_check"}:
        return ["fields must be exactly ['fred_check', 'series']"]
    fc = obj["fred_check"]
    if set(obj["series"]) != set(PMMS_SERIES) or any(set(x) != {"source", "pull_date"} for x in obj["series"].values()):
        return ["series: must be the two PMMS series with source and pull_date"]
    if fc is None:
        return []
    fields = {"reachable", "shared_dates", "max_abs_difference"}
    if set(fc) != {"date", "series"} or not set(fc["series"]) <= set(PMMS_SERIES) or any(set(x) != fields for x in fc["series"].values()):
        return ["fred_check: must be a date and, per PMMS series, reachable, shared_dates and max_abs_difference"]
    return []


def write_macro_provenance(source: Path = MACRO_PULL, target: Path = MACRO_PROVENANCE) -> bool:
    """Publish from the pull metadata when it exists. Without it (a clean checkout) the tracked file is left as it is."""
    if not source.exists():
        return False
    obj = macro_provenance(json.loads(source.read_text()))
    if problems := check_macro_provenance(obj):
        raise ValueError("; ".join(problems))
    config.dump_json(target, obj)
    return True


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


def amounts_hidden(values: dict, hidden: set, relations: list) -> set:
    """Additive amounts (dollars) published beside counts. `hidden`: cells whose count is suppressed, so their amount is too. A hidden
    amount is recoverable when the relations pin it down (its unit vector lies in the row space over the unknown amounts); further
    amounts are hidden until none is. Cells that count nothing hold a known amount of 0 and are never unknowns."""
    unknown = {c for c in hidden if c in values and values[c] != 0}
    rels = [(t, parts) for t, parts in relations if all(c in values for c in (t, *parts))]
    while True:
        cols = sorted(unknown)
        rows = [[(c == t) - (c in parts) for c in cols] for t, parts in rels if unknown & {t, *parts}]
        if not cols or not rows:
            return unknown
        a = np.array(rows, float)
        _, s, vt = np.linalg.svd(a, full_matrices=False)
        basis = vt[: int((s > 1e-9).sum())]
        bad = [c for i, c in enumerate(cols) if (basis[:, i] ** 2).sum() > 1 - 1e-9]
        if not bad:
            return unknown
        cand = [c for t, parts in rels if bad[0] in (t, *parts) for c in (t, *parts) if c not in unknown and values[c] != 0]
        if not cand:
            raise ValueError(f"cannot protect the amount of {bad[0]}")
        unknown.add(min(cand, key=lambda c: (values[c], c)))


if __name__ == "__main__":
    name = MACRO_PROVENANCE.relative_to(config.ROOT)
    print(f"published {name}" if write_macro_provenance() else f"no {MACRO_PULL.relative_to(config.ROOT)}: {name} left as it is")
