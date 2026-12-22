"""Draw the two charts and the table from the published JSON only, so a figure cannot show a suppressed value.

  python -m crl.viz.charts            reports/json/*.json (figure publications) -> reports/figures/<name>_{dark,light}.svg and <name>.png
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402
from fontTools.varLib import instancer  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgb  # noqa: E402
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from crl import config, publish  # noqa: E402
from crl.figure_data import state_rate  # noqa: E402

VIZ = Path(__file__).parent
TOKENS = json.loads((VIZ / "tokens.json").read_text())
FIGURES = config.ROOT / "reports" / "figures"
NAMES = ["cumulative_default", "roll_rates", "default_rate_table", "state_map"]
OG = config.ROOT / "dashboard" / "public" / "og.png"


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two hex colours."""
    def lum(c: str) -> float:
        r, g, bl = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in to_rgb(c))
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def font(role: str, weight: int) -> str:
    """Static instance of a variable font, built under data/tmp (git-ignored)."""
    out = config.ROOT / "data" / "tmp" / "fonts" / f"{role}-{weight}.ttf"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        instancer.instantiateVariableFont(TTFont(VIZ / "fonts" / TOKENS["fonts"][role]), {"wght": weight}).save(out)
    return str(out)


class Style:
    def __init__(self, theme: str) -> None:
        self.c = TOKENS["themes"][theme]
        self.head, self.body, self.bold = font("heading", 650), font("body", 400), font("body", 650)

    def f(self, size: float, path: str | None = None) -> FontProperties:
        return FontProperties(fname=path or self.body, size=size)


def canvas(s: Style, width: float, height: float, title: str, subtitle: str, note: str):
    fig = plt.figure(figsize=(width, height), facecolor=s.c["background"])
    title, subtitle, note = (t.replace("$", r"\$") for t in (title, subtitle, note))      # a dollar sign is text, not mathtext
    lines = textwrap.wrap(title, int(width * 8.3))
    y = 1 - 0.22 / height
    for line in lines:
        fig.text(0.04, y, line, va="top", color=s.c["text"], fontproperties=s.f(17, s.head))
        y -= 0.31 / height
    fig.text(0.04, y - 0.03 / height, subtitle, va="top", color=s.c["muted"], fontproperties=s.f(11.5))
    wrapped = textwrap.fill(note, int(width * 15.5))
    fig.text(0.04, 0.12 / height, wrapped, va="bottom", color=s.c["muted"], fontproperties=s.f(9.5))
    top = y - 0.45 / height
    bottom = (0.34 + 0.2 * (wrapped.count("\n") + 1)) / height
    return fig, top, bottom


def style_axes(s: Style, ax) -> None:
    ax.set_facecolor(s.c["panel"])
    for side in ax.spines.values():
        side.set_visible(False)
    ax.tick_params(colors=s.c["muted"], length=0, pad=5)
    for label in [*ax.get_xticklabels(), *ax.get_yticklabels()]:
        label.set_fontproperties(s.f(10.5))


def curves(s: Style, pub: dict):
    fg = pub["figure"]
    cells = pub["cells"]
    fig, top, bottom = canvas(s, 9.6, 6.2, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.075, bottom + 0.08, 0.83, top - bottom - 0.08])
    order = sorted(fg["series"], key=lambda x: x["vintage"] in fg["highlight"])
    ends = []
    for x in order:
        pts = [(m, 100.0 * cells[c]["v"] / cells[x["loans"]]["v"]) for m, c in x["points"] if cells[c]["v"] is not None]
        if not pts:
            continue
        v = x["vintage"]
        hi = v in fg["highlight"]
        colour = s.c["series"][sorted(fg["highlight"]).index(v)] if hi else s.c["faded"]
        ax.plot(*zip(*pts, strict=True), color=colour, lw=2.4 if hi else 1.0, zorder=3 if hi else 2,
                linestyle=["-", "--", "-."][sorted(fg["highlight"]).index(v)] if hi else "-")
        ends.append((pts[-1][1], pts[-1][0], v, colour, hi))
    style_axes(s, ax)
    if not ends:
        ax.set_xticks([])
        ax.set_yticks([])
        ax.text(0.5, 0.5, "No point can be shown: every point holds fewer than 30 loans", ha="center", va="center", transform=ax.transAxes,
                color=s.c["muted"], fontproperties=s.f(12))
        return fig
    ax.grid(axis="y", color=s.c["grid"], lw=0.8)
    xmax = max(e[1] for e in ends)
    ax.set_xlim(0, xmax * 1.07)
    ax.set_ylim(0, max(e[0] for e in ends) * 1.08)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:g}%")
    ax.set_xlabel("Months since first payment", color=s.c["muted"], fontproperties=s.f(11))
    # label the coloured curves and any grey curve that ends clear of the rest; the low grey cluster gets one common label
    ymax = ax.get_ylim()[1]
    cluster = [e for e in ends if not e[4] and e[0] < 0.2 * ymax]
    for y, m, v, colour, hi in ends:
        if (y, m, v, colour, hi) not in cluster:
            ax.text(m + xmax * 0.008, y, str(v), color=colour if hi else s.c["muted"], va="center",
                    fontproperties=s.f(11 if hi else 10, s.bold if hi else s.body))
    if cluster:
        years = sorted(e[2] for e in cluster)
        ax.text(max(e[1] for e in cluster), max(e[0] for e in cluster) + ymax * 0.035, f"{years[0]}-{years[-1]}", color=s.c["muted"],
                ha="right", va="bottom", fontproperties=s.f(10.5))
    return fig


