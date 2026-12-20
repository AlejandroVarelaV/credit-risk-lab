"""The title rules of the figures and the state map publication, on made-up counts."""
import re

import pytest
import yaml

from crl import explain, figure_data, publish
from crl.viz import charts


def heatmap(first: dict, second: dict) -> dict:
    """A two-panel publication from {from state: [counts per destination]}."""
    to = [*figure_data.FROM_STATES, "prepaid", "liquidated"]
    cells, panels = {}, []
    for period, data in (("P1", first), ("P2", second)):
        rows = []
        for start in figure_data.FROM_STATES:
            ids = [f"{period}.{start}.{t}" for t in to]
            for cid, v in zip(ids, data[start], strict=True):
                cells[cid] = {"v": v, "m": None if v is not None else "s"}
            total = f"{period}.{start}.all"
            cells[total] = {"v": sum(v or 0 for v in data[start]), "m": None}
            rows.append({"from": start, "total": total, "cells": ids})
        panels.append({"period": period, "rows": rows})
    return {"cells": cells, "figure": {"panels": panels, "to": to}}


FLAT = [50, 10, 10, 10, 10, 10]


def test_roll_title_takes_the_largest_gap_outside_the_current_row():
    base = {s: FLAT for s in figure_data.FROM_STATES}
    early = base | {"current": [0, 100, 0, 0, 0, 0], "60": [40, 10, 10, 50, 10, 10]}
    title = figure_data.roll_title(heatmap(early, base))
    assert title == "Loans 60 days late moved to 90+ days late more often in P1 (38%) than in P2 (10%)"


def test_roll_title_skips_a_hidden_cell():
    base = {s: FLAT for s in figure_data.FROM_STATES}
    early = base | {"30": [None, 10, 10, 30, 10, 10]}
    assert figure_data.largest_gap(heatmap(early, base))[2] != "current"


def test_roll_title_words_for_staying_and_returning():
    base = {s: FLAT for s in figure_data.FROM_STATES}
    stay = base | {"30": [50, 90, 0, 0, 0, 0]}
    assert "30 days late stayed 30 days late" in figure_data.roll_title(heatmap(stay, base))
    back = base | {"90+": [95, 5, 0, 0, 0, 0]}
    assert "90+ days late returned to current more often" in figure_data.roll_title(heatmap(back, base))


def test_curve_title_uses_the_post_crisis_range():
    at36 = {2005: 3.0, 2007: 9.0, 2009: 1.2, 2013: 0.8, 2016: 1.0}
    assert figure_data.curve_title(at36) == ("2007 was the worst vintage: 9.0% of its loans had defaulted by month 36, "
                                             "against 0.8% to 1.2% for 2009-2016")
    assert figure_data.curve_title({2007: 9.0}).endswith("by month 36")


def test_table_title_compares_crisis_with_post_crisis_and_leaves_the_rest_out():
    title, left_out = figure_data.table_comparison({2005: (100, 50), 2006: (100, 8), 2008: (300, 16), 2009: (100, 1), 2016: (100, 2)})
    assert title == "2006-2008 loans defaulted within 36 months at 6.0%, against 1.5% for 2009-2016"
    assert left_out == [2005]
    assert figure_data.table_comparison({2007: (100, 8)}) == (None, [])


def rows(counts: dict) -> list[tuple]:
    return [(state, 2007, n, k, n, k) for state, (n, k) in counts.items()]


COUNTS = {"CA": (5000, 500), "FL": (4000, 600), "NV": (1000, 200), "TX": (3000, 90), "VT": (200, 12), "WY": (100, 25), "GU": (20, 2)}


def test_state_map_publishes_nothing_about_grey_states():
    pub = figure_data.state_map(rows(COUNTS), yaml.safe_load(figure_data.TILES.read_text()))
    assert publish.check(pub) == []
    by_code = {s["code"]: s for s in pub["figure"]["states"]}
    for code in ("VT", "WY", "GU"):
        assert figure_data.state_rate(pub, by_code[code]) is None
        assert by_code[code]["loans"] is None and not any(c.startswith(f"s.{code}.") for c in pub["cells"])
    assert figure_data.state_rate(pub, by_code["NV"]) == 20.0 and figure_data.state_rate(pub, by_code["TX"]) == 3.0
    assert not any(c["m"] for c in pub["cells"].values())
    assert pub["title"].startswith("Nevada (20.0%), Florida (15.0%) and California (10.0%)")
    assert "against 10.7% nationally" in pub["title"]


@pytest.mark.parametrize("small", [{"VT": (200, 12)}, {"VT": (200, 29), "WY": (100, 29)}], ids=["one small state", "rest at its ceiling"])
def test_a_lone_or_pinned_rest_takes_another_state_with_it(small):
    pooled = {s: list(v) for s, v in ({"CA": (5000, 500), "TX": (3000, 90)} | small).items()}
    own, rest = figure_data.split_states(pooled, {s: {} for s in pooled})
    assert own == ["CA"] and set(rest) == {"TX", *small}


def test_tiles_do_not_overlap():
    tiles = yaml.safe_load(figure_data.TILES.read_text())
    assert len({(t["row"], t["col"]) for t in tiles.values()}) == len(tiles) == 54


def test_an_unknown_state_code_stops_the_build():
    try:
        figure_data.state_map(rows({"ZZ": (100, 50)}), {})
    except ValueError as error:
        assert "ZZ" in str(error)
    else:
        raise AssertionError("no error")


def test_figures_show_one_neutral_mark():
    source = (charts.VIZ / "charts.py").read_text()
    assert '"<30"' not in source and 'or "s"' not in source


def test_explanation_page_shows_code_not_backticks():
    assert explain.md("a `loan_id` <x>") == "a <code>loan_id</code> &lt;x&gt;"
    page = re.sub(r"<style>.*?</style>|<svg.*?</svg>", "", explain.OUT.read_text(), flags=re.S) if explain.OUT.exists() else ""
    assert "`" not in page
