"""reports/explained/phase1.html: one self-contained local page. Numbers are read from result files only."""
from __future__ import annotations

import base64
import html
import json
import re

from crl import config, publish
from crl.fixture.cases import months, specs
from crl.reference import ref_episodes
from crl.results import Pub
from crl.viz import charts

OUT = config.ROOT / "reports" / "explained" / "phase1.html"
RESULTS = config.ROOT / "data" / "results"


def check(name: str) -> dict:
    path = RESULTS / f"check_{name}.json"
    if not path.exists():
        raise SystemExit(f"missing {path.name}: run `make checks` first")
    return json.loads(path.read_text())


def e(x) -> str:
    return html.escape(str(x))


def md(x) -> str:
    """Escaped text with `name` shown as code."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", e(x))


def grid(columns: list[str], rows: list[list]) -> str:
    head = "".join(f"<th>{md(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{md(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def numbers(rows: list[list]) -> str:
    return grid(["number", "what it is", "how it was computed", "why it matters"], rows)


def published(pub: Pub, title_start: str) -> str:
    t = pub.table(title_start)
    note = f"<p class=note>{md(t['note'])}</p>" if t.get("note") else ""
    return note + grid(t["columns"], [[pub.text(c) for c in row] for row in t["rows"]])


def svg(name: str) -> str:
    text = (charts.FIGURES / f"{name}_light.svg").read_text()
    pub = Pub(name).data
    return f'<figure role="img" aria-label="{e(pub["alt"])}">{text[text.index("<svg"):]}<figcaption>{e(pub["alt"])}</figcaption></figure>'


def invented_loan(p: dict) -> str:
    """One invented fixture loan, month by month, with the episode found by the plain-Python reference."""
    spec = next(s for s in specs() if s.name == "cure_after_01")
    periods = months("201201", "201211")
    rows = [(int(x[:4]) * 12 + int(x[4:]) - 1, spec.status.get(x, "00"), None, None) for x in periods]
    (_, start, end, kind, _, _), = ref_episodes(rows, p)
    out, run = [], 0
    for x, (i, status, _, _) in zip(periods, rows, strict=True):
        run = run + 1 if status == "00" else 0
        inside = start <= i <= end
        note = "default starts" if i == start else f"{kind}: {p['cure_months']}rd current month in a row" if i == end else ""
        out.append([f"{x[:4]}-{x[4:]}", status, run if inside else "", "in default" if inside else "performing", note])
    return grid(["month", "status", "current months in a row", "state", "what happens"], out)


def font_face(name: str, file: str) -> str:
    data = base64.b64encode((charts.VIZ / "fonts" / file).read_bytes()).decode()
    return f"@font-face{{font-family:'{name}';src:url(data:font/ttf;base64,{data});font-weight:100 900}}"


def build() -> str:
    p = config.load_params("real")
    chk = Pub("phase1_checks")
    logs = [json.loads((config.paths("real")["parquet"] / f"ingest_log_{v}.json").read_text()) for v in config.vintages("real")]
    loans, perf = sum(x["orig"]["rows"] for x in logs), sum(x["perf"]["rows"] for x in logs)
    casts = sum(sum(x[k]["cast_failures"].values()) for x in logs for k in ("orig", "perf"))
    trunc, label = check("truncation_2012"), check("label_2012")
    identity = check("identity_2012")
    refs = [check(f"reference_{v}") for v in config.vintages("real")]
    share = chk.data["stats"]["recompute_within_tolerance_pct"]
    exc = p["id_year_exceptions"][0]
    c = charts.TOKENS["themes"]["light"]

    funnel = [
        [chk.n("cen.all.candidates"), "candidate loan-quarters", "every loan at every quarter-end it could be observed", "the starting point: nothing may vanish"],
        [chk.n("funnel.open"), "in an open default episode", "a default had started and not ended", "PD asks who will default; these already have"],
        [chk.n("funnel.terminated"), "terminated in that month", "a zero balance code that month", "there is no loan left to predict"],
        [chk.n("cen.all.both"), "censored by code 16 or 96", "exit within the next year without a default", "their outcome is unknown; excluding them biases PD"],
        [chk.n("funnel.stops"), "censored because records stop", "no later record and no zero balance code", "same problem, different cause"],
        [chk.n("funnel.no_record"), "no record that month", "a gap in the monthly file", "nothing was known on that date"],
        [chk.n("funnel.kept"), "kept rows", "candidates minus all of the above; a test checks the sum exactly", "this is the modelling table"],
    ]
    steps = "".join(
        f'<div class=bar style="width:{max(0.5, 100 * chk.data["cells"][cid]["v"] / chk.data["cells"]["cen.all.candidates"]["v"]):.2f}%"></div>'
        f"<p>{e(lbl)}: {chk.n(cid)}</p>" for lbl, cid in [("candidates", "cen.all.candidates"), ("kept", "funnel.kept")])

    css = (font_face("Inter Tight", "InterTight.ttf") + font_face("Source Sans 3", "SourceSans3.ttf") +
           f"body{{background:{c['background']};color:{c['text']};font:16px/1.55 'Source Sans 3',sans-serif;max-width:980px;margin:0 auto;padding:24px}}"
           f"h1,h2,h3{{font-family:'Inter Tight',sans-serif;line-height:1.2}}h2{{margin-top:2.4em;border-top:2px solid {c['grid']};padding-top:.8em}}"
           f"table{{border-collapse:collapse;background:{c['panel']};font-size:14.5px}}th,td{{border:1px solid {c['grid']};padding:5px 9px;text-align:left;vertical-align:top}}"
           f".scroll{{overflow-x:auto;margin:1em 0}}.bar{{height:18px;background:{c['accent']}}}figure{{margin:1em 0}}figure svg{{width:100%;height:auto}}"
           f"figcaption,.note{{color:{c['muted']};font-size:14px}}")

    body = f"""<h1>Credit Risk Lab: Phase 1 explained</h1>
