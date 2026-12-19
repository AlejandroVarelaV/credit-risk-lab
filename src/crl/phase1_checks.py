"""Build reports/json/phase1_checks.json, reports/phase1_checks.md and the generated block of README.md from the real database."""
from __future__ import annotations

import argparse
import json

from crl import config, publish

JSON_PATH = config.ROOT / "reports" / "json" / "phase1_checks.json"
MD_PATH = config.ROOT / "reports" / "phase1_checks.md"
README = config.ROOT / "README.md"
BEGIN, END = "<!-- BEGIN generated: src/crl/phase1_checks.py -->", "<!-- END generated -->"

OUTCOMES = ["liquidated", "prepaid", "cured", "censored_unresolved"]
YEARS = [2016, 2017, 2018]


class Builder:
    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.relations: list = []
        self.tables: list = []

    def cell(self, cid: str, value=None) -> dict:
        if value is not None:
            self.values[cid] = int(value)
        return {"cell": cid}

    def total(self, total: str, parts: list[str]) -> None:
        """A margin: the total cell takes the sum of its parts."""
        s = sum(self.values[p] for p in parts)
        if self.values.setdefault(total, s) != s:
            raise ValueError(f"margin {total} does not add up")
        self.relations.append([total, parts])


def harp_table(q, b: Builder) -> None:
    # DTI totals and "DTI present" are deliberately not published: with the HARP count they would give away the small non-HARP cells
    cols = ["loans", "harp", "non_harp", "dti_missing_harp", "dti_missing_non_harp"]
    rows = q("""select vintage, count(*),
        count(*) filter (where harp_indicator = 'Y'), count(*) filter (where harp_indicator is distinct from 'Y'),
        count(*) filter (where dti is null and harp_indicator = 'Y'), count(*) filter (where dti is null and harp_indicator is distinct from 'Y')
        from stg_orig group by 1 order by 1""")
    out, vints = [], []
    for v, *n in rows:
        vints.append(v)
        ids = {c: f"harp.{v}.{c}" for c in cols}
        out.append([str(v), *[b.cell(ids[c], x) for c, x in zip(cols, n, strict=True)]])
        b.total(ids["loans"], [ids["harp"], ids["non_harp"]])
        if n[1] == n[3]:  # every HARP loan lacks DTI, as the guide says, so a reader knows the two counts are equal
            b.total(ids["harp"], [ids["dti_missing_harp"]])
    for c in cols:
        b.total(f"harp.all.{c}", [f"harp.{v}.{c}" for v in vints])
    out.append(["all", *[b.cell(f"harp.all.{c}") for c in cols]])
    b.tables.append({"title": "HARP indicator and missing DTI by vintage (loans)",
                     "note": "HARP = `harp_indicator` Y (Relief Refinance). The guide says DTI is Not Available for all HARP loans.",
                     "columns": ["vintage", "loans", "HARP", "non-HARP", "DTI missing, HARP", "DTI missing, non-HARP"], "rows": out})


def lgd_table(q, b: Builder) -> None:
    n = {(o, s): c for o, s, c in q("""select case when outcome = 'liquidated' then 'liquidated' else 'other' end,
        case when loss_status in ('defect', 'not_applicable') then loss_status else 'loss' end, count(*) from mart_lgd_defaults group by 1,2""")}
    rows, cols = ["liquidated", "other"], ["loss", "defect", "not_applicable"]
    for o in rows:
        for s in cols:
            b.cell(f"lgd.{o}.{s}", n.get((o, s), 0))
        b.total(f"lgd.{o}.all", [f"lgd.{o}.{s}" for s in cols])
    for s in cols:
        b.total(f"lgd.all.{s}", [f"lgd.{o}.{s}" for o in rows])
    b.total("lgd.all.all", [f"lgd.{o}.all" for o in rows])
    b.total("lgd.all.all", [f"lgd.all.{s}" for s in cols])
    labels = {"liquidated": "liquidated", "other": "prepaid, cured, censored or unresolved", "all": "all"}
    b.tables.append({"title": "LGD episodes: outcome by loss status",
                     "note": "`with a loss status` covers observed, true_zero, too_recent, suspect_zero and missing_components.",
                     "columns": ["outcome", "with a loss status", "defect", "not_applicable", "all"],
                     "rows": [[labels[o], *[b.cell(f"lgd.{o}.{s}") for s in [*cols, "all"]]] for o in [*rows, "all"]]})


DISASTER_MONTHS = "select loan_id, year(period) * 12 + month(period) - 1 as period_idx from stg_perf where disaster_flag = 'Y'"