def heatmap(s: Style, pub: dict):
    fg = pub["figure"]
    cells = pub["cells"]
    fig, top, bottom = canvas(s, 9.6, 7.4, pub["title"], pub["subtitle"], pub["note"])
    cmap = LinearSegmentedColormap.from_list("crl", [s.c["panel"], s.c["accent"]])
    n = len(fg["panels"])
    gap = 0.07
    h = (top - bottom - gap * (n - 1) - 0.03) / n
    for k, panel in enumerate(fg["panels"]):
        ax = fig.add_axes([0.14, top - 0.03 - (k + 1) * h - k * gap, 0.82, h - 0.015])
        ax.set_xlim(0, len(fg["to"]))
        ax.set_ylim(len(panel["rows"]), 0)
        for i, row in enumerate(panel["rows"]):
            for j, cid in enumerate(row["cells"]):
                c, total = cells[cid], cells[row["total"]]
                share = None if c["m"] or total["m"] or not total["v"] else c["v"] / total["v"]
                fill = cmap(share**0.5) if share is not None else to_rgb(s.c["panel"])
                ax.add_patch(Rectangle((j, i), 1, 1, facecolor=fill, edgecolor=s.c["background"], lw=2))
                if share is None:
                    label = "·"
                else:
                    label = "<0.1%" if 0 < share < 0.0005 else f"{100 * share:.1f}%"
                hexfill = to_hex(fill[:3])
                colour = max((s.c["text"], s.c["background"], "#000000", "#ffffff"), key=lambda t: contrast(t, hexfill))
                ax.text(j + 0.5, i + 0.52, label, ha="center", va="center", color=colour, fontproperties=s.f(11))
        ax.set_xticks([j + 0.5 for j in range(len(fg["to"]))], [t if t in ("prepaid", "liquidated") else
                                                                {"current": "current", "30": "30 days", "60": "60 days", "90+": "90+ days"}[t]
                                                                for t in fg["to"]])
        ax.set_yticks([i + 0.5 for i in range(len(panel["rows"]))],
                      [{"current": "current", "30": "30 days", "60": "60 days", "90+": "90+ days"}[r["from"]] for r in panel["rows"]])
        ax.xaxis.tick_top()
        style_axes(s, ax)
        fig.text(0.04, top - 0.03 - k * (h + gap) + 0.022, panel["period"], color=s.c["accent"], fontproperties=s.f(12.5, s.head))
        fig.text(0.04, top - 0.03 - k * (h + gap) - 0.008, "from ↓  to →", color=s.c["muted"], fontproperties=s.f(9))
    return fig


def table(s: Style, pub: dict):
    fg = pub["figure"]
    cells = pub["cells"]
    fig, top, bottom = canvas(s, 8.6, 6.6, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.04, bottom, 0.92, top - bottom])
    n = len(fg["rows"])
    ax.set_xlim(0, 1)
    ax.set_ylim(n + 1, 0)
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), 1, n + 1, facecolor=s.c["panel"], lw=0))
    for x, head, ha in [(0.03, "Vintage", "left"), (0.30, "Loans", "right"), (0.47, "Defaulted", "right"), (0.61, "Rate", "right")]:
        ax.text(x, 0.55, head, ha=ha, va="center", color=s.c["muted"], fontproperties=s.f(11, s.bold))
    rates = [None if cells[r["defaulted"]]["m"] else 100 * cells[r["defaulted"]]["v"] / cells[r["loans"]]["v"] for r in fg["rows"]]
    widest = max((x for x in rates if x is not None), default=1)
    for i, (r, x) in enumerate(zip(fg["rows"], rates, strict=True)):
        y = i + 1.5
        worst = r["vintage"] in fg["worst"]
        ax.plot([0.02, 0.98], [i + 1, i + 1], color=s.c["grid"], lw=0.8)
        colour, face = s.c["text"], s.bold if worst else s.body
        ax.text(0.03, y, f"{r['vintage']}{'*' if r['restricted'] else ''}", va="center", color=colour, fontproperties=s.f(11.5, face))
        for xpos, cid in [(0.30, r["loans"]), (0.47, r["defaulted"])]:
            c = cells[cid]
            ax.text(xpos, y, "·" if c["m"] else f"{c['v']:,}", ha="right", va="center", color=colour, fontproperties=s.f(11.5, face))
        ax.text(0.61, y, "·" if x is None else f"{x:.2f}%", ha="right", va="center", color=colour, fontproperties=s.f(11.5, face))
        if x is not None:
            ax.add_patch(Rectangle((0.65, y - 0.28), 0.32 * x / widest, 0.56, facecolor=s.c["accent"] if worst else s.c["faded"], lw=0))
    return fig


