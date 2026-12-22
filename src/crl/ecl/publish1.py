"""Publish the Stop 1 tables: reports/json/ecl_satellite.json, ecl_curves.json and ecl_scenarios.json (counts suppressed jointly).

  python -m crl.ecl.publish1 --profile real
"""
from __future__ import annotations

import argparse
import json

from crl import config, publish
from crl.ecl.portfolio import as_results, ecl_dir, json_dir


def write(profile: str, name: str, pub: dict) -> None:
    if problems := publish.check(pub):
        raise SystemExit(f"{name}: " + "; ".join(problems))
    (json_dir(profile) / name).write_text(json.dumps(pub, indent=1, sort_keys=True))


def satellite(profile: str) -> None:
    res = json.loads((ecl_dir(profile) / "satellite.json").read_text())
    values, relations = {}, []
    for part in ("dev", "oot"):
        rows = res[f"{part}_by_year"]
        for r in rows:
            y = r["year"]
            values[f"sat.{part}.{y}.rows"], values[f"sat.{part}.{y}.defaults"] = r["rows"], r["defaults"]
            values[f"sat.{part}.{y}.disaster"] = r["defaults_disaster"]
        for k in ("rows", "defaults", "disaster"):
            values[f"sat.{part}.{k}"] = sum(values[f"sat.{part}.{r['year']}.{k}"] for r in rows)
            relations.append([f"sat.{part}.{k}", [f"sat.{part}.{r['year']}.{k}" for r in rows]])
    pub = publish.make(values, relations, [], loans={k: v for k, v in values.items() if k.endswith(".rows")})
    fit = res["fit"]
    pub = as_results(pub, coef=fit["coef"], se=fit["se"], p=fit["p"], z=fit["z"], expected_sign=res["expected_sign"],
               wrong_sign=res["wrong_sign"], check_phase2={k: v["max_abs_diff"] for k, v in res["check_phase2"].items()},
               years={part: [{k: v for k, v in r.items() if k not in ("rows", "loans", "defaults", "defaults_disaster")}
                             for r in res[f"{part}_by_year"]] for part in ("dev", "oot")},
               macro_mean=fit["macro_mean"],
               previous={"coef": res["previous"]["fit"]["coef"], "se": res["previous"]["fit"]["se"], "p": res["previous"]["fit"]["p"],
                         "macro_mean": res["previous"]["fit"]["macro_mean"],
                         "years": {part: [{k: v for k, v in r.items() if k not in ("rows", "loans", "defaults", "defaults_disaster")}
                                          for r in res["previous"][f"{part}_by_year"]] for part in ("dev", "oot")}},
               intercept_sensitivity={**{k: v for k, v in res["intercept_sensitivity"].items() if k != "oot_by_year"},
                                      "oot_predicted": {str(r["year"]): r["predicted_satellite"] for r in res["intercept_sensitivity"]["oot_by_year"]}})
    write(profile, "ecl_satellite.json", pub)


def curves(profile: str) -> None:
    res = json.loads((ecl_dir(profile) / "curves.json").read_text())
    values, relations, loans = {}, [], {}
    bands = res["bands"]
    for i, b in enumerate(bands):
        for k in ("rows", "defaults", "prepayments"):
            values[f"cur.{i}.{k}"] = b[k]
        loans[f"cur.{i}.rows"] = b["loans"]
    for k in ("rows", "defaults", "prepayments"):
        values[f"cur.{k}"] = sum(b[k] for b in bands)
        relations.append([f"cur.{k}", [f"cur.{i}.{k}" for i in range(len(bands))]])
    pub = publish.make(values, relations, [], loans=loans)
    pub = as_results(pub, min_defaults=res["min_defaults"], max_age_observed=res["max_age_observed"],
               bands=[{"age_first": b["age_first"], "age_last": b["age_last"], "open_ended": b["open_ended"]} for b in bands])
    write(profile, "ecl_curves.json", pub)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=config.PROFILES, default="real")
    a = ap.parse_args()
    satellite(a.profile)
    curves(a.profile)
    print("published ecl_satellite.json, ecl_curves.json")