def disaster_episode_table(q, b: Builder) -> None:
    # An open episode has no end month: int_episode_merged can carry an earlier cure month for it, so end_type decides.
    n = {(y, f, o): c for y, f, o, c in q(f"""with d as ({DISASTER_MONTHS}),
        e as (select l.loan_id, l.episode_id, year(l.default_date) as y, l.outcome, m.start_idx,
                     case when m.end_type = 'open' then 999999 else m.end_idx end as last_idx
              from mart_lgd_defaults l join int_episode_merged m using (loan_id, episode_id)
              where year(l.default_date) between {YEARS[0]} and {YEARS[-1]}),
        x as (select e.y, e.outcome, e.loan_id, e.episode_id, count(d.loan_id) > 0 as flag
              from e left join d on d.loan_id = e.loan_id and d.period_idx between e.start_idx and e.last_idx group by all)
        select y, case when flag then 'Y' else 'N' end,
               case when outcome in ('censored', 'unresolved') then 'censored_unresolved' else outcome end, count(*) from x group by all""")}
    out = []
    for y in YEARS:
        for f in "YN":
            for o in OUTCOMES:
                b.cell(f"dis.{y}.{f}.{o}", n.get((y, f, o), 0))
            b.total(f"dis.{y}.{f}.all", [f"dis.{y}.{f}.{o}" for o in OUTCOMES])
        for o in [*OUTCOMES, "all"]:
            b.total(f"dis.{y}.all.{o}", [f"dis.{y}.Y.{o}", f"dis.{y}.N.{o}"])
        b.total(f"dis.{y}.all.all", [f"dis.{y}.all.{o}" for o in OUTCOMES])
        out += [[str(y), label, *[b.cell(f"dis.{y}.{f}.{o}") for o in [*OUTCOMES, "all"]]] for f, label in (("Y", "Y"), ("N", "no"), ("all", "all"))]
    b.tables.append({"title": "Default episodes starting 2016-2018: disaster flag by outcome",
                     "note": "Flag Y: `Delinquency Due to Disaster` is Y in at least one month of the (merged) episode.",
                     "columns": ["default year", "disaster flag", "liquidated", "prepaid", "cured", "censored or unresolved", "all"], "rows": out})


def disaster_pd_table(q, b: Builder) -> None:
    rows = q(f"""with d as ({DISASTER_MONTHS}),
        p as (select loan_id, obs_date, year(obs_date) as y, default_12m, year(obs_date) * 12 + month(obs_date) - 1 as t
              from mart_pd_panel where year(obs_date) between {YEARS[0]} and {YEARS[-1]}),
        first_ep as (select p.loan_id, p.obs_date, p.y, e.start_idx, case when e.end_type = 'open' then 999999 else e.end_idx end as last_idx
              from p join int_default_episodes e on e.loan_id = p.loan_id and e.start_idx between p.t + 1 and p.t + 12
              where p.default_12m = 1 qualify row_number() over (partition by p.loan_id, p.obs_date order by e.start_idx) = 1),
        flagged as (select f.y, f.loan_id, f.obs_date, count(d.loan_id) > 0 as flag
              from first_ep f left join d on d.loan_id = f.loan_id and d.period_idx between f.start_idx and f.last_idx group by all),
        totals as (select y, count(*) as n, sum(default_12m) as defaults from p group by y),
        split as (select y, count(*) filter (where flag) as with_flag, count(*) filter (where not flag) as without_flag from flagged group by y)
        select y, n, defaults, with_flag, without_flag from totals join split using (y) order by y""")
    out = []
    for y, n, defaults, with_flag, without_flag in rows:
        pre = f"pd.{y}."
        b.cell(pre + "rows", n)
        b.cell(pre + "flag", with_flag)
        b.cell(pre + "noflag", without_flag)
        b.cell(pre + "defaults", defaults)
        b.total(pre + "defaults", [pre + "flag", pre + "noflag"])  # also checks every default found its episode
        b.cell(pre + "nodefault", n - defaults)
        b.total(pre + "rows", [pre + "defaults", pre + "nodefault"])
        out.append([str(y), b.cell(pre + "rows"), b.cell(pre + "defaults"), {"rate": [pre + "defaults", pre + "rows"]},
                    b.cell(pre + "flag"), {"rate": [pre + "flag", pre + "rows"]}, b.cell(pre + "noflag"), {"rate": [pre + "noflag", pre + "rows"]}])
    b.tables.append({"title": "default_12m by observation year, split by the disaster flag of the default episode (loan-quarters)",
                     "note": "The episode is the first one starting in t+1..t+12. The flag looks at the whole episode. Rates are % of all rows of the year.",
                     "columns": ["year", "rows", "defaults", "rate %", "flag Y", "rate %", "no flag", "rate %"], "rows": out})


