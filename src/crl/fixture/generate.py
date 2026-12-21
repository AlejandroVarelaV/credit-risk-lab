"""Synthetic, seeded fixture: invented loans written in the documented file layout (config/layout.yml).

Nothing here is derived from real rows. Output (per profile root, default data/fixture):
  raw/sample_YYYY.zip (sample_orig_YYYY.txt + sample_perf_YYYY.txt, pipe-delimited, no header)
  macro/macro.parquet (synthetic UNRATE, USSTHPI and state indices; WY deliberately has no index)
"""
from __future__ import annotations

import argparse
import random
import shutil
import zipfile
from pathlib import Path

from crl import config
from crl.fixture.cases import DEFAULT_ORIG, Loss, Spec, case_ids, months, specs

SEED = 20260101
N_FILLER = {2006: 140, 2007: 180, 2008: 170}
FILLER_STATES = ["CA", "TX", "FL", "NY", "OH", "AZ", "NV", "MI", "GA", "IL", "VA", "WA"]
ELTV_START = "201704"


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def _q(first_pay: str) -> int:
    orig_month = int(first_pay[4:]) - 2
    return (orig_month - 1) // 3 + 1


def orig_row(loan_id: str, vintage: int, first_pay: str, o: dict, layout: dict) -> str:
    o = {**DEFAULT_ORIG, **o}
    fp = int(first_pay[:4]) * 12 + int(first_pay[4:]) - 1
    maturity = fp + o["orig_term"] - 1
    vals = {
        "fico": o["fico"], "first_payment_date": first_pay, "first_time_homebuyer": "N",
        "maturity_date": f"{maturity // 12:04d}{maturity % 12 + 1:02d}", "msa": None, "mi_pct": o["mi_pct"],
        "units": o["units"], "occupancy": o["occupancy"], "cltv": o["cltv"], "dti": o["dti"],
        "orig_upb": float(o["orig_upb"]), "ltv": o["ltv"], "orig_rate": f"{o['orig_rate']:.3f}", "channel": o["channel"],
        "prepay_penalty": "N", "amortization_type": "FRM", "state": o["state"], "property_type": o["property_type"],
        "postal_code": "900", "loan_id": loan_id, "purpose": o["purpose"], "orig_term": o["orig_term"],
        "n_borrowers": o["n_borrowers"], "seller_name": "SYNTHETIC SELLER", "super_conforming": None,
        "pre_harp_loan_id": None, "special_eligibility": None, "harp": o.get("harp"), "valuation_method": None,
        "io_indicator": "N", "vantage4": None,
    }
    assert [f["name"] for f in layout["orig"]] == list(vals), "fixture orig row does not follow layout.yml"
    return "|".join(_fmt(v) for v in vals.values())


def perf_rows(loan_id: str, first_pay: str, orig: dict, status: dict, mod_y: list[str], omit: set[str],
              zb: tuple[str, str] | None, loss: Loss | None, defect_date: str | None, stop_after: str | None,
              data_end: str, layout: dict) -> list[str]:
    o = {**DEFAULT_ORIG, **orig}
    last = zb[0] if zb else (stop_after or data_end)
    rows, prev_upb = [], o["orig_upb"]
    first_mod = min(mod_y) if mod_y else None
    for age, p in enumerate(months(first_pay, last)):
        if p in omit:
            continue
        is_zb = zb is not None and p == zb[0]
        upb = round(o["orig_upb"] * (1 - 0.0025 * age), 2)
        modflag = "Y" if p in mod_y else ("P" if first_mod and p > first_mod else None)
        v = {f["name"]: None for f in layout["perf"]}
        v.update(loan_id=loan_id, period=p, upb=0.0 if is_zb else upb, status=status.get(p, "00"), loan_age=age,
                 remaining_months=max(o["orig_term"] - age, 0), mod_flag=modflag, current_rate=f"{o['orig_rate']:.3f}",
                 non_int_bearing_upb=0.0, cum_mod_costs=1500.0 if first_mod and p >= first_mod else 0.0,
                 eltv=75 if p >= ELTV_START else None, int_bearing_upb=0.0 if is_zb else upb, servicer_name="OTHER")
        if is_zb:
            v.update(zb_code=zb[1], zb_date=p, zb_removal_upb=prev_upb)
            if defect_date:
                v["defect_settlement_date"] = defect_date
            elif loss is not None and zb[1] in ("02", "03", "09", "15"):
                exp = [loss.legal, loss.maint, loss.taxes, loss.misc]
                total = loss.total if loss.total is not None else (
                    float(sum(exp)) if all(e is not None for e in exp) else None)
                v.update(zb_removal_upb=loss.removal if loss.removal is not None else prev_upb,
                         net_sales_proceeds=loss.nsp, delinquent_accrued_interest=loss.dai, legal_costs=loss.legal,
                         maintenance_costs=loss.maint, taxes_insurance=loss.taxes, misc_expenses=loss.misc,
                         total_expenses=total, mi_recoveries=loss.mi, non_mi_recoveries=loss.non_mi,
                         actual_loss=loss.actual, cramdown_costs=loss.cramdown)
            elif zb[1] == "16":
                pass
        prev_upb = upb
        rows.append("|".join(_fmt(x) for x in v.values()))
    return rows


