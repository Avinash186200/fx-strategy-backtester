"""Trade simulation for one (instrument, strategy, side, parameters) run.

Timing rules (the main fixes over the original notebooks):

- A signal computed on bar t's close is filled at bar t+1's open. The original
  filled at bar t's close, the same price the signal was computed from.
- Longs buy the ask and sell the bid; shorts sell the bid and buy the ask, so
  the spread is always paid. Extra slippage in pips is charged on both legs.
- If no exit signal arrives, the trade is closed after ``max_hold`` bars.
- Trades still open at the end of the data are marked to the last bar and
  flagged ``open=True``. The original silently dropped them from P&L.
- One position at a time per run: a new entry is ignored while a trade is open.
"""
from __future__ import annotations

import pandas as pd

from .data import pip_size
from .strategies import StrategySpec

TRADE_COLUMNS = [
    "Currency", "strategy", "side", "param_a", "param_b",
    "signal_date", "entry_date", "exit_date", "entry_price", "exit_price",
    "bars_held", "ret", "open",
]


def simulate(
    bars: pd.DataFrame,
    spec: StrategySpec,
    side: str,
    param_a: int,
    param_b: int,
    slippage_pips: float = 0.5,
) -> pd.DataFrame:
    """Simulate one parameter set on one instrument and return a trade list.

    ``ret`` is the net return on notional after spread and slippage.
    """
    if side not in ("Long", "Short"):
        raise ValueError("side must be 'Long' or 'Short'")
    bars = bars.sort_values("date").reset_index(drop=True)
    pair = str(bars["Currency"].iloc[0])
    entry_sig, exit_sig = spec.fn(bars, side, param_a, param_b)
    entry_sig = entry_sig.to_numpy(dtype=bool)
    exit_sig = exit_sig.to_numpy(dtype=bool)
    slip = slippage_pips * pip_size(pair)
    ask_o, bid_o = bars["askopen"].to_numpy(), bars["bidopen"].to_numpy()
    bid_c, ask_c = bars["bidclose"].to_numpy(), bars["askclose"].to_numpy()
    dates = bars["date"].to_numpy()
    n = len(bars)
    rows = []
    t = 0
    while t < n - 1:
        if not entry_sig[t]:
            t += 1
            continue
        e = t + 1  # fill bar
        long = side == "Long"
        px_in = ask_o[e] + slip if long else bid_o[e] - slip
        x = None  # exit fill bar
        for j in range(e, min(e + spec.max_hold, n - 1)):
            if exit_sig[j]:
                x = j + 1
                break
        if x is None and e + spec.max_hold <= n - 1:
            x = e + spec.max_hold
        is_open = x is None
        if is_open:
            x = n - 1
            px_out = bid_c[x] if long else ask_c[x]
        else:
            px_out = bid_o[x] - slip if long else ask_o[x] + slip
        ret = (px_out - px_in) / px_in if long else (px_in - px_out) / px_in
        rows.append((pair, spec.name, side, param_a, param_b, dates[t], dates[e], dates[x],
                     px_in, px_out, x - e, ret, is_open))
        t = x  # next signal may be read on the exit bar itself
    return pd.DataFrame(rows, columns=TRADE_COLUMNS)


def run_grid(
    prices: pd.DataFrame,
    specs: list[StrategySpec],
    sides: tuple[str, ...] = ("Long", "Short"),
    slippage_pips: float = 0.5,
) -> pd.DataFrame:
    """Run every (pair, strategy, side, parameter set) and stack the trades."""
    out = []
    for pair, bars in prices.groupby("Currency"):
        for spec in specs:
            for side in sides:
                for a, b in spec.grid():
                    out.append(simulate(bars, spec, side, a, b, slippage_pips))
    trades = pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=TRADE_COLUMNS)
    trades["combo"] = (trades["Currency"] + "|" + trades["strategy"] + "|" + trades["side"]
                       + "|" + trades["param_a"].astype(str) + "_" + trades["param_b"].astype(str))
    return trades


def trade_count_report(trades: pd.DataFrame, specs: list[StrategySpec],
                       sides: tuple[str, ...] = ("Long", "Short")) -> pd.DataFrame:
    """Count trades per (strategy, side). A zero is a red flag, not a result.

    About one in ten of the original notebooks either could not run or never opened a trade;
    this check would have caught every one of them.
    """
    idx = pd.MultiIndex.from_product([[s.name for s in specs], list(sides)], names=["strategy", "side"])
    counts = trades.groupby(["strategy", "side"]).size().reindex(idx, fill_value=0)
    return counts.rename("trades").reset_index()

