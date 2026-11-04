"""Daily FX strategy backtester with walk-forward parameter selection."""
from .data import make_synthetic_prices, validate_prices
from .engine import run_grid, simulate, trade_count_report
from .strategies import STRATEGIES, StrategySpec

__all__ = ["make_synthetic_prices", "validate_prices", "run_grid", "simulate",
           "trade_count_report", "STRATEGIES", "StrategySpec"]
