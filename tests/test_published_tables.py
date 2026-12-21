"""Every table file under reports/ keeps the suppression rule, including recovery from totals and margins."""
import json

import pytest

from crl import config, publish, readme

REPORTS = config.ROOT / "reports"
PROJECT = REPORTS / "json" / "project.json"  # not a table or figure: it has its own schema test below
PUBLICATIONS = sorted(p for p in (REPORTS / "json").glob("*.json") if p != PROJECT)


@pytest.mark.parametrize("path", PUBLICATIONS, ids=lambda p: p.name)
def test_published_table_keeps_the_rule(path):
    assert publish.check(json.loads(path.read_text())) == []


def load(path):
    return json.loads(path.read_text())


def test_every_report_file_is_covered():
    """A table or figure written by hand would escape the check: only publications and their renderings may exist."""
    assert PUBLICATIONS, "no publication found"
    allowed = {*PUBLICATIONS, PROJECT}
    for p in PUBLICATIONS:
        if load(p).get("kind") == "results":
            continue  # data for the README and the explanation page: no rendering of its own, still rule-checked above
        if load(p)["tables"]:
            allowed.add(REPORTS / f"{p.stem}.md")
        else:
            allowed |= {REPORTS / "figures" / n for n in (f"{p.stem}_dark.svg", f"{p.stem}_light.svg", f"{p.stem}.png")}
    found = {p for p in REPORTS.rglob("*") if p.is_file() and p.relative_to(REPORTS).parts[0] != "explained"}
    assert found == allowed, sorted(str(p.relative_to(REPORTS)) for p in found ^ allowed)


@pytest.mark.parametrize("path", [p for p in PUBLICATIONS if load(p)["tables"]], ids=lambda p: p.name)
def test_rendering_matches_publication(path):
    assert (REPORTS / f"{path.stem}.md").read_text() == publish.render(load(path))


def test_project_json_schema():
    obj = load(PROJECT)
    assert publish.check_project(obj) == []
    assert list(obj) == ["loans", "loan_months", "data_release"]


@pytest.mark.parametrize("bad", [
    {"loans": 100, "loan_months": 200},
    {"loans": 100, "loan_months": 200, "data_release": "x", "tests": 1},
    {"loans": "100", "loan_months": 200, "data_release": "x"},
    {"loans": 5, "loan_months": 200, "data_release": "x"},
], ids=["missing", "extra field", "wrong type", "small count"])
def test_a_broken_project_file_is_rejected(bad):
    assert publish.check_project(bad)


def test_readme_is_generated_from_the_result_files():
    assert readme.README.read_text() == readme.build()


def test_one_small_part_gets_a_second_hidden_cell():
    values, relations = {"a": 5, "b": 100, "c": 200, "t": 305}, [["t", ["a", "b", "c"]]]
    marks = publish.suppress(values, relations)
    assert marks["a"] == "<30" and marks["b"] == "s"
    assert publish.recoverable(values, marks, relations) == []


def test_two_small_parts_pinned_by_their_sum_are_protected():
    values, relations = {"a": 1, "b": 1, "c": 200, "t": 202}, [["t", ["a", "b", "c"]]]
    marks = publish.suppress(values, relations)
    assert publish.recoverable(values, marks, relations) == [] and len(marks) == 3


def test_margins_of_a_two_way_table_are_followed():
    values = {"a": 5, "b": 40, "c": 50, "d": 60, "r1": 45, "r2": 110, "k1": 55, "k2": 100, "t": 155}
    relations = [["r1", ["a", "b"]], ["r2", ["c", "d"]], ["k1", ["a", "c"]], ["k2", ["b", "d"]], ["t", ["r1", "r2"]], ["t", ["k1", "k2"]]]
    marks = publish.suppress(values, relations)
    assert publish.recoverable(values, marks, relations) == [] and len(marks) >= 4


@pytest.mark.parametrize("cells", [
    {"a": {"v": 5, "m": None}, "b": {"v": 100, "m": None}, "t": {"v": 105, "m": None}},
    {"a": {"v": None, "m": "<30"}, "b": {"v": 100, "m": None}, "t": {"v": 105, "m": None}},
    {"a": {"v": 5, "m": "<30"}, "b": {"v": None, "m": "s"}, "t": {"v": 105, "m": None}},
], ids=["small count shown", "recoverable from the total", "value left in the file"])
def test_a_broken_publication_is_rejected(cells):
    assert publish.check({"min_cell": 30, "cells": cells, "relations": [["t", ["a", "b"]]], "tables": []})


def test_no_cell_is_hidden_without_need_and_public_cells_stay():
    values = {"a": 5, "b": 40, "c": 500, "d": 600, "r1": 45, "r2": 1100, "t": 1145}
    relations = [["r1", ["a", "b"]], ["r2", ["c", "d"]], ["t", ["r1", "r2"]]]
    marks = publish.suppress(values, relations, fixed=("t",))
    assert marks == {"a": "<30", "b": "s"}
