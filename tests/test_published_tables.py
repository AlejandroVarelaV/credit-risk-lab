"""Every table file under reports/ keeps the suppression rule, including recovery from totals and margins."""
import json

import pytest

from crl import config, phase1_checks, publish

REPORTS = config.ROOT / "reports"
PUBLICATIONS = sorted((REPORTS / "json").glob("*.json"))


@pytest.mark.parametrize("path", PUBLICATIONS, ids=lambda p: p.name)
def test_published_table_keeps_the_rule(path):
    assert publish.check(json.loads(path.read_text())) == []


def test_every_report_file_is_covered():
    """A table written by hand would escape the check: only publications and their renderings may exist."""
    assert PUBLICATIONS, "no publication found"
    allowed = set(PUBLICATIONS) | {REPORTS / f"{p.stem}.md" for p in PUBLICATIONS}
    found = {p for p in REPORTS.rglob("*") if p.is_file() and p.relative_to(REPORTS).parts[0] not in ("explained", "figures")}
    assert found <= allowed, sorted(str(p.relative_to(REPORTS)) for p in found - allowed)


@pytest.mark.parametrize("path", PUBLICATIONS, ids=lambda p: p.name)
def test_rendering_matches_publication(path):
    pub = json.loads(path.read_text())
    assert (REPORTS / f"{path.stem}.md").read_text() == publish.render(pub)


def test_readme_block_is_generated_from_the_publication():
    pub = json.loads(phase1_checks.JSON_PATH.read_text())
    assert phase1_checks.readme_block(pub, config.load_params("real")) in phase1_checks.README.read_text()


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