def censored_table(q, b: Builder) -> None:
    # codes 16 and 96 are published together: separately, single vintages hold fewer than 30
    rec = {(v, o): n for v, o, n in q("select vintage, outcome, n from pd_panel_reconciliation")}
    vints = sorted({v for v, _ in rec})
    for v in vints:
        pre = f"cen.{v}."
        b.cell(pre + "candidates", sum(n for (vv, _), n in rec.items() if vv == v))
        b.cell(pre + "both", rec.get((v, "censored_code_16"), 0) + rec.get((v, "censored_code_96"), 0))
        b.cell(pre + "other", b.values[pre + "candidates"] - b.values[pre + "both"])
        b.total(pre + "candidates", [pre + "both", pre + "other"])
    for c in ["candidates", "both", "other"]:
        b.total(f"cen.all.{c}", [f"cen.{v}.{c}" for v in vints])
    b.total("cen.all.candidates", ["cen.all.both", "cen.all.other"])
    b.tables.append({"title": "PD panel: loan-quarters excluded as censored (zero balance codes 16 and 96)",
                     "columns": ["vintage", "candidates", "excluded (16 or 96)", "% of candidates"],
                     "rows": [[str(v), b.cell(f"cen.{v}.candidates"), b.cell(f"cen.{v}.both"), {"rate": [f"cen.{v}.both", f"cen.{v}.candidates"]}]
                              for v in [*vints, "all"]]})


def public_cells(values: dict) -> tuple:
    """Cells a reader knows without this publication, so hiding them protects nothing: the sample size per vintage and no HARP loans
    before the programme (zero counts)."""
    return tuple(c for c, v in values.items()
                 if c.startswith("harp.") and (c.endswith(".loans") or (v == 0 and c.rsplit(".", 1)[1] in ("harp", "dti_missing_harp"))))


def readme_block(pub: dict, params: dict) -> str:
    def n(cid: str) -> str:
        c = pub["cells"][cid]
        return {None: f"{c['v']:,}" if c["v"] is not None else "", "<30": "fewer than 30", "s": "a suppressed number of"}[c["m"]]

    def pct(num: str, den: str) -> str:
        return publish.text(pub, {"rate": [num, den]})

    ex = "; ".join(f"{e['expected_mismatches']} loan in vintage {e['vintage']}" for e in params["id_year_exceptions"])
    return "\n".join([
        BEGIN,
        "Counts come from [reports/phase1_checks.md](reports/phase1_checks.md).",
        "",
        "## Limitations",
        "",
        f"- **Defect liquidations have no LGD.** {n('lgd.liquidated.defect')} liquidated episodes carry `loss_status = defect`.",
        f"- **Censoring on zero balance codes 16 and 96 biases PD.** {n('cen.all.both')} loan-quarters are excluded "
        f"({pct('cen.all.both', 'cen.all.candidates')}% of candidates), because these exits are not counted as defaults.",
        f"- **Disaster-related delinquencies in 2017 and 2018.** Of the default episodes starting in 2017, {n('dis.2017.Y.all')} of "
        f"{n('dis.2017.all.all')} carried the disaster flag; in 2018, {n('dis.2018.Y.all')} of {n('dis.2018.all.all')}. "
        "Default rates of those observation years include them.",
        f"- **Loan identifier year differing from the file vintage** ({ex}). The guide defines `YYQn` as origination year and quarter. "
        "The loan is kept in its file's vintage, because the sample file is the authority for vintage membership; the guide does not explain the "
        "difference. The count rule is `id_year_exceptions` in `config/params.yml`.",
        "",
        "## Data-quality notes",
        "",
        "- UPB is rounded to the nearest $1,000 up to loan month 6 (for unmodified loans, per the guide), so early balances are approximate.",
        END,
    ])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="real", choices=config.PROFILES)
    a = ap.parse_args()
    p = config.paths(a.profile)
    con = config.connect(p["db"], p["tmp"] / "duck", read_only=True)

    def q(sql: str) -> list:
        return con.execute(sql).fetchall()

    b = Builder()
    for build_table in (harp_table, disaster_episode_table, disaster_pd_table, lgd_table, censored_table):
        build_table(q, b)
    con.close()
    pub_fixed = public_cells(b.values)
    pub = publish.make(b.values, b.relations, b.tables, fixed=pub_fixed)
    if problems := publish.check(pub):
        raise SystemExit("publication breaks the suppression rule: " + "; ".join(problems[:10]))
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps(pub, indent=1) + "\n")
    MD_PATH.write_text(publish.render(pub))
    old = README.read_text() if README.exists() else "# Credit Risk Lab\n"
    head = old.split(BEGIN)[0] if BEGIN in old else old.split("## Data-quality notes")[0]
    tail = old.split(END)[1] if END in old else "\n"
    README.write_text(head.rstrip() + "\n\n" + readme_block(pub, config.load_params(a.profile)) + tail)
    marks = [c["m"] for c in pub["cells"].values()]
    print(f"cells={len(marks)} primary(<30)={marks.count('<30')} complementary(s)={marks.count('s')}")


if __name__ == "__main__":
    main()
