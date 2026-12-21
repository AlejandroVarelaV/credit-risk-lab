"""Load December-snapshot rows of one split with low memory (strings as categories), and build the two model matrices."""
from __future__ import annotations

import numpy as np
import pandas as pd

from crl import config
from crl.pd import binning
from crl.pd.extract import out_path

CAT_COLS = ["purpose", "occupancy", "property_type", "channel", "state", "harp_indicator"]
ID_COLS = ["loan_id", "obs_year", "default_12m", "disaster_default"]


def collapse_expr(col: str, collapse: dict) -> str:
    """SELECT expression of a column, with the declared category groups merged (a missing value stays missing)."""
    if col not in collapse:
        return col
    arms = "".join(f" when {col} in ({', '.join(repr(m) for m in members)}) then {target!r}" for target, members in collapse[col].items())
    return f"case{arms} else {col} end as {col}"


def load(profile: str, split: str, columns: list[str] | None = None) -> pd.DataFrame:
    p = config.load_params(profile)["pd"]
    cols = list(dict.fromkeys(columns or [*p["candidates"], *p.get("evidence_columns", [])]))
    collapse = p.get("collapse_categories", {})

    con = config.connect(":memory:")
    tbl = con.sql(f"select {', '.join(dict.fromkeys([*ID_COLS, *(collapse_expr(c, collapse) for c in cols)]))} from read_parquet('{out_path(profile)}') where split = '{split}' "  # noqa: E501
                      "order by loan_id, obs_year").to_arrow_table()
    df = tbl.to_pandas(strings_to_categorical=True)
    con.close()
    if "current_status" in df:
        cs = pd.to_numeric(df["current_status"].astype("string"), errors="coerce")
        df["current_status"] = cs.astype("float64")
    df["loan_idx"] = pd.factorize(df["loan_id"])[0].astype("int32")   # loan identity for the bootstrap; the id itself is dropped by callers
    return df


def woe_frame(specs: dict, df: pd.DataFrame, variables: list[str], aux_col: str) -> pd.DataFrame:
    return binning.woe_matrix({v: specs[v] for v in variables}, df, aux_col)


def xgb_matrix(df: pd.DataFrame, features: list[str], cat_order: dict[str, list[str]]) -> pd.DataFrame:
    """Numeric features as they are (NaN stays NaN); nominal ones as the rank of their category by training default rate."""
    out = {}
    for f in features:
        if f in cat_order:
            rank = {c: i for i, c in enumerate(cat_order[f])}
            xc = df[f].astype("category")
            per = np.array([rank.get(c, np.nan) for c in xc.cat.categories] + [np.nan], dtype="float32")
            out[f] = per[xc.cat.codes.to_numpy()]
        else:
            out[f] = pd.to_numeric(df[f], errors="coerce").to_numpy("float32")
    return pd.DataFrame(out, index=df.index)


def category_order(train: pd.DataFrame, features: list[str]) -> dict[str, list[str]]:
    """Categories of each nominal feature ordered by default rate in the training set (ties by name)."""
    out = {}
    for f in features:
        if f in CAT_COLS:
            g = train.groupby(f, observed=True)["default_12m"].mean()
            out[f] = [str(c) for c in sorted(g.index, key=lambda c: (g[c], str(c)))]
    return out
