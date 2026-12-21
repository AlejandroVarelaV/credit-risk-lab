"""Phase 3 figures, drawn from reports/json/lgd_{distribution,ltv,by_year,resolution}.json only (suppressed cells are never drawn).

  python -m crl.viz.charts_lgd [--profile real]        -> reports/figures/lgd_<name>_{dark,light}.svg and lgd_<name>.png
"""
from __future__ import annotations

import argparse

import numpy as np

from crl import config, publish
from crl.lgd import realised
from crl.viz import charts
from crl.viz.charts import Style, canvas, style_axes

NAMES = ["lgd_distribution", "lgd_ltv", "lgd_by_year", "lgd_resolution"]
BAR_LABELS = ["none", *[f"{10 * i}-{10 * i + 10}%" for i in range(10)], "over 100%"]


def v(pub: dict, cid: str):
    return pub["cells"][cid]["v"]


def legend(s: Style, ax, **kw) -> None:
    leg = ax.legend(frameon=False, prop=s.f(10), **kw)
    for t in leg.get_texts():
        t.set_color(s.c["text"])


def percent_axis(ax) -> None:
    ax.yaxis.set_major_formatter(lambda t, _: f"{100 * t:.0f}%")


def distribution(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 6.0, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.08, bottom + 0.14, 0.89, top - bottom - 0.14])
    n = v(pub, fg["total"])
    for i, cid in enumerate(fg["bins"]):
        if n and v(pub, cid) is not None and v(pub, cid) >= publish.MIN_CELL:
            share = v(pub, cid) / n
            ax.bar(i, share, color=s.c["accent"] if i == 0 else s.c["series"][0], width=0.8)
            ax.text(i, share, f"{100 * share:.0f}%" if share >= 0.095 else f"{100 * share:.1f}%", ha="center", va="bottom", color=s.c["text"],
                    fontproperties=s.f(10))
        else:
            ax.text(i, 0.005, "·", ha="center", va="bottom", color=s.c["muted"], fontproperties=s.f(14))
    ax.set_xticks(range(len(BAR_LABELS)), BAR_LABELS, rotation=45, ha="right")
    ax.set_xlim(-0.6, len(BAR_LABELS) - 0.4)
    percent_axis(ax)
    style_axes(s, ax)
    ax.set_xlabel("Loss given default, share of the balance at default", color=s.c["muted"], fontproperties=s.f(11))
    return fig


def ltv(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 8.2, pub["title"], pub["subtitle"], pub["note"])
    x = np.arange(len(fg["labels"]))
    highest = max((max(r["realised_ci"][1], r["model_ci"][1], r["benchmark"]) for p in fg["panels"] for r in p["rows"] if r), default=1.0)
    height = (top - bottom - 0.2) / 2
    for k, panel in enumerate(fg["panels"]):
        ax = fig.add_axes([0.08, top - 0.05 - (k + 1) * height - k * 0.07, 0.89, height])
        shown = [(i, r) for i, r in enumerate(panel["rows"]) if r]
        if shown:
            i = np.array([i for i, _ in shown])
            real = np.array([r["realised"] for _, r in shown])
            model = np.array([r["model"] for _, r in shown])
            ax.bar(i, real, width=0.66, color=s.c["faded"], label="realised")
            ax.errorbar(i - 0.17, real, yerr=np.abs(np.array([r["realised_ci"] for _, r in shown]).T - real), fmt="none", ecolor=s.c["text"], lw=1)
            ax.errorbar(i + 0.1, model, yerr=np.abs(np.array([r["model_ci"] for _, r in shown]).T - model), fmt="o", color=s.c["series"][0],
                        ms=7, lw=1.4, label="two-stage model")
            ax.plot(i + 0.27, [r["benchmark"] for _, r in shown], linestyle="none", marker="D", ms=6, color=s.c["series"][1], label="LTV benchmark")
        for i in set(x) - {i for i, _ in shown}:
            ax.text(i, 0.01, "·", ha="center", color=s.c["muted"], fontproperties=s.f(14))
        ax.set_xticks(x, fg["labels"])
        ax.set_xlim(-0.6, len(x) - 0.4)
        ax.set_ylim(0, highest * 1.1)
        percent_axis(ax)
        ax.grid(axis="y", color=s.c["grid"], lw=0.8)
        ax.set_axisbelow(True)
        style_axes(s, ax)
        ax.set_title(panel["label"], loc="left", color=s.c["accent"], fontproperties=s.f(12.5, s.head))
        if k == 0:
            legend(s, ax, loc="upper left")
    fig.text(0.525, bottom + 0.01, "Updated loan-to-value at default, percent", ha="center", color=s.c["muted"], fontproperties=s.f(11))
    return fig