<p>This page explains every number produced in Phase 1. It is built from result files by <code>make explain</code> and stays on this machine.
No models exist yet. In the tables, a count that covers 1 to 29 distinct loans reads "fewer than 30" (or "&lt;30"); "s" or "(hidden)"
protects such a count. In the figures both cases are shown as <code>·</code>.</p>

<h2>1. From raw loans to the PD panel</h2>
{numbers([
    [f"{loans:,}", "loans ingested", "rows of the origination files, summed from the ingest logs", "one fixed-size sample per vintage"],
    [f"{perf:,}", "monthly performance rows", "rows of the performance files", "the history every definition is built on"],
    [f"{casts:,}", "values that failed to parse", "non-empty text that became empty on conversion", "anything above zero stops the build"],
])}
{steps}
{numbers(funnel)}

<h2>2. The default definition, followed on an invented loan</h2>
<p>Default starts at {p['default_status_min'] * 30} days past due (status 0{p['default_status_min']}), REO, or a default zero balance code. It ends by cure after
{p['cure_months']} current months in a row ({p['cure_months_modified']} after a modification), or by termination. This loan is made up. The status 01 month
restarts the count, so the cure comes later than the first current months suggest.</p>
{invented_loan(p)}

<h2>3. How leakage could happen, and how it is caught</h2>
<p>Leakage means a feature that uses something not yet known on the observation date: next month's balance, a house price index not yet
published, or a gap that is only visible because a later record exists. A model would look accurate in testing and fail in use.</p>
<p><b>Truncation test:</b> pick a date, delete every performance row after it, rebuild, and compare the features up to that date. They must
be identical. A second test deletes everything after the label window and compares the whole panel, targets included. A negative control
adds a feature that reads next month to a copy of the project, and the test must then fail.</p>
{numbers([
    *[[f"{r['rows_production']:,} / {r['rows_one_vintage_build']:,}", f"{table} rows for 2012: production database and a build of 2012 alone",
       f"{len(r['columns_with_differences'])} columns differ; result {'PASS' if r['passed'] else 'FAIL'}",
       "the two tests below use the 2012 build as their full side"] for table, r in identity.items()],
    [f"{trunc['rows_full']:,} / {trunc['rows_truncated']:,}", "rows compared, full and truncated (2012, T = 2015-06)",
     f"{len(trunc['columns_with_differences'])} columns differ; result {'PASS' if trunc['passed'] else 'FAIL'}", "no feature looks past its date"],
    [f"{label['rows_full']:,} / {label['rows_truncated']:,}", "panel rows with and without data after December 2019",
     f"{len(label['columns_with_differences'])} columns differ; result {'PASS' if label['passed'] else 'FAIL'}", "no label uses later information"],
    [f"{sum(r['episodes'] for r in refs):,}", "default episodes checked against a second implementation",
     f"plain Python over {sum(r['loans'] for r in refs):,} loans; {sum(r['mismatches'] for r in refs)} mismatches", "catches errors in the SQL itself"],
])}

