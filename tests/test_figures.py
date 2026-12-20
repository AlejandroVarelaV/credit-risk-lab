"""The chart pipeline on the fixture: published data keeps the suppression rule, and every figure renders from it."""
import pytest

from crl import figure_data, publish
from crl.viz import charts


@pytest.fixture(scope="module")
def built(fx, tmp_path_factory):
    out = tmp_path_factory.mktemp("figs")
    return out, figure_data.build("fixture", out, root=fx)


def test_figure_data_keeps_the_rule(built):
    out, pubs = built
    assert sorted(pubs) == sorted(charts.NAMES)
    for name, pub in pubs.items():
        assert publish.check(pub) == []
        assert pub["title"] and pub["alt"]
        assert (out / f"{name}.json").stat().st_size < 1_000_000


def test_figures_render_as_svg_and_png(built, tmp_path):
    written = charts.render(built[0], tmp_path)
    assert len(written) == 3 * len(charts.NAMES) and all(p.stat().st_size > 1000 for p in written)


@pytest.mark.parametrize("cum", [
    [0, 1, 2, 3, 40, 41, 42, 80, 81, 200, 201, 202, 203],
    [0] * 30 + [10, 20, 31, 32] + [70] * 20 + [75] * 10,
    list(range(0, 400, 7)),
], ids=["jumps", "flat then small steps", "steady"])
def test_curve_points_never_isolate_a_small_group(cum):
    kept = figure_data.curve_points(cum)
    values = [0] + [cum[m] for m in kept]
    for before, after in zip(values, values[1:], strict=False):
        assert after - before == 0 or after - before >= publish.MIN_CELL
    if len(cum) > figure_data.HORIZON:
        assert figure_data.HORIZON in kept
