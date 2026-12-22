"""Phase 4 figures, drawn from reports/json/ecl_{waterfall,migration,scenarios,grid}.json only (suppressed cells are never drawn).

  python -m crl.viz.charts_ecl [--profile real]        -> reports/figures/ecl_<name>_{dark,light}.svg and ecl_<name>.png
"""
from __future__ import annotations

import argparse

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgb
from matplotlib.patches import Rectangle

from crl import config
from crl.ecl.portfolio import json_dir
from crl.viz import charts
from crl.viz.charts import Style, canvas, contrast, style_axes

NAMES = ["ecl_waterfall", "ecl_migration", "ecl_scenarios", "ecl_grid"]


def millions(v: float) -> str:
    return rf"\${v / 1e6:,.1f} m"


def waterfall(s: Style, pub: dict):
    steps = pub["figure"]["steps"]
    fig, top, bottom = canvas(s, 9.6, 6.2, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.09, bottom + 0.12, 0.88, top - bottom - 0.12])
    level = 0.0
    for i, st in enumerate(steps):
        v = st["value"]
        if st["kind"] == "total":
            ax.bar(i, v, width=0.6, color=s.c["accent"])
            level = v
            ax.text(i, v, millions(v), ha="center", va="bottom", color=s.c["text"], fontproperties=s.f(11.5, s.bold))
        else:
            ax.bar(i, v, bottom=level, width=0.6, color=s.c["series"][1])
            ax.plot([i - 1 + 0.3, i - 0.3], [level, level], color=s.c["muted"], lw=1)
            ax.text(i, level + v, f"+{millions(v)}", ha="center", va="bottom", color=s.c["text"], fontproperties=s.f(11.5, s.bold))
            ax.text(i, level + v / 2, f"scenario ECL\n{millions(st['scenario_ecl'])}", ha="center", va="center",
                    color=s.c["background"] if contrast(s.c["background"], s.c["series"][1]) > contrast(s.c["text"], s.c["series"][1]) else s.c["text"],
                    fontproperties=s.f(9.5)) if v > 0.12 * max(x["value"] for x in steps) else None
            level += v
    ax.plot([len(steps) - 2 + 0.3, len(steps) - 1 - 0.3], [level, level], color=s.c["muted"], lw=1)
    ax.set_xticks(range(len(steps)), [st["label"] for st in steps])
    ax.set_ylim(0, max(x["value"] for x in steps if x["kind"] == "total") * 1.18)
    ax.yaxis.set_major_formatter(lambda t, _: rf"\${t / 1e6:,.0f} m")
    ax.grid(axis="y", color=s.c["grid"], lw=0.8)
    ax.set_axisbelow(True)
    style_axes(s, ax)
    return fig


def migration(s: Style, pub: dict):
    fg, cells = pub["figure"], pub["cells"]
    fig, top, bottom = canvas(s, 9.6, 6.6, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.09, bottom + 0.1, 0.62, top - bottom - 0.1])
    colours = {"1": s.c["series"][1], "2": s.c["accent"], "3": s.c["series"][0], "prepaid": s.c["faded"], "default_exit": s.c["series"][2],
               "other_exit": s.c["grid"], "no_record": s.c["grid"]}
    for k, o in enumerate(fg["origins"]):
        total = cells[f"mig.{o}.all"]["v"]
        bottom_ = 0.0
        for d in fg["destinations"]:
            c = cells[f"mig.{o}.{d}"]
            if c["m"] is not None or not total:
                continue
            share = c["v"] / total
            ax.bar(k, share, bottom=bottom_, width=0.6, color=colours[d], edgecolor=s.c["panel"], lw=1)
            if share >= 0.045:
                fill = to_hex(to_rgb(colours[d]))
                ax.text(k, bottom_ + share / 2, f"{100 * share:.0f}%", ha="center", va="center", fontproperties=s.f(10.5),
                        color=max((s.c["text"], s.c["background"], "#000000", "#ffffff"), key=lambda t: contrast(t, fill)))
            bottom_ += share
        if bottom_ < 0.995:
            ax.text(k, min(bottom_ + 0.01, 1.0), "·", ha="center", va="bottom", color=s.c["muted"], fontproperties=s.f(14))
    ax.set_xticks(range(len(fg["origins"])), [f"Stage {o}" for o in fg["origins"]])
    ax.set_ylim(0, 1.04)
    ax.yaxis.set_major_formatter(lambda t, _: f"{100 * t:.0f}%")
    ax.set_xlabel("Stage on 31 December 2017", color=s.c["muted"], fontproperties=s.f(11))
    style_axes(s, ax)
    for i, d in enumerate(reversed([d for d in fg["destinations"] if d != "no_record"])):
        y = 0.12 + i * 0.065
        fig.patches.append(Rectangle((0.74, bottom + 0.1 + y * (top - bottom - 0.1)), 0.02, 0.025, transform=fig.transFigure, facecolor=colours[d], edgecolor="none"))
        fig.text(0.77, bottom + 0.1 + y * (top - bottom - 0.1) + 0.012, "on 31 Dec 2018: " + fg["labels"][d] if d in ("1", "2", "3") else fg["labels"][d],
                 va="center", color=s.c["text"], fontproperties=s.f(10.5))
    return fig