<h2>4. LGD outcomes and zero losses</h2>
<p>LGD (loss given default) asks how much is lost once a loan has defaulted. The unit here is a default episode, not a loan.
The first table shows how the {chk.n('lgd.all.all')} episodes that started before 2019 ended.</p>
{published(chk, "LGD episodes by outcome")}
<p>Only the {chk.n('lgd.liquidated.all')} liquidated episodes end in a sale with a reported loss. {chk.n('out.cured')} were cured: the borrower
caught up, so the loss is not observed in this way. Unresolved episodes are still open at the end of the data.</p>
<p>The second table asks whether a loss can be used. It splits the same episodes into liquidated or not, against the loss status.</p>
{published(chk, "LGD episodes: outcome by loss status")}
<p>Of the liquidated episodes, {chk.n('lgd.liquidated.loss')} carry a loss status and {chk.n('lgd.liquidated.defect')} are defect cases with none.
<code>not_applicable</code> means there was no liquidation, so there is no loss to report.</p>
<p>The third table looks at liquidations whose reported loss is exactly zero, because a zero can be a real full recovery or a gap in the data.</p>
{published(chk, "Liquidated episodes with a reported loss of zero")}
<p>A <code>true_zero</code> is a zero that the loss components confirm; a <code>suspect_zero</code> is one they do not support.
{chk.n('zero.suspect')} episodes are suspect. The numbers below repeat the main counts with how each was obtained.</p>
{numbers([
    [chk.n("lgd.all.all"), "default episodes before 2019", f"episodes closer than {p['merge_gap_months']} months are merged", "the unit of LGD"],
    [chk.n("lgd.liquidated.all"), "liquidated", "ended in sale, short sale, REO disposition or loan sale", "the only episodes with a reported loss"],
    [chk.n("out.cured"), "cured", "returned to current for the probation period", "leaving them out would overstate loss"],
    [chk.n("lgd.liquidated.defect"), "defect liquidations", "zero balance code 96 or a defect settlement date", "no LGD: a selection bias to keep in mind"],
    [chk.n("zero.suspect"), "suspect zero losses", "reported 0, and the components do not support it", "a suspect zero would pull LGD down falsely"],
    [chk.n("zero.true"), "true zero losses", "reported 0, and the components add up to 0", "genuine full recoveries"],
    [f"{share:.2f}%", "recomputed losses within 1 dollar", "sum of components against the reported loss, non-zero losses only", "shows the loss fields and their signs are read correctly"],
])}

<h2>5. Default rates and curves</h2>
{published(chk, "default_12m by observation year (")}
<p class=note>What: the share of panel rows of a year followed by a default within {p['horizon_months']} months. How: from <code>mart_pd_panel</code>.
Why: it is the number a PD model must reproduce, and it moves several-fold with the cycle.</p>
{svg("cumulative_default")}
<p class=note>How: for each vintage, loans whose first default starts by month m, divided by all its loans; data to December 2019. Why: it
compares vintages at the same age, so old and young vintages are not mixed up.</p>
{svg("roll_rates")}
<p class=note>How: each loan-month is paired with the next month of the same loan; shares are per starting state. Why: it shows how fast
delinquency gets worse or heals, and how that differs between a crisis and a calm period.</p>
{svg("default_rate_table")}
<p class=note>How: defaults starting within 36 months of first payment over loans observable for 36 months. Why: one comparable number per vintage.</p>
{svg("state_map")}
<p class=note>How: the same definition as the table above, with the crisis vintages pooled and split by the property's state.
Why: it shows where the losses of the crisis were concentrated.</p>
<p class=note>Two technical points about the figures. The curves are not drawn at every month: a point is kept only where the count since the
last point rose by 0 or by at least {publish.MIN_CELL}, so that no small group of loans can be read off a curve. In the other figures a mark
<code>·</code> stands for a suppressed count (section 10).</p>

