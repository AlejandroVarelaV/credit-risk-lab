"""Phase 2 figures, drawn from reports/json/pd_*.json only (suppressed cells are never drawn).

  python -m crl.viz.charts_pd         reports/json/pd_*.json -> reports/figures/pd_<name>_{dark,light}.svg and pd_<name>.png
"""
from __future__ import annotations

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgb
from matplotlib.patches import Rectangle

from crl import config
from crl.viz import charts
from crl.viz.charts import Style, canvas, contrast, style_axes

NAMES = ["pd_roc", "pd_points", "pd_calibration", "pd_shap", "pd_psi"]
LABEL = {"scorecard": "Scorecard", "xgb": "XGBoost"}


def v(pub: dict, cid: str):
    return pub["cells"][cid]["v"]


def roc(s: Style, pub: dict):
    fig, top, bottom = canvas(s, 8.6, 8.4, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.11, bottom + 0.07, 0.84, top - bottom - 0.07])
    ax.plot([0, 1], [0, 1], color=s.c["grid"], lw=1, zorder=1)
    style = {("scorecard", "oot_all"): (s.c["series"][0], "-"), ("scorecard", "in_time"): (s.c["series"][0], "--"),
             ("xgb", "oot_all"): (s.c["series"][1], "-"), ("xgb", "in_time"): (s.c["series"][1], "--")}
    for x in pub["figure"]["series"]:
        td, tn = v(pub, x["total_d"]), v(pub, x["total_n"])
        pts, cd, cn = [(0.0, 0.0)], 0, 0
        for d, n in x["bins"]:
            if v(pub, d) is None or v(pub, n) is None or not td or not tn:
                pts = pts[:1]       # a hidden bin breaks the curve: draw nothing after it
                break
            cd, cn = cd + v(pub, d), cn + v(pub, n)
            pts.append((cn / tn, cd / td))
        col, ls = style[(x["model"], x["sample"])]
        name = f"{LABEL[x['model']]}, {'out of time' if x['sample'] == 'oot_all' else 'in time'} (AUC {x['auc']:.3f})"
        if len(pts) > 1:
            ax.plot(*zip(*pts, strict=True), color=col, linestyle=ls, lw=2.2, label=name, zorder=3)
    style_axes(s, ax)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.grid(color=s.c["grid"], lw=0.8)
    ax.xaxis.set_major_formatter(lambda t, _: f"{100 * t:.0f}%")
    ax.yaxis.set_major_formatter(lambda t, _: f"{100 * t:.0f}%")
    ax.set_xlabel("Non-defaults flagged (false positive rate)", color=s.c["muted"], fontproperties=s.f(11))
    ax.set_ylabel("Defaults caught (true positive rate)", color=s.c["muted"], fontproperties=s.f(11))
    leg = ax.legend(loc="lower right", frameon=False, prop=s.f(10.5))
    for t in leg.get_texts():
        t.set_color(s.c["text"])
    return fig


def points(s: Style, pub: dict):
    vs = pub["figure"]["variables"]
    height = 2.2 + 0.36 * sum(len(x["bins"]) for x in vs) + 0.45 * len(vs)
    fig, top, bottom = canvas(s, 9.6, height, pub["title"], pub["subtitle"], pub["note"])
    allp = [b["points"] for x in vs for b in x["bins"]]
    lo, hi = min(allp), max(allp)
    total = sum(len(x["bins"]) + 1.3 for x in vs)
    y0 = top
    for x in vs:
        h = (top - bottom - 0.02) * (len(x["bins"]) + 1.3) / total
        ax = fig.add_axes([0.36, y0 - h + 0.025, 0.58, h - 0.05])
        ax.set_xlim(lo - 6, hi + 6)
        ax.set_ylim(len(x["bins"]) - 0.5, -0.5)
        for i, b in enumerate(x["bins"]):
            ok = v(pub, b["rows"]) is not None and v(pub, b["defaults"]) is not None and v(pub, b["rows"]) >= 30 and v(pub, b["defaults"]) >= 30
            if ok:
                ax.barh(i, b["points"], color=s.c["accent"], height=0.68)
                neg = b["points"] < 0       # a negative bar points left: its value goes beyond the end, outside the bar
                ax.text(b["points"] + (-1.2 if neg else 1.2), i, f"{b['points']:.0f}", va="center", ha="right" if neg else "left", color=s.c["text"], fontproperties=s.f(10.5))  # noqa: E501
            else:
                ax.text(lo - 4, i, "· not shown", va="center", color=s.c["muted"], fontproperties=s.f(10))
        ax.set_yticks(range(len(x["bins"])), [b["bin"] for b in x["bins"]])
        ax.set_xticks([])
        style_axes(s, ax)
        for lab in ax.get_yticklabels():
            lab.set_fontproperties(s.f(10))
        fig.text(0.04, y0 - 0.005, x["label"], va="top", color=s.c["accent"], fontproperties=s.f(12, s.head))
        y0 -= h
    return fig