def scenarios(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 7.4, pub["title"], pub["subtitle"], pub["note"])
    height = (top - bottom - 0.16) / 2
    hist = fg["history"]
    quarters = [r["quarter"] for r in hist] + [r["quarter"] for r in fg["paths"]["baseline"]]
    x = {q: i for i, q in enumerate(quarters)}
    for k, (key, label) in enumerate([("unemployment", "Unemployment rate, %"), ("hpi", "House price index (2000 Q1 = 100)")]):
        ax = fig.add_axes([0.09, top - 0.03 - (k + 1) * height - k * 0.1, 0.88, height])
        ax.plot([x[r["quarter"]] for r in hist], [r[key] for r in hist], color=s.c["muted"], lw=2, label="history")
        for j, name in enumerate(("baseline", "adverse", "severely_adverse")):
            pts = [hist[-1], *fg["paths"][name]]
            colour = [s.c["series"][1], s.c["accent"], s.c["series"][0]][j]
            ax.plot([x[r["quarter"]] for r in pts], [r[key] for r in pts], color=colour, lw=2.2, linestyle=["-", "--", "-."][j], label=fg["labels"][name])
        ticks = [i for q, i in x.items() if q.endswith("Q4")]
        ax.set_xticks(ticks, [q[:4] for q in quarters if q.endswith("Q4")])
        ax.axvline(x[hist[-1]["quarter"]], color=s.c["grid"], lw=1)
        ax.grid(axis="y", color=s.c["grid"], lw=0.8)
        ax.set_axisbelow(True)
        ax.set_title(label, loc="left", color=s.c["accent"], fontproperties=s.f(12, s.head))
        style_axes(s, ax)
        if k == 0:
            leg = ax.legend(frameon=False, prop=s.f(10), loc="upper left")
            for t in leg.get_texts():
                t.set_color(s.c["text"])
    return fig


def grid(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 7.0, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.13, bottom + 0.1, 0.84, top - bottom - 0.2])
    w = np.array(fg["weighted"]) / 1e6
    cmap = LinearSegmentedColormap.from_list("crl", [s.c["panel"], s.c["accent"]])
    lo, hi = w.min(), w.max()
    ax.set_xlim(0, w.shape[1])
    ax.set_ylim(w.shape[0], 0)
    for i in range(w.shape[0]):
        for j in range(w.shape[1]):
            fill = cmap((w[i, j] - lo) / (hi - lo)) if hi > lo else cmap(0)
            ax.add_patch(Rectangle((j, i), 1, 1, facecolor=fill, edgecolor=s.c["background"], lw=2))
            hexfill = to_hex(fill[:3])
            ax.text(j + 0.5, i + 0.52, f"{w[i, j]:,.0f}", ha="center", va="center", fontproperties=s.f(11, s.bold if (i, j) == (0, 0) else s.body),
                    color=max((s.c["text"], s.c["background"], "#000000", "#ffffff"), key=lambda t: contrast(t, hexfill)))
    ax.add_patch(Rectangle((0, 0), 1, 1, fill=False, edgecolor=s.c["text"], lw=2.2))
    ax.set_xticks([j + 0.5 for j in range(w.shape[1])], [f"{h:g}%" for h in fg["hpi_pct"]])
    ax.set_yticks([i + 0.5 for i in range(w.shape[0])], [f"+{u:g}" for u in fg["unemployment_pp"]])
    ax.xaxis.tick_top()
    ax.xaxis.set_label_position("top")
    ax.set_xlabel("House price index shock", color=s.c["muted"], fontproperties=s.f(11), labelpad=8)
    ax.set_ylabel("Unemployment shock, percentage points", color=s.c["muted"], fontproperties=s.f(11))
    style_axes(s, ax)
    fig.text(0.13, bottom + 0.03, "Cells: weighted ECL in $ million. The outlined cell is the headline ECL.", color=s.c["muted"], fontproperties=s.f(10))
    return fig


ECL_DRAW = {"ecl_waterfall": waterfall, "ecl_migration": migration, "ecl_scenarios": scenarios, "ecl_grid": grid}
charts.DRAW.update(ECL_DRAW)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    profile = ap.parse_args().profile
    out = config.ROOT / "reports" / "figures" if profile == "real" else config.paths(profile)["base"] / "reports" / "figures"
    for path in charts.render(json_dir(profile), out, NAMES):
        print(path)
    if profile == "real":  # the social preview shows the executive view
        print(charts.og_image(json_dir(profile)))