<h2>6. HARP and missing debt-to-income</h2>
<p>Debt-to-income looked badly incomplete from 2009. The cause is HARP (Relief Refinance) loans: the guide reports DTI as Not Available
for all of them. {chk.n('harp.all.dti_missing_harp')} of the missing values are HARP loans and {chk.n('harp.all.dti_missing_non_harp')} are not.
A model must treat this as a product flag, not as random missingness.</p>
{published(chk, "HARP indicator")}

<h2>7. Disaster delinquencies, 2017 and 2018</h2>
<p>Forbearance after hurricanes shows up as delinquency. In 2017, {chk.n('dis.2017.Y.all')} of {chk.n('dis.2017.all.all')} default episodes carried the
disaster flag; in 2018, {chk.n('dis.2018.Y.all')} of {chk.n('dis.2018.all.all')}. These defaults are counted like any other, so PD for those years
includes a weather effect that a macro model will not explain.</p>
{published(chk, "Default episodes starting 2016-2018")}
{published(chk, "default_12m by observation year, split")}

<h2>8. The 2008 identifier exception</h2>
<p>Identifiers carry the origination year. In vintage {exc['vintage']}, {exc['expected_mismatches']} loan carries a different one, and its first payment
year agrees with its identifier. The guide does not explain it. The loan stays, because the sample file decides vintage membership. The rule
accepts exactly that count in that vintage and only with that condition; any other case fails the build. No identifier, and no hash of one,
is stored: a hash of so short an identifier could be reversed by trying every value.</p>

<h2>9. The open-episode bug</h2>
<p>For the LGD table, episodes close together are merged, and the chain should end as its last episode ends. The SQL used
<code>arg_max</code>, which skips empty values: when the last episode was still open, the chain silently took the end month of an earlier
cure. Such loans looked resolved in the date fields and could drop out of the COVID overlap flag. {chk.n('bug.chains')} merged chains are of this
kind, {chk.n('bug.in_mart')} of them in the LGD table. All tests passed at the time. It was noticed while writing a new query that needed the end of an
open episode. The fix came with an invented loan whose test failed first: default, cure, default again, still open.</p>

<h2>10. Why counts are suppressed, twice</h2>
<p>The data licence restricts sharing it, and a very small group can point at single loans. Hiding counts below 30 is not enough: if a row
total is shown and one part is hidden, subtraction gives it back. So further cells are hidden ("s") until no hidden count has only one
possible value, and a test rejects any published file that breaks this. It does not stop a reader from narrowing a hidden count to a range.</p>

<h2>11. Five questions a reviewer might ask</h2>
<h3>Is any information from after the observation date in a feature?</h3>
<p>Not in the dates tested: see section 3. Macro series are lagged by their publication delay, but they are today's revised values.</p>
<h3>Why are 30 and 60 days past due still eligible?</h3>
<p>They are not yet in default, and they are the accounts a PD model is most needed for.</p>
<h3>What does censoring do to PD?</h3>
<p>{chk.n('cen.all.both')} loan-quarters ({chk.pct('cen.all.both', 'cen.all.candidates', 3)}) leave through codes 16 or 96. If those loans were riskier than
average, PD is understated.</p>
<h3>Why is episode merging allowed to use the future?</h3>
<p>It describes a finished workout for LGD. It is never used for PD, and the two tables are built from the same unmerged episodes.</p>
<h3>Can the out-of-time test be trusted for a crisis?</h3>
<p>No. The later years are calm, COVID is deliberately left out of PD, and the crisis sits in the early vintages.</p>
"""
    return f"<!doctype html><html lang=en><head><meta charset=utf-8><title>Phase 1 explained</title><style>{css}</style></head><body>{body}</body></html>\n"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(config.ROOT)} ({OUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
