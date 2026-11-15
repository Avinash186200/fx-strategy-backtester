"""A representative set of daily FX rules, rewritten as pure signal functions.

Each strategy takes one instrument's bars (sorted by date) plus integer
parameters and returns two boolean Series aligned to the bars:

- ``entry``: True on bar t if the rule fires using data up to and including
  bar t's close. The engine fills at bar t+1's open, never at bar t's close.
- ``exit``: True on bar t if an open position should be closed at bar t+1's open.

The original notebooks covered many more rule families, each in a Long and a
Short copy. I ported six that cover the main shapes: N-day extreme reversion,
band reversion, internal bar strength, short-period RSI, channel breakout and
a large-move reversal.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

Signals = tuple[pd.Series, pd.Series]
SignalFn = Callable[[pd.DataFrame, str, int, int], Signals]


def _mid(df: pd.DataFrame, field: str) -> pd.Series:
    return (df[f"ask{field}"] + df[f"bid{field}"]) / 2.0


def n_day_extreme(df: pd.DataFrame, side: str, lookback: int, max_weekday: int) -> Signals:
    """Long when the close is the lowest close of the last ``lookback`` bars and
    the weekday is <= ``max_weekday``; exit on the next bar (overnight hold)."""
    c = _mid(df, "close")
    wd = df["date"].dt.day_of_week
    ext = c.rolling(lookback).min() if side == "Long" else c.rolling(lookback).max()
    entry = (c == ext) & (wd <= max_weekday)
    exit_ = pd.Series(True, index=df.index)
    return entry.fillna(False), exit_


def bollinger_reversion(df: pd.DataFrame, side: str, window: int, num_std: int) -> Signals:
    """Long below the lower band, exit when the close crosses back above the mean."""
    c = _mid(df, "close")
    ma = c.rolling(window).mean()
    sd = c.rolling(window).std()
    if side == "Long":
        entry, exit_ = c < ma - num_std * sd, c > ma
    else:
        entry, exit_ = c > ma + num_std * sd, c < ma
    return entry.fillna(False), exit_.fillna(False)


def ibs(df: pd.DataFrame, side: str, low_pct: int, high_pct: int) -> Signals:
    """Internal bar strength (close - low) / (high - low), in percent."""
    h, l, c = _mid(df, "high"), _mid(df, "low"), _mid(df, "close")
    val = 100 * (c - l) / (h - l).replace(0, np.nan)
    if side == "Long":
        entry, exit_ = val < low_pct, val > high_pct
    else:
        entry, exit_ = val > high_pct, val < low_pct
    return entry.fillna(False), exit_.fillna(False)


def rsi(close: pd.Series, period: int) -> pd.Series:
    """Wilder RSI using only data up to each bar."""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def rsi_reversion(df: pd.DataFrame, side: str, period: int, threshold: int) -> Signals:
    """Long when RSI < threshold, exit when RSI > 50 (mirrored for short)."""
    r = rsi(_mid(df, "close"), period)
    if side == "Long":
        entry, exit_ = r < threshold, r > 50
    else:
        entry, exit_ = r > 100 - threshold, r < 50
    return entry.fillna(False), exit_.fillna(False)


def channel_breakout(df: pd.DataFrame, side: str, lookback: int, exit_lookback: int) -> Signals:
    """Long when the close breaks above the highest close of the *previous*
    ``lookback`` bars.

    The original version compared the close to a rolling max that included the
    current bar, so ``close > max`` could never be true and the rule never
    traded. The ``shift(1)`` below is the fix.
    """
    c = _mid(df, "close")
    hi = c.rolling(lookback).max().shift(1)
    lo = c.rolling(lookback).min().shift(1)
    ex_hi = c.rolling(exit_lookback).max().shift(1)
    ex_lo = c.rolling(exit_lookback).min().shift(1)
    if side == "Long":
        entry, exit_ = c > hi, c < ex_lo
    else:
        entry, exit_ = c < lo, c > ex_hi
    return entry.fillna(False), exit_.fillna(False)


def big_move_reversal(df: pd.DataFrame, side: str, vol_window: int, z_tenths: int) -> Signals:
    """Long after a down day larger than ``z_tenths/10`` trailing standard
    deviations (volatility measured on the previous ``vol_window`` bars)."""
    c = _mid(df, "close")
    ret = c.pct_change()
    sd = ret.rolling(vol_window).std().shift(1)
    z = ret / sd
    thr = z_tenths / 10.0
    entry = z < -thr if side == "Long" else z > thr
    exit_ = ret > 0 if side == "Long" else ret < 0
    return entry.fillna(False), exit_.fillna(False)


@dataclass(frozen=True)
class StrategySpec:
    """A strategy and the parameter grid it is searched over."""

    name: str
    fn: SignalFn
    grid_a: tuple[int, ...]
    grid_b: tuple[int, ...]
    max_hold: int = 10

    def grid(self) -> list[tuple[int, int]]:
        return [(a, b) for a in self.grid_a for b in self.grid_b]


STRATEGIES: dict[str, StrategySpec] = {
    s.name: s for s in [
        StrategySpec("n_day_extreme", n_day_extreme, (3, 5, 7, 10), (2, 4), max_hold=3),
        StrategySpec("bollinger_reversion", bollinger_reversion, (10, 20, 30), (1, 2)),
        StrategySpec("ibs", ibs, (10, 20, 30), (70, 80)),
        StrategySpec("rsi_reversion", rsi_reversion, (2, 3, 5), (10, 20, 30)),
        StrategySpec("channel_breakout", channel_breakout, (20, 55), (10, 20), max_hold=20),
        StrategySpec("big_move_reversal", big_move_reversal, (20, 60), (15, 20, 25), max_hold=5),
    ]
}