TERRITORY_GAP = 0.35  # of a tile, above the row of territories


def tiles(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 7.6, pub["title"], pub["subtitle"], pub["note"])
    rates = {x["code"]: state_rate(pub, x) for x in fg["states"]}
    highest = max((r for r in rates.values() if r is not None), default=1.0)
    cmap = LinearSegmentedColormap.from_list("crl", [s.c["panel"], s.c["accent"]])
    cols = 1 + max(x["col"] for x in fg["states"])
    rows = 1 + max(x["row"] for x in fg["states"])
    ax = fig.add_axes([0.04, bottom + 0.06, 0.92, top - bottom - 0.06])
    ax.set_xlim(0, cols)
    ax.set_ylim(rows + TERRITORY_GAP, 0)
    ax.set_aspect("equal")
    ax.axis("off")
    for x in fg["states"]:
        r = rates[x["code"]]
        y = x["row"] + (TERRITORY_GAP if x.get("territory") else 0)
        fill = to_rgb(s.c["background"]) if r is None else cmap(r / highest)[:3]
        ax.add_patch(Rectangle((x["col"] + 0.04, y + 0.04), 0.92, 0.92, facecolor="none" if r is None else fill,
                               edgecolor=s.c["muted"], lw=1.2 if r is None else 0))
        hexfill = to_hex(fill)
        colour = max((s.c["text"], s.c["background"], "#000000", "#ffffff"), key=lambda t: contrast(t, hexfill))
        ax.text(x["col"] + 0.5, y + 0.36, x["code"], ha="center", va="center", color=colour, fontproperties=s.f(10.5, s.bold))
        ax.text(x["col"] + 0.5, y + 0.68, "·" if r is None else f"{r:.1f}%", ha="center", va="center", color=colour,
                fontproperties=s.f(9.5))
    key = fig.add_axes([0.04, bottom + 0.012, 0.3, 0.018])
    key.imshow([[i / 100 for i in range(101)]], aspect="auto", cmap=cmap, extent=(0, highest, 0, 1))
    key.set_yticks([])
    key.set_xticks([0, highest], ["0%", f"{highest:.1f}%"])
    style_axes(s, key)
    side = 0.16  # inches
    fig.add_artist(Rectangle((0.38, bottom + 0.012 + 0.018 / 2 - side / 7.6 / 2), side / 9.6, side / 7.6, transform=fig.transFigure,
                             fill=False, edgecolor=s.c["muted"], lw=1.2))
    fig.text(0.405, bottom + 0.012 + 0.018 / 2, "· not shown", va="center", color=s.c["muted"], fontproperties=s.f(10.5))
    return fig


def og_image(pub_dir: Path, out: Path = OG) -> Path:
    """1200x630 social preview of the executive view (the ECL waterfall) when it is published, else of the curve chart."""
    matplotlib.rcParams.update({"svg.hashsalt": "crl"})
    s = Style("dark")
    if (pub_dir / "ecl_waterfall.json").exists():
        from crl.viz import charts_ecl

        DRAW.update(charts_ecl.ECL_DRAW)  # this module may be __main__, and charts_ecl registers in its own import of it
        pub = json.loads((pub_dir / "ecl_waterfall.json").read_text())
        name, view = "ecl_waterfall", {**pub, "subtitle": "Credit Risk Lab · expected credit loss at 31 December 2018", "note": ""}
    else:
        pub = json.loads((pub_dir / "cumulative_default.json").read_text())
        name, view = "cumulative_default", {**pub, "subtitle": "Credit Risk Lab · share of loans ever defaulted, by months since first payment", "note": ""}
    if problems := publish.check(pub):
        raise SystemExit(f"{name} breaks the suppression rule: {problems[:5]}")
    fig = DRAW[pub["kind"]](s, view)
    fig.set_size_inches(12, 6.3)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=100, facecolor=fig.get_facecolor(), metadata={"Software": None})
    plt.close(fig)
    return out


DRAW = {"curves": curves, "heatmap": heatmap, "table": table, "tiles": tiles}


def render(pub_dir: Path, out: Path, names: list[str] | None = None) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    matplotlib.rcParams.update({"svg.fonttype": "path", "svg.hashsalt": "crl"})
    for name in names or NAMES:
        pub = json.loads((pub_dir / f"{name}.json").read_text())
        if problems := publish.check(pub):
            raise SystemExit(f"{name} breaks the suppression rule: {problems[:5]}")
        for theme in ("dark", "light"):
            s = Style(theme)
            fig = DRAW[pub["kind"]](s, pub)
            targets = [(out / f"{name}_{theme}.svg", {"metadata": {"Date": None, "Creator": None}})]
            if theme == "light":
                targets.append((out / f"{name}.png", {"dpi": 160}))
            for path, kw in targets:
                fig.savefig(path, facecolor=fig.get_facecolor(), **kw)
                written.append(path)
            plt.close(fig)
    return written


def main() -> None:
    for path in [*render(config.ROOT / "reports" / "json", FIGURES), og_image(config.ROOT / "reports" / "json")]:
        print(path.relative_to(config.ROOT), path.stat().st_size)


if __name__ == "__main__":
    main()