def calibration(s: Style, pub: dict):
    from crl.pd.validate import jeffreys

    fig, top, bottom = canvas(s, 9.6, 6.6, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.09, bottom + 0.08, 0.86, top - bottom - 0.08])
    sers = pub["figure"]["series"]
    cols = {"development": (s.c["series"][1], "Development"), "oot_all": (s.c["series"][0], "Out of time")}
    pred = [g["predicted"] for g in sers[0]["grades"]]
    ng = len(pred)
    for j, p_ in enumerate(pred):
        ax.plot([j + 0.62, j + 1.38], [p_, p_], color=s.c["text"], lw=2.4, zorder=4, label="Predicted (long-run PD)" if j == 0 else None)
    for k, x in enumerate(sers):
        col, name = cols[x["sample"]]
        first = True
        for g in x["grades"]:
            n, d = v(pub, g["rows"]), v(pub, g["defaults"])
            if n is None or d is None or n < 30 or d < 30:
                continue
            lo, hi = jeffreys(d, n)
            xp = g["grade"] + (-0.16 if k == 0 else 0.16)
            ax.errorbar(xp, d / n, yerr=[[d / n - lo], [hi - d / n]], fmt="o", color=col, ms=6.5, lw=1.8, capsize=3, zorder=5, label=name if first else None)
            first = False
    style_axes(s, ax)
    ax.set_yscale("log")
    ax.set_xlim(0.4, ng + 0.6)
    ax.set_xticks(range(1, ng + 1))
    ax.set_xlabel("Rating grade (1 = lowest PD)", color=s.c["muted"], fontproperties=s.f(11))
    ax.yaxis.set_major_formatter(lambda t, _: f"{100 * t:g}%")
    ax.grid(axis="y", color=s.c["grid"], lw=0.8, which="major")
    leg = ax.legend(loc="upper left", frameon=False, prop=s.f(10.5))
    for t in leg.get_texts():
        t.set_color(s.c["text"])
    return fig


def shap(s: Style, pub: dict):
    fg = pub["figure"]
    fig, top, bottom = canvas(s, 9.6, 10.2, pub["title"], pub["subtitle"], pub["note"])
    cmap = LinearSegmentedColormap.from_list("lowhigh", [s.c["series"][1], s.c["faded"], s.c["series"][0]])
    mid = bottom + (top - bottom) * 0.34
    ax = fig.add_axes([0.30, mid + 0.03, 0.65, top - mid - 0.05])
    feats = fg["features"]
    allv = [b["mean_shap"] for f in feats for b in f["bins"] if v(pub, b["rows"]) is not None and v(pub, b["rows"]) >= 30]
    lim = max(abs(x) for x in allv) * 1.1 if allv else 1
    ax.axvline(0, color=s.c["grid"], lw=1)
    for i, f in enumerate(feats):
        for b in f["bins"]:
            n = v(pub, b["rows"])
            if n is None or n < 30:
                continue
            col = s.c["muted"] if b["missing"] or b["q"] is None else cmap(b["q"])
            ax.scatter(b["mean_shap"], i, s=34 + 160 * np.sqrt(n / max(1, v(pub, f"shap.{f['variable']}.total") or n)), color=col, zorder=3, linewidths=0)
    ax.set_xlim(-lim, lim)
    ax.set_ylim(len(feats) - 0.5, -0.5)
    ax.set_yticks(range(len(feats)), [f["label"] for f in feats])
    style_axes(s, ax)
    ax.grid(axis="y", color=s.c["grid"], lw=0.6)
    ax.set_xlabel("Mean SHAP value of the group (log-odds): right raises default risk", color=s.c["muted"], fontproperties=s.f(10.5))
    fig.text(0.30, top + 0.005, "low value ● → high value ●  (colour = position of the group in the feature's range)", color=s.c["muted"], fontproperties=s.f(9.5), va="bottom")  # noqa: E501
    dep = [f for f in feats if f["variable"] in fg["dependence"]]
    for k, f in enumerate(dep):
        a = fig.add_axes([0.08 + k * 0.31, bottom + 0.06, 0.25, mid - bottom - 0.12])
        pts = [(b["mean_value"], b["mean_shap"]) for b in f["bins"] if b["mean_value"] is not None and v(pub, b["rows"]) is not None and v(pub, b["rows"]) >= 30]  # noqa: E501
        if pts:
            a.plot(*zip(*pts, strict=True), color=s.c["accent"], lw=2, marker="o", ms=5)
        a.axhline(0, color=s.c["grid"], lw=1)
        style_axes(s, a)
        a.grid(color=s.c["grid"], lw=0.6)
        a.set_title(f["label"], color=s.c["text"], fontproperties=s.f(11.5, s.bold), loc="left")
        a.set_xlabel("value of the feature", color=s.c["muted"], fontproperties=s.f(9.5))
        if k == 0:
            a.set_ylabel("mean SHAP", color=s.c["muted"], fontproperties=s.f(9.5))
    return fig


