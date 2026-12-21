"""Federal Reserve 2019 supervisory scenarios: the domestic unemployment rate and house price index paths (quarterly).

Source: Board of Governors of the Federal Reserve System, "2019 Supervisory Scenarios for Annual Stress Tests Required under the Dodd-Frank Act
Stress Testing Rules and the Capital Plan Rule", February 2019, Tables 1.A (history), 2.A (baseline), 3.A (adverse), 4.A (severely adverse).
The tables are HTML on the publication page; they are parsed once and cached in config/scenarios/ (public data, tracked), with the page's
SHA-256 and the retrieval date. The network is used only when the cache is missing.

  python -m crl.ecl.scenarios          -> config/scenarios/fed_2019.csv and fed_2019.meta.json
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import urllib.request
from html.parser import HTMLParser

import pandas as pd

from crl import config

UNEMP_COL, HPI_COL, N_FIELDS = 5, 14, 17     # data rows of the domestic tables: Date, 12 macro variables, then Dow Jones, HPI, CRE, VIX


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self.heads: list[str] = []
        self._row: list[str] | None = None
        self._cell: str | None = None
        self._head: str | None = None
        self._in_table = False

    def handle_starttag(self, tag, attrs):
        if tag == "h5" and "tablehead" in (dict(attrs).get("class") or ""):
            self._head = ""
        elif tag == "table":
            self.tables.append([])
            self._in_table = True
        elif tag == "tr" and self._in_table:
            self._row = []
            self.tables[-1].append(self._row)
        elif tag in ("td", "th") and self._row is not None:
            self._cell = ""

    def handle_endtag(self, tag):
        if tag == "h5" and self._head is not None:
            self.heads.append(" ".join(self._head.split()))
            self._head = None
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join(self._cell.split()))
            self._cell = None
        elif tag == "table":
            self._in_table, self._row = False, None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell += data
        if self._head is not None:
            self._head += data


def parse(html: str, params: dict) -> pd.DataFrame:
    """Rows (scenario, quarter, unemployment, hpi) for the history and the three scenarios. A table that is missing or malformed fails."""
    p = _Tables()
    p.feed(html)
    s = params["ecl"]["scenarios"]
    want = {"history": s["history_table"], **s["tables"]}
    data_tables = [t for t in p.tables if len(t) >= 10]      # the headings and these tables are in the same order
    if len(data_tables) != len(p.heads):
        raise ValueError("the scenario page has a different number of tables and headings than expected")
    out = []
    for name, number in want.items():
        idx = [i for i, h in enumerate(p.heads) if re.match(rf"Table {re.escape(number)}\.", h)]
        if len(idx) != 1:
            raise ValueError(f"table {number} not found exactly once on the scenario page")
        rows = [r for r in data_tables[idx[0]] if len(r) == N_FIELDS and re.fullmatch(r"Q[1-4] \d{4}", r[0])]
        if not rows:
            raise ValueError(f"table {number} holds no data rows")
        for r in rows:
            q = f"{r[0][3:]}Q{r[0][1]}"
            out.append({"scenario": name, "quarter": q, "unemployment": float(r[UNEMP_COL]), "hpi": float(r[HPI_COL].replace(",", ""))})
    df = pd.DataFrame(out)
    for name in s["tables"]:
        qs = df[df["scenario"] == name]["quarter"].tolist()
        if qs[0] != s["first_quarter"] or qs[-1] != s["last_quarter"] or len(qs) != 13:
            raise ValueError(f"scenario {name}: quarters {qs[0]}..{qs[-1]} ({len(qs)}) differ from the declared 13 quarters")
    return df


def fetch(params: dict) -> tuple[pd.DataFrame, dict]:
    url = params["ecl"]["scenarios"]["page"]
    req = urllib.request.Request(url, headers={"User-Agent": "credit-risk-lab-research"})
    body = urllib.request.urlopen(req, timeout=60).read()
    meta = {"source": "Board of Governors of the Federal Reserve System, 2019 Supervisory Scenarios (February 2019)", "url": url,
            "retrieved": dt.date.today().isoformat(), "page_sha256": hashlib.sha256(body).hexdigest(), "page_bytes": len(body),
            "tables": params["ecl"]["scenarios"]["tables"], "history_table": params["ecl"]["scenarios"]["history_table"],
            "note": "Index levels and rates are published rounded (house price index to the nearest integer, rates to one decimal)."}
    return parse(body.decode("utf-8"), params), meta


def cache_path(params: dict):
    return config.ROOT / params["ecl"]["scenarios"]["cache"]


def load(params: dict | None = None, refresh: bool = False) -> tuple[pd.DataFrame, dict]:
    params = params or config.load_params("real")
    path = cache_path(params)
    meta_path = path.with_suffix(".meta.json")
    if refresh or not path.exists():
        df, meta = fetch(params)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False, quoting=csv.QUOTE_MINIMAL)
        meta_path.write_text(json.dumps(meta, indent=1, sort_keys=True))
    return pd.read_csv(path), json.loads(meta_path.read_text())


def paths(df: pd.DataFrame) -> dict:
    """{scenario: DataFrame(quarter, unemployment, hpi)} for the three scenarios, the history apart."""
    return {n: g[["quarter", "unemployment", "hpi"]].reset_index(drop=True) for n, g in df.groupby("scenario", sort=False)}


if __name__ == "__main__":
    d, m = load(refresh=True)
    print(f"{len(d)} rows, sha256 {m['page_sha256'][:12]}, retrieved {m['retrieved']}")
