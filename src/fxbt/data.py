"""Price data contract and a synthetic bid/ask daily-bar generator.

The original research used a proprietary daily file with one row per
(instrument, date) and separate bid and ask OHLC columns. This module
produces a file with the same columns so every script runs from a clone.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

PRICE_COLUMNS = [
    "date", "Currency",
    "askopen", "askhigh", "asklow", "askclose",
    "bidopen", "bidhigh", "bidlow", "bidclose",
    "volume",
]

DEFAULT_PAIRS = ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD")


def pip_size(pair: str) -> float:
    """Return the pip size for an FX pair (0.01 for JPY quotes, else 0.0001)."""
    return 0.01 if "JPY" in pair else 0.0001


def make_synthetic_prices(
    pairs: tuple[str, ...] = DEFAULT_PAIRS,
    n_days: int = 2600,
    start: str = "2014-01-01",
    daily_vol: float = 0.006,
    spread_pips: float = 1.0,
    seed: int = 7,
) -> pd.DataFrame:
    """Generate daily bid/ask OHLC bars as a driftless geometric random walk.

    There is no planted edge: any strategy should earn roughly minus its
    trading costs on this data. That is what the noise tests rely on.
    """
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n_days)
    frames = []
    start_px = {"USD/JPY": 110.0}
    for pair in pairs:
        p0 = start_px.get(pair, 1.2)
        rets = rng.normal(0.0, daily_vol, n_days)
        close = p0 * np.exp(np.cumsum(rets))
        prev = np.concatenate([[p0], close[:-1]])
        opn = prev * np.exp(rng.normal(0.0, daily_vol * 0.15, n_days))
        hi = np.maximum(opn, close) * np.exp(np.abs(rng.normal(0, daily_vol * 0.5, n_days)))
        lo = np.minimum(opn, close) * np.exp(-np.abs(rng.normal(0, daily_vol * 0.5, n_days)))
        half = spread_pips * pip_size(pair) / 2.0
        frames.append(pd.DataFrame({
            "date": dates, "Currency": pair,
            "askopen": opn + half, "askhigh": hi + half, "asklow": lo + half, "askclose": close + half,
            "bidopen": opn - half, "bidhigh": hi - half, "bidlow": lo - half, "bidclose": close - half,
            "volume": rng.integers(1_000, 10_000, n_days),
        }))
    return pd.concat(frames, ignore_index=True)[PRICE_COLUMNS]


def validate_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Check the price contract and return the frame sorted by pair and date.

    Several of the original strategies failed because they referenced
    columns that did not exist in this schema; failing loudly here is the fix.
    """
    missing = [c for c in PRICE_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"price data is missing columns: {missing}")
    out = df.copy()
    out["date"] = pd.to_datetime(out["date"])
    if (out["askclose"] < out["bidclose"]).any():
        raise ValueError("ask below bid in some rows")
    return out.sort_values(["Currency", "date"]).reset_index(drop=True)