def psi_heat(s: Style, pub: dict):
    fg = pub["figure"]
    feats = sorted(fg["features"], key=lambda f: -max(fg["psi"][f]))
    ny = len(fg["years"])
    height = 2.8 + 0.3 * len(feats)
    fig, top, bottom = canvas(s, 9.6, height, pub["title"], pub["subtitle"], pub["note"])
    ax = fig.add_axes([0.35, bottom + 0.02, 0.62, top - bottom - 0.08])
    ax.set_xlim(0, ny)
    ax.set_ylim(len(feats), 0)
    b1, b2 = fg["bands"]
    cmap = LinearSegmentedColormap.from_list("psi", [s.c["panel"], s.c["accent"]])
    from crl.pd.pd_publish import label

    for i, f in enumerate(feats):
        for j, val in enumerate(fg["psi"][f]):
            shade = 0.0 if val < b1 else (0.45 if val < b2 else 1.0)
            fill = cmap(shade)
            ax.add_patch(Rectangle((j, i), 1, 1, facecolor=fill, edgecolor=s.c["background"], lw=1.5))
            hexfill = to_hex(to_rgb(fill[:3]))
            col = max((s.c["text"], s.c["background"], "#000000", "#ffffff"), key=lambda t: contrast(t, hexfill))
            ax.text(j + 0.5, i + 0.55, f"{val:.2f}" if val < 10 else ">10", ha="center", va="center", color=col, fontproperties=s.f(8.5))
    nd = fg.get("n_development_years")
    if nd:                          # a line between the development years and the out-of-time years, each side named
        ax.axvline(nd, color=s.c["text"], lw=2.2, zorder=5, ymin=-0.035, ymax=1.0, clip_on=False)
        ax.text(nd / 2, len(feats) + 0.35, "Development years", ha="center", va="top", color=s.c["muted"], fontproperties=s.f(10))
        ax.text(nd + (ny - nd) / 2, len(feats) + 0.35, "Out of time", ha="center", va="top", color=s.c["muted"], fontproperties=s.f(10))
    ax.set_xticks([j + 0.5 for j in range(ny)], [str(y) for y in fg["years"]])
    ax.set_yticks([i + 0.5 for i in range(len(feats))], [label(f) for f in feats])
    ax.xaxis.tick_top()
    style_axes(s, ax)
    for lab in ax.get_xticklabels():
        lab.set_fontproperties(s.f(9.5))
    return fig


def render(pub_dir, out):
    charts.DRAW.update({"roc": roc, "points": points, "calibration": calibration, "shap": shap, "psi": psi_heat})
    return charts.render(pub_dir, out, NAMES)


def main() -> None:
    for path in render(config.ROOT / "reports" / "json", charts.FIGURES):
        print(path.relative_to(config.ROOT), path.stat().st_size)


if __name__ == "__main__":
    main()