def by_year(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 7.0, pub["title"], pub["subtitle"], pub["note"])
    rows = fg["rows"]
    years = [r["year"] for r in rows]
    cure = [None if v(pub, r["cured"]) is None or v(pub, r["all"]) is None or v(pub, r["all"]) < publish.MIN_CELL
            else v(pub, r["cured"]) / v(pub, r["all"]) for r in rows]
    panels = [("Mean loss per default", [("realised", [r["realised"] for r in rows], s.c["accent"], "-"),
                                          ("two-stage model", [r["model"] for r in rows], s.c["series"][0], "--")]),
              ("Share of default episodes that cured", [("cured", cure, s.c["series"][1], "-")])]
    height = (top - bottom - 0.2) / 2
    down = fg["downturn_years"]
    for k, (name, lines) in enumerate(panels):
        ax = fig.add_axes([0.08, top - 0.04 - (k + 1) * height - k * 0.09, 0.89, height])
        ax.axvspan(min(down) - 0.5, max(down) + 0.5, color=s.c["grid"], alpha=0.6, lw=0)
        for label, values, colour, style in lines:
            y = np.array([np.nan if (value is None or year == 2013) else value for year, value in zip(years, values, strict=True)], "float64")
            # 2013 is in no sample: break the line there
            xs, ys = np.array(years, "float64"), y
            if 2013 not in years:
                at = int(np.searchsorted(xs, 2013))
                xs, ys = np.insert(xs, at, 2013), np.insert(ys, at, np.nan)
            ax.plot(xs, ys, color=colour, lw=2.2, linestyle=style, marker="o", ms=4.5, label=label)
        ax.set_xticks(years, [str(y) for y in years])
        ax.set_xlim(min(years) - 0.5, max(years) + 0.5)
        ax.set_ylim(bottom=0)
        percent_axis(ax)
        ax.grid(axis="y", color=s.c["grid"], lw=0.8)
        ax.set_axisbelow(True)
        style_axes(s, ax)
        ax.set_title(name, loc="left", color=s.c["accent"], fontproperties=s.f(12, s.head))
        if len(lines) > 1:
            legend(s, ax, loc="upper right")
    return fig


def resolution(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 6.0, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.08, bottom + 0.08, 0.89, top - bottom - 0.08])
    x = np.arange(len(fg["labels"]))
    for k, series in enumerate(fg["series"]):
        n, labelled = v(pub, series["total"]), False
        for i, cid in enumerate(series["bins"]):
            at = x[i] - 0.2 + 0.4 * k
            if n and v(pub, cid) is not None and v(pub, cid) >= publish.MIN_CELL:
                ax.bar(at, v(pub, cid) / n, width=0.38, color=s.c["accent" if k == 0 else "faded"], label=None if labelled else series["label"])
                labelled = True
            else:
                ax.text(at, 0.005, "·", ha="center", va="bottom", color=s.c["muted"], fontproperties=s.f(14))
    ax.set_xticks(x, fg["labels"])
    percent_axis(ax)
    ax.grid(axis="y", color=s.c["grid"], lw=0.8)
    ax.set_axisbelow(True)
    style_axes(s, ax)
    legend(s, ax, loc="upper right")
    ax.set_xlabel("Months from default to liquidation", color=s.c["muted"], fontproperties=s.f(11))
    return fig


charts.DRAW.update({"lgd_distribution": distribution, "lgd_ltv": ltv, "lgd_by_year": by_year, "lgd_resolution": resolution})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    profile = ap.parse_args().profile
    out = config.ROOT / "reports" / "figures" if profile == "real" else config.paths(profile)["base"] / "reports" / "figures"
    for path in charts.render(realised.out_dir(profile), out, NAMES):
        print(path)
