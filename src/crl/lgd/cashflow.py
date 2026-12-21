"""Economic LGD of one liquidated episode, from the loss components as filed. Pure functions over arrays.

  LGD = (EAD - PV(recoveries) + PV(expenses)) / EAD

Signs: in the files recoveries (net sale proceeds, MI, non-MI) are NEGATIVE and expenses positive, so recoveries = -(sum of the fields).
A field with the other sign is kept as filed (it lowers the recovery or the expense) and counted, never flipped. A missing MI or non-MI
recovery is 0. Balance paid down after default, max(EAD - removal UPB, 0), is also a recovery; removal UPB above EAD is not counted.
All cash flows are dated at resolution and discounted monthly at (annual rate + add-on) / 12. Delinquent accrued interest and cramdown
costs are not used.
"""
from __future__ import annotations

import numpy as np


def paid_down(ead, removal_upb):
    return np.maximum(np.asarray(ead, float) - np.asarray(removal_upb, float), 0.0)


def discount_factor(rate_pct, months, addon_pp: float = 0.0):
    return (1.0 + (np.asarray(rate_pct, float) + addon_pp) / 1200.0) ** -np.asarray(months, float)


def raw_lgd(ead, removal_upb, net_sales_proceeds, mi_recoveries, non_mi_recoveries, total_expenses, rate_pct, months, addon_pp: float = 0.0):
    """Before floor and cap. Required inputs must not be missing (checked); only MI and non-MI recoveries may be."""
    required = {"ead": ead, "removal_upb": removal_upb, "net_sales_proceeds": net_sales_proceeds, "total_expenses": total_expenses,
                "rate": rate_pct, "months": months}
    for name, v in required.items():
        if np.isnan(np.asarray(v, float)).any():
            raise ValueError(f"{name} is missing on an episode whose LGD must be computed")
    ead = np.asarray(ead, float)
    if (ead <= 0).any():
        raise ValueError("balance at default is not positive")
    mi, non_mi = np.nan_to_num(np.asarray(mi_recoveries, float)), np.nan_to_num(np.asarray(non_mi_recoveries, float))
    recoveries = -(np.asarray(net_sales_proceeds, float) + mi + non_mi) + paid_down(ead, removal_upb)
    df = discount_factor(rate_pct, months, addon_pp)
    return (ead - recoveries * df + np.asarray(total_expenses, float) * df) / ead


def floored(raw):
    return np.maximum(raw, 0.0)


def target(raw):
    """Model target: floored at 0 and capped at 1."""
    return np.clip(raw, 0.0, 1.0)