def _filler(rng: random.Random, vintage: int, n: int, seq: int, data_end: str, layout: dict):
    """Random loans: simple delinquency Markov chain. Returns (orig_rows, perf_rows, next_seq)."""
    o_rows, p_rows = [], []
    for _ in range(n):
        fp = f"{vintage}{rng.randint(3, 12):02d}"
        loan_id = f"F{vintage % 100:02d}Q{_q(fp)}{seq:07d}"
        seq += 1
        risky = rng.random() < 0.35
        orig = dict(fico=int(min(max(rng.gauss(690 if risky else 740, 40), 520), 830)), ltv=rng.randint(55, 97),
                    orig_rate=round(rng.uniform(5.0, 7.0), 3), state=rng.choice(FILLER_STATES),
                    orig_upb=float(rng.randrange(100, 400) * 1000), dti=rng.randint(15, 50),
                    purpose=rng.choice("PCN"), occupancy=rng.choice("PPPI"), property_type=rng.choice(["SF", "SF", "PU", "CO"]),
                    channel=rng.choice("RBC"), units=1, n_borrowers=rng.choice([1, 2]), mi_pct=rng.choice([0, 0, 25]))
        orig["cltv"] = orig["ltv"]
        if seq % 10 == 0:
            orig["orig_term"] = 240   # deterministic (no random draw): exercises the 15-year PMMS rule
        status, mod_y, omit = {}, [], set()
        s, zb, loss = 0, None, None
        for p in months(fp, data_end):
            if p == fp:
                continue
            r = rng.random()
            if s == 0:
                if r < 0.007:
                    zb = (p, "01")
                elif r < 0.0072:
                    zb = (p, "16")
                elif r < (0.012 if risky else 0.0012):
                    s = 1
            elif s == 1:
                s = 0 if r < 0.5 else (2 if r < 0.8 else 1)
            elif s == 2:
                s = 0 if r < 0.2 else (1 if r < 0.4 else (3 if r < 0.9 else 2))
            else:
                if r < 0.06:
                    s = 0
                elif r < 0.55:
                    s = min(s + 1, 12)
                if s >= 5 and rng.random() < 0.10:
                    code = rng.choices(["02", "03", "09", "15"], [0.1, 0.35, 0.5, 0.05])[0]
                    zb = (p, code)
                if s >= 3 and rng.random() < 0.02 and not mod_y:
                    mod_y.append(p)
            if rng.random() < 0.002:
                status[p] = "XX"
            elif rng.random() < 0.004 and zb is None:
                omit.add(p)
            else:
                status[p] = "RA" if (s >= 6 and rng.random() < 0.3) else f"{s:02d}"
            if zb:
                status[p] = status.get(p, f"{s:02d}") if status.get(p) != "XX" else "02"
                break
        if zb and zb[1] in ("02", "03", "09", "15"):
            fp_idx = int(fp[:4]) * 12 + int(fp[4:]) - 1
            z_idx = int(zb[0][:4]) * 12 + int(zb[0][4:]) - 1
            upb = round(orig["orig_upb"] * (1 - 0.0025 * (z_idx - fp_idx - 1)), 2)
            if zb[0] >= "202104":
                loss = Loss()                      # too recent: Freddie Mac sets loss fields to null
            else:
                nsp = round(-upb * rng.uniform(0.55, 1.0), 2)
                dai = round(upb * orig["orig_rate"] / 1200 * rng.randint(6, 24) * 0.5, 2)
                comps = [round(rng.uniform(500, 5000), 2) for _ in range(4)]
                mi = round(-upb * rng.uniform(0.05, 0.25), 2) if orig["mi_pct"] else None
                non_mi = round(-rng.uniform(100, 900), 2) if rng.random() < 0.2 else None
                actual = round(upb + nsp + dai + sum(comps) + (mi or 0) + (non_mi or 0), 2)
                loss = Loss(removal=upb, nsp=nsp, dai=dai, legal=comps[0], maint=comps[1], taxes=comps[2], misc=comps[3],
                            mi=mi, non_mi=non_mi, actual=actual)
        o_rows.append(orig_row(loan_id, vintage, fp, orig, layout))
        p_rows.append(perf_rows(loan_id, fp, orig, status, mod_y, omit, zb, loss, None, None, data_end, layout))
    return o_rows, p_rows, seq


