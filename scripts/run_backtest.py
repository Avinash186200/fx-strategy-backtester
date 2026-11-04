"""End-to-end run: prices -> strategy grid -> walk-forward selection -> report.

    python scripts/run_backtest.py                       # synthetic data
    python scripts/run_backtest.py --prices bars.csv     # your own bid/ask daily bars
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fxbt.data import make_synthetic_prices, validate_prices  # noqa: E402
from fxbt.engine import run_grid, trade_count_report  # noqa: E402
from fxbt.metrics import deflated_sharpe, summarize  # noqa: E402
from fxbt.selection import (in_sample_best, monthly_returns, portfolio_monthly,  # noqa: E402
                            walk_forward_select)
from fxbt.strategies import STRATEGIES  # noqa: E402


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prices", help="CSV with the bid/ask daily bar columns (default: synthetic)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--days", type=int, default=2600)
    ap.add_argument("--slippage-pips", type=float, default=0.5)
    ap.add_argument("--window", type=int, default=60, help="walk-forward window in months")
    ap.add_argument("--min-sharpe", type=float, default=1.0)
    ap.add_argument("--out", default="results")
    args = ap.parse_args(argv)

    prices = (pd.read_csv(args.prices) if args.prices
              else make_synthetic_prices(n_days=args.days, seed=args.seed))
    prices = validate_prices(prices)
    specs = list(STRATEGIES.values())
    trades = run_grid(prices, specs, slippage_pips=args.slippage_pips)

    counts = trade_count_report(trades, specs)
    dead = counts[counts["trades"] == 0]

    months = monthly_returns(trades, by="exit_date").index
    sel = walk_forward_select(trades, window=args.window, min_sharpe=args.min_sharpe)
    oos_months = months[args.window:]
    port = portfolio_monthly(sel, oos_months)

    ins = in_sample_best(trades)
    tab = monthly_returns(trades, by="exit_date")
    per_period_sr = (tab.mean() / tab.std(ddof=0)).replace([np.inf, -np.inf], np.nan).dropna()
    n_trials = int(tab.shape[1])

    report = {
        "n_pairs": int(prices["Currency"].nunique()),
        "n_param_combos": n_trials,
        "n_trades": int(len(trades)),
        "open_trades_flagged": int(trades["open"].sum()),
        "mean_trade_ret_bps": float(trades["ret"].mean() * 1e4),
        "all_combos_median_sharpe": float((per_period_sr * np.sqrt(12)).median()),
        "in_sample_best_mean_sharpe": float(ins["sharpe"].mean()),
        "walk_forward_oos": summarize(port),
        "months_with_a_selection": int(sel["month"].nunique()) if len(sel) else 0,
        "deflated_sharpe_prob": deflated_sharpe(port, n_trials, float(per_period_sr.std())),
        "strategies_with_zero_trades": dead.to_dict("records"),
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    trades.to_csv(out / "trades.csv", index=False)
    sel.to_csv(out / "selection.csv", index=False)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str))

    print(counts.pivot(index="strategy", columns="side", values="trades").to_string())
    print(json.dumps(report, indent=2, default=str))
    return report


if __name__ == "__main__":
    main()
