"""Monthly rollup and walk-forward parameter selection.

For each base combo (pair, strategy, side) and each month m, I score every
parameter set on a recency-weighted Sharpe over the ``window`` months that end
at m-1, pick the best one (if it clears ``min_sharpe``), and trade it in month
m. Only trades *entered* in month m count toward month m's out-of-sample
return, so the selection never sees the month it is scored on.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Recency weights over a 60-month window, as in the original research.
WEIGHT_BUCKETS = ((3, 0.20), (12, 0.20), (24, 0.25), (36, 0.12), (48, 0.12), (60, 0.12))


def recency_weights(window: int = 60) -> np.ndarray:
    """Weights for a trailing window, oldest first, summing to 1."""
    w = np.zeros(window)
    prev = 0
    for edge, weight in WEIGHT_BUCKETS:
        lo, hi = prev, min(edge, window)
        if hi > lo:
            w[lo:hi] = weight / (hi - lo)
        prev = edge
    w = w[::-1]  # index 0 = oldest month
    return w / w.sum()


def monthly_returns(trades: pd.DataFrame, by: str = "exit_date",
                    include_open: bool = False) -> pd.DataFrame:
    """Month x combo table of summed trade returns (0 for months with no trades).

    ``by='exit_date'`` is what a trader knows at month end and is used for
    scoring. Open (unclosed) trades are excluded from scoring because their
    result is not yet known. For out-of-sample P&L (``include_open=True``)
    they are kept, marked to the last bar, so a losing open trade still counts.
    """
    t = (trades if include_open else trades[~trades["open"]]).copy()
    t["month"] = pd.to_datetime(t[by]).dt.to_period("M")
    tab = t.pivot_table(index="month", columns="combo", values="ret", aggfunc="sum", fill_value=0.0)
    full = pd.period_range(tab.index.min(), tab.index.max(), freq="M") if len(tab) else tab.index
    return tab.reindex(full, fill_value=0.0)


def weighted_sharpe(window_rets: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Annualised recency-weighted Sharpe for each column of a (window, k) array."""
    mean = (window_rets * weights[:, None]).sum(axis=0)
    std = np.sqrt((((window_rets - mean) ** 2) * weights[:, None]).sum(axis=0))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(std > 0, mean / std * np.sqrt(12), np.nan)


def walk_forward_select(
    trades: pd.DataFrame,
    window: int = 60,
    min_sharpe: float = 1.0,
) -> pd.DataFrame:
    """Return one row per (base combo, trade month) with the chosen parameter
    set and its out-of-sample return in that month.
    """
    score_tab = monthly_returns(trades, by="exit_date")
    oos_tab = monthly_returns(trades, by="entry_date", include_open=True).reindex(score_tab.index, fill_value=0.0)
    oos_tab = oos_tab.reindex(columns=score_tab.columns, fill_value=0.0)
    w = recency_weights(window)
    base = score_tab.columns.str.rsplit("|", n=1).str[0]
    rows = []
    months = score_tab.index
    for b in pd.unique(base):
        cols = score_tab.columns[base == b]
        hist = score_tab[cols].to_numpy()
        oos = oos_tab[cols].to_numpy()
        for i in range(window, len(months)):
            s = weighted_sharpe(hist[i - window:i], w)  # months i-window .. i-1
            if np.all(np.isnan(s)):
                continue
            k = int(np.nanargmax(s))
            if s[k] < min_sharpe:
                continue
            rows.append((b, cols[k], months[i], float(s[k]), float(oos[i, k])))
    return pd.DataFrame(rows, columns=["base_combo", "combo", "month", "score", "oos_ret"])


def portfolio_monthly(selection: pd.DataFrame, all_months: pd.PeriodIndex) -> pd.Series:
    """Equal-weight the selected sleeves each month (cash when none selected)."""
    if selection.empty:
        return pd.Series(0.0, index=all_months)
    port = selection.groupby("month")["oos_ret"].mean()
    return port.reindex(all_months, fill_value=0.0)


def in_sample_best(trades: pd.DataFrame) -> pd.DataFrame:
    """For each base combo, the parameter set with the best *full-period*
    monthly Sharpe. This is the biased number: it is what you get if you
    pick parameters after seeing the whole history."""
    tab = monthly_returns(trades, by="exit_date")
    sr = tab.mean() / tab.std(ddof=0) * np.sqrt(12)
    df = pd.DataFrame({"combo": sr.index, "sharpe": sr.values})
    df["base_combo"] = df["combo"].str.rsplit("|", n=1).str[0]
    best = df.sort_values("sharpe", ascending=False).groupby("base_combo").head(1)
    return best.reset_index(drop=True)