def macro_rows(params: dict) -> list[tuple]:
    import math

    m = params["macro"]
    rows, nat = [], {}
    q = 0
    for year in range(1999, 2022):
        for qm in (1, 4, 7, 10):
            if year == 2021 and qm > 4:
                continue
            g = 0.015 if year < 2007 else (-0.02 if year <= 2010 else 0.01)
            nat[(year, qm)] = (nat.get((year, qm - 3) if qm > 1 else (year - 1, 10), 100.0)) * math.exp(g)
            q += 1
    for (y, mth), v in nat.items():
        rows.append((m["national_hpi"], f"{y}-{mth:02d}-01", round(v, 3)))
        for k, st in enumerate(m["states"]):
            if st == "WY":
                continue
            rows.append((st + m["state_hpi_suffix"], f"{y}-{mth:02d}-01",
                         round(v * (1 + 0.1 * math.sin(k + (y * 4 + mth // 3) / 10.0)), 3)))
    for y in range(1999, 2022):
        for mth in range(1, 13):
            if y == 2021 and mth > 6:
                continue
            rows.append((m["unemployment"], f"{y}-{mth:02d}-01", round(5 + 2.5 * math.sin((y * 12 + mth) / 20.0) + 0.5 * math.cos(mth), 3)))
    import datetime as _dt

    d = _dt.date(1999, 1, 7)  # weekly, Thursdays: synthetic PMMS series (no network)
    while d <= _dt.date(2021, 6, 30):
        w = (d.year * 12 + d.month) / 18.0
        rows.append((m["pmms_30y"], d.isoformat(), round(6.0 + 1.2 * math.sin(w) + 0.05 * math.cos(d.toordinal() / 3.0), 3)))
        if d.year >= 1999:
            rows.append((m["pmms_15y"], d.isoformat(), round(5.5 + 1.2 * math.sin(w) + 0.05 * math.cos(d.toordinal() / 3.0), 3)))
        d += _dt.timedelta(days=7)
    return rows


def generate(profile_root: Path | None = None, seed: int = SEED) -> dict:
    params = config.load_params("fixture")
    layout = config.load_layout()
    p = config.paths("fixture", profile_root)
    shutil.rmtree(p["base"], ignore_errors=True)
    p["raw"].mkdir(parents=True)
    p["macro"].mkdir(parents=True)
    data_end = params["data_end"].replace("-", "")
    rng = random.Random(seed)
    ids = case_ids()
    spec_by_v: dict[int, list[Spec]] = {}
    for s in specs():
        spec_by_v.setdefault(s.vintage, []).append(s)
    counts = {}
    for v in config.vintages("fixture"):
        o_rows, p_rows = [], []
        for s in spec_by_v.get(v, []):
            fp = s.first_pay or f"{v}03"
            o_rows.append(orig_row(ids[s.name], v, fp, s.orig, layout))
            p_rows.append(perf_rows(ids[s.name], fp, s.orig, s.status, s.mod_y, set(s.omit), s.zb, s.loss, s.defect_date,
                                    s.stop_after, data_end, layout))
        fo, fpf, _ = _filler(rng, v, N_FILLER[v], 1000000, data_end, layout)
        o_rows += fo
        p_rows += fpf
        work = p["tmp"] / f"gen_{v}"
        work.mkdir(parents=True)
        (work / f"sample_orig_{v}.txt").write_text("\n".join(o_rows) + "\n")
        (work / f"sample_perf_{v}.txt").write_text("\n".join(r for rows in p_rows for r in rows) + "\n")
        with zipfile.ZipFile(p["raw"] / f"sample_{v}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for n in (f"sample_orig_{v}.txt", f"sample_perf_{v}.txt"):
                z.write(work / n, n)
        shutil.rmtree(work)
        counts[v] = {"orig": len(o_rows), "perf": sum(len(r) for r in p_rows)}
    con = config.connect(":memory:", p["tmp"] / "duck")
    con.execute("CREATE TABLE m (series_id VARCHAR, ref_date DATE, value DOUBLE)")
    con.executemany("INSERT INTO m VALUES (?, ?, ?)", macro_rows(params))
    con.execute(f"COPY (SELECT *, DATE '2021-07-01' AS pull_date FROM m) TO '{p['macro'] / 'macro.parquet'}' (FORMAT parquet)")
    con.close()
    config.dump_json(p["base"] / "fixture_manifest.json", {"seed": seed, "counts": counts, "case_ids": ids})
    return {"counts": counts, "cases": len(ids)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root")
    a = ap.parse_args()
    print(generate(Path(a.root) if a.root else None))
