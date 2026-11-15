# Walkthrough: a first run

This is a guided first run. It assumes you know Python but not trading. Read the "Key concepts" list in the
[README](../README.md#key-concepts) first if a term is new. All numbers below come from running the code on
synthetic data with the default settings.

## 1. Set up and run the tests

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
```

You should see `17 passed`. The tests are the best short description of what the engine promises. Read
`tests/test_backtester.py` from the top. Each test checks one rule:

- `test_signals_use_only_past_data` changes every bar after t and checks that no signal at or before t moves.
  This is how you test for look-ahead without reading the code line by line.
- `test_fill_is_next_bar_open` checks that an entry signal on bar t buys at bar t+1's ask open.
- `test_open_trades_are_flagged_not_dropped` checks that a trade still open at the end is kept.
- `test_walk_forward_never_sees_trade_month` changes every return from month m onward and checks that the pick
  for month m does not change.
- `test_noise_shows_no_edge_after_selection` runs the whole pipeline on noise and fails if it finds an edge.

## 2. Run the backtest

```bash
python scripts/run_backtest.py
```

It takes a few seconds. First it prints the number of trades per strategy and side:

```
side                  Long  Short
strategy
big_move_reversal     2046   1975
bollinger_reversion   2197   2193
channel_breakout       827    819
ibs                   7231   7668
n_day_extreme        12653  11990
rsi_reversion         5139   4956
```

This table is the zero-trade check. If a row showed 0, the strategy would be broken, not just unprofitable.
About one in ten of the original strategies would have shown a 0 here (see the README finding).

Then it prints the report, also saved to `results/report.json`.

## 3. Read the report

| Field | Value | What it means |
|---|---|---|
| `n_pairs` | 4 | Currency pairs in the data |
| `n_param_combos` | 312 | Every (pair, strategy, side, parameter set) that was run: 4 pairs x 2 sides x 39 parameter sets |
| `n_trades` | 59,694 | All simulated trades across all combos |
| `open_trades_flagged` | 77 | Trades with no exit by the last bar. Kept and marked to the last price |
| `mean_trade_ret_bps` | -5.1 | Average trade return in basis points (1 bp = 0.01%). Negative: the spread and slippage |
| `all_combos_median_sharpe` | -0.22 | The typical combo over the whole period |
| `in_sample_best_mean_sharpe` | +0.04 | The best combo per (pair, strategy, side), chosen after seeing all the data. This is the biased number |
| `walk_forward_oos.sharpe` | -0.97 | The honest number: picks made with past data only, traded in the next month |
| `walk_forward_oos.max_dd` | -12.9% | Worst peak-to-trough fall of the walk-forward equity curve, on fixed notional |
| `months_with_a_selection` | 51 of 60 | Months where at least one combo cleared the score filter of 1.0 |
| `deflated_sharpe_prob` | ~0.00 | Probability the walk-forward Sharpe is above zero, after allowing for 312 tries |
| `strategies_with_zero_trades` | `[]` | Nothing is dead |

The lesson is in the gap between the in-sample best (+0.04) and the median (-0.22). Nothing about the data
changed. The only difference is that one number was picked after looking. The walk-forward number does not get
that lift.

## 4. Look at the files

`results/trades.csv` has one row per trade. The columns to look at first:

- `signal_date`, `entry_date`: the entry is always the next bar after the signal.
- `entry_price`, `exit_price`: ask or bid, plus slippage, depending on the side.
- `bars_held`, `ret`: holding time in bars and net return on notional.
- `open`: True for the 77 trades still open at the end.
- `combo`: `pair|strategy|side|paramA_paramB`, the key used by the selection step.

`results/selection.csv` has one row per (pair, strategy, side) and month where a combo was picked. `score` is the
recency-weighted Sharpe from the months before, and `oos_ret` is what that combo then made in the month itself.
For example, the first row picks `AUD/USD|channel_breakout|Short|20_10` for 2019-09 with a score of 1.07; it made
about +0.2% that month.

## 5. Try changing one thing

Each of these is one command. I ran them while writing this page.

| Command | Walk-forward Sharpe | Deflated Sharpe prob | Note |
|---|---|---|---|
| `python scripts/run_backtest.py` | -0.97 | ~0.00 | Default |
| `python scripts/run_backtest.py --min-sharpe 0` | -1.00 | ~0.00 | No score filter: a combo is traded in all 60 months |
| `python scripts/run_backtest.py --window 36` | -1.23 | ~0.00 | Shorter history per pick, 84 out-of-sample months |
| `python scripts/run_backtest.py --seed 11` | +0.27 | 0.07 | Same noise generator, different random draw |

The last row is the useful one. A different random draw of the same driftless noise gives a positive
walk-forward Sharpe. On its own that might look like a small edge. The deflated Sharpe probability of 0.07 says
it is well within what luck produces after 312 tries. This is why one backtest is never enough, and why the
multiple-testing adjustment matters.

Add `--out somewhere_else` to any of these if you want to keep the default `results/` folder as it is.

## 6. Where to go next

- [methodology.md](methodology.md) has the full method and the bias audit.
- `src/fxbt/engine.py` is about 100 lines and holds all the fill rules. It is worth reading in full.
- Compare `channel_breakout` in `src/fxbt/strategies.py` with `test_original_breakout_bug_never_trades` to see a
  bug that made a strategy silently never trade.
