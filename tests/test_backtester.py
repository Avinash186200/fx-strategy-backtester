import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from fxbt.data import make_synthetic_prices, validate_prices  # noqa: E402
from fxbt.engine import run_grid, simulate, trade_count_report  # noqa: E402
from fxbt.metrics import deflated_sharpe  # noqa: E402
from fxbt.selection import monthly_returns, recency_weights, walk_forward_select  # noqa: E402
from fxbt.strategies import STRATEGIES, StrategySpec, channel_breakout  # noqa: E402


@pytest.fixture(scope="module")
def prices():
    return validate_prices(make_synthetic_prices(pairs=("EUR/USD", "USD/JPY"), n_days=1200, seed=3))


def one(prices, pair="EUR/USD"):
    return prices[prices["Currency"] == pair].reset_index(drop=True)


def test_schema_check_fails_loudly(prices):
    with pytest.raises(ValueError, match="missing columns"):
        validate_prices(prices.drop(columns=["volume"]))


@pytest.mark.parametrize("name", list(STRATEGIES))
def test_signals_use_only_past_data(prices, name):
    """Changing future bars must not change any signal at or before bar t."""
    bars = one(prices)
    spec = STRATEGIES[name]
    a, b = spec.grid()[0]
    t = 800
    e1, x1 = spec.fn(bars, "Long", a, b)
    future = bars.copy()
    for c in ["askopen", "askhigh", "asklow", "askclose", "bidopen", "bidhigh", "bidlow", "bidclose"]:
        future.loc[t + 1:, c] = future.loc[t + 1:, c] * 1.5
    e2, x2 = spec.fn(future, "Long", a, b)
    assert (e1[: t + 1] == e2[: t + 1]).all()
    assert (x1[: t + 1] == x2[: t + 1]).all()


def test_fill_is_next_bar_open(prices):
    bars = one(prices)
    trades = simulate(bars, STRATEGIES["rsi_reversion"], "Long", 2, 10, slippage_pips=0)
    assert len(trades) > 0
    by_date = bars.set_index("date")
    for _, tr in trades.head(20).iterrows():
        assert tr["entry_date"] > tr["signal_date"]
        assert tr["entry_price"] == pytest.approx(by_date.loc[tr["entry_date"], "askopen"])


def test_spread_is_paid_and_trades_do_not_overlap(prices):
    trades = simulate(one(prices), STRATEGIES["n_day_extreme"], "Long", 3, 4)
    assert (trades["entry_date"].iloc[1:].to_numpy() >= trades["exit_date"].iloc[:-1].to_numpy()).all()
    flat = make_synthetic_prices(pairs=("EUR/USD",), n_days=300, daily_vol=1e-9, seed=1)
    t2 = simulate(validate_prices(flat), STRATEGIES["ibs"], "Long", 30, 70)
    assert len(t2) > 0 and (t2["ret"] < 0).all()


def test_open_trades_are_flagged_not_dropped(prices):
    bars = one(prices)
    spec = StrategySpec("always", lambda df, s, a, b: (pd.Series(True, index=df.index),
                                                      pd.Series(False, index=df.index)),
                        (1,), (1,), max_hold=10_000)
    trades = simulate(bars, spec, "Long", 1, 1)
    assert len(trades) == 1 and bool(trades["open"].iloc[0])


def test_original_breakout_bug_never_trades(prices):
    """The pre-broken version (rolling max includes today) can never fire;
    the fixed version (previous bars only) does."""
    bars = one(prices)
    c = (bars["askclose"] + bars["bidclose"]) / 2
    buggy = c > c.rolling(20).max()
    assert not buggy.any()
    entry, _ = channel_breakout(bars, "Long", 20, 10)
    assert entry.sum() > 0


def test_trade_count_report_flags_dead_strategy(prices):
    dead = StrategySpec("dead", lambda df, s, a, b: (pd.Series(False, index=df.index),
                                                    pd.Series(False, index=df.index)), (1,), (1,))
    trades = run_grid(one(prices), [dead, STRATEGIES["ibs"]], sides=("Long",))
    rep = trade_count_report(trades, [dead, STRATEGIES["ibs"]], sides=("Long",))
    assert rep.set_index("strategy").loc["dead", "trades"] == 0
    assert rep.set_index("strategy").loc["ibs", "trades"] > 0


def test_recency_weights():
    w = recency_weights(60)
    assert w.sum() == pytest.approx(1.0)
    assert w[-1] > w[0]  # newest month weighted more than oldest


def test_walk_forward_never_sees_trade_month(prices):
    trades = run_grid(prices, [STRATEGIES["rsi_reversion"]], sides=("Long",))
    sel = walk_forward_select(trades, window=24, min_sharpe=-99)
    assert len(sel) > 0
    tab = monthly_returns(trades)
    # Corrupt the trade-month returns: selection for that month must not change.
    m = sel["month"].iloc[len(sel) // 2]
    bumped = trades.copy()
    mask = pd.to_datetime(bumped["exit_date"]).dt.to_period("M") >= m
    bumped.loc[mask, "ret"] = bumped.loc[mask, "ret"] + np.random.default_rng(0).normal(0, 1, mask.sum())
    sel2 = walk_forward_select(bumped, window=24, min_sharpe=-99)
    a = sel[sel["month"] == m].set_index("base_combo")["combo"]
    b = sel2[sel2["month"] == m].set_index("base_combo")["combo"]
    assert a.equals(b)
    assert len(tab) > 24


def test_noise_shows_no_edge_after_selection():
    import run_backtest
    rep = run_backtest.main(["--days", "1800", "--window", "36", "--seed", "11",
                             "--out", str(ROOT / ".pytest_cache" / "run")])
    assert rep["walk_forward_oos"]["sharpe"] < 0.5
    assert rep["deflated_sharpe_prob"] < 0.9
    assert rep["strategies_with_zero_trades"] == []


def test_deflated_sharpe_penalises_more_trials():
    r = pd.Series(np.random.default_rng(1).normal(0.01, 0.03, 120))
    assert deflated_sharpe(r, 1000, 0.1) < deflated_sharpe(r, 1, 0.1)


def test_open_trades_count_out_of_sample_but_not_in_scoring(prices):
    bars = one(prices)
    spec = StrategySpec("always", lambda df, s, a, b: (pd.Series(True, index=df.index),
                                                      pd.Series(False, index=df.index)),
                        (1,), (1,), max_hold=10_000)
    trades = simulate(bars, spec, "Long", 1, 1)
    trades["combo"] = "x|always|Long|1_1"
    assert monthly_returns(trades).empty
    assert monthly_returns(trades, by="entry_date", include_open=True).to_numpy().sum() != 0
