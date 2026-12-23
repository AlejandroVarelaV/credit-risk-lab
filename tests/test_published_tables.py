"""Every table file under reports/ keeps the suppression rule, including recovery from totals and margins."""
import json

import pytest

from crl import config, publish, readme
from crl.pd import report_text

REPORTS = config.ROOT / "reports"
PROJECT = REPORTS / "json" / "project.json"  # not a table or figure: it has its own schema test below
PROVENANCE = publish.MACRO_PROVENANCE  # facts about the macro pull, not a table or figure: it has its own schema tests below
PUBLICATIONS = sorted(p for p in (REPORTS / "json").glob("*.json") if p not in (PROJECT, PROVENANCE))


@pytest.mark.parametrize("path", PUBLICATIONS, ids=lambda p: p.name)
def test_published_table_keeps_the_rule(path):
    assert publish.check(json.loads(path.read_text())) == []


def load(path):
    return json.loads(path.read_text())


def test_every_report_file_is_covered():
    """A table or figure written by hand would escape the check: only publications and their renderings may exist."""
    assert PUBLICATIONS, "no publication found"
    # the validation report is a document written by src/crl/ecl/report.py from the publications and nothing else (see test_the_validation_report below)
    allowed = {*PUBLICATIONS, PROJECT, PROVENANCE, REPORTS / "validation_report.html", REPORTS / "validation_report.pdf"}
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


def test_macro_provenance_schema():
    assert publish.check_macro_provenance(load(PROVENANCE)) == []
    assert publish.check_macro_provenance({**load(PROVENANCE), "rows": 1})


@pytest.mark.skipif(not publish.MACRO_PULL.exists(), reason="no macro pull on this machine to compare the tracked provenance with")
def test_macro_provenance_is_current():
    assert load(PROVENANCE) == publish.macro_provenance(load(publish.MACRO_PULL))


def test_publishing_without_a_pull_keeps_the_tracked_provenance(tmp_path):
    target = tmp_path / "macro_provenance.json"
    target.write_text("kept")
    assert not publish.write_macro_provenance(tmp_path / "absent.json", target)
    assert target.read_text() == "kept"


def test_reports_fail_without_the_provenance_file(tmp_path, monkeypatch):
    monkeypatch.setattr(publish, "MACRO_PROVENANCE", tmp_path / "absent.json")
    with pytest.raises(SystemExit, match="missing"):
        report_text.pmms_facts()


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


def test_a_cell_pinned_by_public_values_through_two_equations_is_shown():
    # t is public and hidden d1 + d2 = t; y = y1 + y2 with y1 = d1 and y2 = d2, so y is public although no single equation says so
    values = {"t": 200, "d1": 80, "d2": 120, "y1": 80, "y2": 120, "y": 200, "rest": 500, "all": 700}
    relations = [["t", ["d1", "d2"]], ["d1", ["y1"]], ["d2", ["y2"]], ["y", ["y1", "y2"]], ["all", ["y", "rest"]]]
    marks = publish.suppress(values, relations, fixed=("t", "all"), hidden={"d1": "s", "d2": "s"})
    assert "y" not in marks and "rest" not in marks and {"d1", "d2", "y1", "y2"} <= set(marks)
    assert publish.recoverable(values, marks, relations) == []


def test_a_hidden_cell_that_public_values_already_give_away_is_an_error():
    values = {"t": 200, "d": 200}
    with pytest.raises(ValueError, match="recoverable|cannot|public"):
        publish.suppress(values, [["t", ["d"]]], fixed=("t",), hidden={"d": "s"})


def test_wanted_cells_stay_visible_when_protection_can_go_elsewhere():
    # one small part per group: by size the solver would hide the small neighbours, but it must find protection without hiding the totals asked for
    values = {"a": 5, "b": 40, "c": 100, "t": 145, "d": 50, "e": 60, "u": 110, "all": 255}
    relations = [["t", ["a", "b", "c"]], ["u", ["d", "e"]], ["all", ["t", "u"]]]
    marks = publish.suppress(values, relations, keep=("all", "t", "c", "b"))
    assert not {"all", "t", "c"} & set(marks)          # b cannot stay as well: a would follow from t - b - c
    assert "a" in marks and "b" in marks
    assert publish.recoverable(values, marks, relations) == []


def test_the_validation_report_holds_no_loan_identifier_and_only_published_numbers():
    import re

    html = (REPORTS / "validation_report.html").read_text()
    assert not re.search(r"(?<![A-Za-z0-9])[A-Z]\d{2}Q[1-4]\d{5,}(?![A-Za-z0-9])", html)
    assert (REPORTS / "validation_report.pdf").read_bytes().startswith(b"%PDF")
    assert (REPORTS / "validation_report.pdf").stat().st_size < 3_000_000
