"""Hand-built loans of the synthetic fixture. Expected results are written by hand in tests/."""
from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_ORIG = dict(fico=720, orig_upb=200000.0, ltv=80, cltv=80, dti=35, orig_rate=6.0, orig_term=360,
                    purpose="P", occupancy="P", property_type="SF", channel="R", units=1, n_borrowers=2,
                    state="CA", mi_pct=0)


@dataclass
class Loss:
    removal: float | None = None
    nsp: float | None = None
    dai: float | None = None
    legal: float | None = None
    maint: float | None = None
    taxes: float | None = None
    misc: float | None = None
    total: float | None = None      # total_expenses; default = sum of the four components when they are set
    mi: float | None = None
    non_mi: float | None = None
    actual: float | None = None
    cramdown: float | None = None


@dataclass
class Spec:
    name: str
    vintage: int = 2006
    first_pay: str | None = None            # default <vintage>03
    status: dict[str, str] = field(default_factory=dict)   # period -> status (default '00')
    mod_y: list[str] = field(default_factory=list)         # periods with flag Y (P afterwards)
    omit: list[str] = field(default_factory=list)          # periods with no record
    zb: tuple[str, str] | None = None                      # (period, code)
    loss: Loss | None = None
    defect_date: str | None = None
    stop_after: str | None = None                          # records stop, no zero balance code
    orig: dict = field(default_factory=dict)


def months(a: str, b: str) -> list[str]:
    ia, ib = int(a[:4]) * 12 + int(a[4:]) - 1, int(b[:4]) * 12 + int(b[4:]) - 1
    return [f"{i // 12:04d}{i % 12 + 1:02d}" for i in range(ia, ib + 1)]


def span(s: dict, a: str, b: str, v: str) -> dict:
    for p in months(a, b):
        s[p] = v
    return s


def _A() -> dict:           # first default episode of the re-default family (start 201003, cure 201007)
    return span({}, "201003", "201004", "03")


def specs() -> list[Spec]:
    L = Loss
    out = [
        Spec("clean"),
        Spec("prepay", zb=("201006", "01")),
        Spec("cure3", status=span(span(span({}, "201201", "201201", "01"), "201202", "201202", "02"), "201203", "201204", "03")),
        Spec("cure_mod", status=span({}, "201109", "201110", "03"), mod_y=["201110"]),
        Spec("redefault7", status={**_A(), **span({}, "201102", "201103", "03"), "201103": "04", **span({}, "201104", "201106", "RA")},
             zb=("201106", "09"),
             loss=L(removal=180000, nsp=-150000, dai=8000, legal=5000, maint=4000, taxes=2000, misc=1000, mi=-20000, non_mi=-500, actual=29500)),
        Spec("redefault12", status={**_A(), **span({}, "201107", "201109", "03")}, zb=("201109", "03"),
             loss=L(removal=160000, nsp=-120000, dai=7000, legal=3000, maint=3000, taxes=1500, misc=500, mi=-30000, actual=25000)),
        Spec("redefault9", status={**_A(), "201104": "03"}),
        Spec("redefault8", status={**_A(), "201103": "03"}),
        Spec("zb02", orig=dict(state="WY"), status={"201303": "01", "201304": "02", "201305": "02"}, zb=("201305", "02"),
             loss=L(removal=100000, nsp=-80000, dai=3000, legal=2000, maint=2000, taxes=500, misc=500, actual=28000)),
        Spec("zb03", status=span({}, "201403", "201405", "04") | {"201403": "03"}, zb=("201405", "03"),
             loss=L(removal=150000, nsp=-100000, dai=6000, legal=3000, maint=3000, taxes=1500, misc=500, mi=-25000, non_mi=-1000, actual=38000)),
        Spec("zb15", status={"201602": "02", "201603": "02"}, zb=("201603", "15"),
             loss=L(removal=120000, nsp=-90000, dai=5000, legal=0, maint=0, taxes=0, misc=0, actual=35000)),
        Spec("zb16", zb=("201410", "16")),
        Spec("zb96", status=span({}, "201103", "201105", "03"), zb=("201105", "96"), defect_date="201105"),
        Spec("defect_after", status={"201203": "03", "201204": "04", "201205": "04"}, zb=("201205", "03"), defect_date="201307"),
        Spec("xx", status={"201106": "XX"}),
        Spec("gap", status={"201203": "03"}, omit=["201206"]),
        Spec("jan2019", status={"201810": "01", "201811": "02", "201812": "02", "201901": "03", "201902": "03", "201903": "03"},
             zb=("201903", "03"), loss=L(removal=140000, nsp=-100000, dai=4000, legal=2500, maint=2500, taxes=500, misc=500, actual=50000)),
        Spec("open_covid", status=span({}, "201705", "202106", "03")),
        Spec("suspect_zero", status=span({}, "201303", "201305", "03"), zb=("201305", "03"), loss=L(removal=90000, actual=0.0)),
        Spec("true_zero", status=span({}, "201503", "201505", "03"), zb=("201505", "03"),
             loss=L(removal=100000, nsp=-100000, dai=0, legal=0, maint=0, taxes=0, misc=0, actual=0.0)),
        Spec("missing_comp", status=span({}, "201603", "201605", "03"), zb=("201605", "09"),
             loss=L(removal=130000, nsp=-90000, dai=5000, mi=-10000, actual=35000)),
        Spec("too_recent", status=span({}, "201805", "202105", "03"), zb=("202105", "03"), loss=L()),
        Spec("prepay_in_default", status=span({}, "201203", "201205", "03"), zb=("201205", "01")),
        Spec("record_stops", stop_after="201505"),
        Spec("gap_2013_06", omit=["201306"]),
        Spec("gap_2008_12", omit=["200812"]),
        Spec("missing_codes", vintage=2007, orig=dict(fico=9999, ltv=999, cltv=999, dti=999, mi_pct=999, n_borrowers=99)),
        # 01 inside the cure run: 03 (Mar), 00, 00, 01, 00, 00, 00 -> the run restarts, cure on the 3rd 00 after the 01
        Spec("cure_after_01", status={"201203": "03", "201206": "01"}),
        # default exactly 12 months after the observation date 2012-12-31 (t+12) and 13 months after it (t+13)
        Spec("default_t12", status={"201312": "03", "201401": "03"}),
        Spec("default_t13", status={"201401": "03", "201402": "03"}),
        # modified (Y) 6 months before the default, then 00s: only a modification INSIDE the episode needs 12 months
        Spec("mod_6_before_default", status={"201212": "03", "201301": "03"}, mod_y=["201106"]),
        Spec("harp_loan", orig={"harp": "Y"}),
        # default 201803, cure 201807, default again 201810 (inside the 9-month merge window), still open at data_end
        Spec("open_redefault", status=span(span({}, "201803", "201804", "03"), "201810", "202106", "03")),
    ]
    return out


def case_ids() -> dict[str, str]:
    """name -> loan id (deterministic, format PYYQnXXXXXXX with Q1 because first payment is March)."""
    return {s.name: f"F{s.vintage % 100:02d}Q1{9000001 + i:07d}" for i, s in enumerate(specs())}
