# Methodology and bias audit

## Problem

A library of simple daily FX rules (mean reversion, breakouts, calendar and bar-shape rules) is searched over parameter grids. The question is whether a walk-forward process that keeps re-picking parameters each month produces returns after costs that survive out of sample. This is different from asking whether the best backtest looks good.

## Data contract

One row per (pair, business day): `date`, `Currency`, `askopen`, `askhigh`, `asklow`, `askclose`, `bidopen`, `bidhigh`, `bidlow`, `bidclose`, `volume`. `validate_prices` rejects any frame that is missing a column or has ask below bid. Several of the original strategies failed because they referenced columns from an equity schema (`Date`, `tickqty`) that this data did not have.

The synthetic generator (`make_synthetic_prices`) is a driftless log random walk with a fixed spread. It has no planted edge.

## Signal timing

Strategies return boolean entry and exit flags computed from data up to and including bar t's close. A test perturbs every bar after t and checks that no flag at or before t changes. Rolling windows that compare the current bar to an extreme use `shift(1)`, so the window holds only previous bars.

## Fills and costs

- Entry fills at bar t+1's open. The original filled at bar t's close, the same price used to compute the signal. For a daily rule that decides at the close, that price can only be traded with a pre-close proxy. The equity version of this research had one; the FX version did not.
- Longs pay the ask in and receive the bid out; shorts do the reverse. On top of that, `slippage_pips` is charged on each leg.
- Exit is at the open after the first exit flag, or after `max_hold` bars.
- One position at a time per (pair, strategy, side, params). The original opened a new trade on every signal, even with one already open. That inflates the trade count and makes the trades correlated with each other.
- Trades still open at the end of the data are kept, marked to the last bar and flagged. The original kept only "exit reached" trades in its P&L files, so a trade that was still open and losing simply vanished.

## Selection

- Monthly returns per parameter set are summed by exit month. That is what is known at month end.
- The score is a recency-weighted Sharpe over the 60 months ending at m-1. The weights are 20% on the last 3 months, 20% on months 4-12, 25% on year 2 and 12% each on years 3-5, normalised. I kept the original's weights.
- The best parameter set per (pair, strategy, side) is traded in month m only if its score is at least 1.0. Month m's out-of-sample return counts only trades **entered** in month m.
- A test changes all returns from month m onward and checks that month m's selection is unchanged.

## Multiple testing

The deflated Sharpe ratio (Bailey and López de Prado, 2014) asks how likely the observed Sharpe is to be above zero, given that it was the best of N trials. The original report computed it with `n_trials = 1` by default, so it reduced to a plain significance test, even though the real search covered thousands of combos per strategy. Here `n_trials` is the number of combos actually run, and the trial Sharpe dispersion is measured from them.

## The pre-broken strategies

During an earlier optimisation pass, I validated every original notebook by running the old and new code side by side. About one in ten notebooks did not work in the original code, and the cause was unrelated to the optimisation:

- Some had the `Exit_Signal` line commented out, so they crashed.
- Some compared an integer entry flag to a string label, or checked the wrong side's label, so no trade ever opened.
- A few compared the close to a rolling max or min that included the current bar, which is impossible to beat.
- Some compared a column to itself.
- Some used columns from a different data schema.
- A couple had an unfinished `ERROR` placeholder.
- One had a syntax error.
- A couple produced zero trades across the whole grid, for a reason I did not pin down.

The lesson is that a grid backtest fails silently. A strategy with no trades does not raise an error; it just never gets selected. `trade_count_report` now lists every (strategy, side) with zero trades, and the main script prints it. A test reproduces the rolling-max bug and checks the fix.

## Checks in CI

- Signals do not change when future bars change, for every strategy.
- Fills happen at the next bar's open, at the ask for longs.
- On flat prices every trade loses money, so the spread is always paid. Trades do not overlap.
- An open trade at the end of the data is kept and flagged.
- The buggy breakout never fires; the fixed one does.
- A strategy with no trades is flagged.
- The walk-forward selection for month m does not depend on month m or later.
- **Noise test**: on synthetic random-walk data, the walk-forward Sharpe stays below 0.5 and the deflated Sharpe probability below 0.9.

## Dropped from the port

- The other rule families. The six I ported cover the main shapes, and the rest reuse the same engine.
- The parallel runners and the memory-budget scheduling for multi-GB intermediate files. They are speed work and don't change any result.
- The ex-ante vol-targeting portfolio, carry/delta/exit leg split, financing costs and the reporting suite. The vol step sized each day using a window that included that day's return. If it is re-added, the window must end at t-1.
- An ML trade filter and holding-period variants that sat on top of the selection. They are out of scope for the engine.

## Known limitations

- Daily bars only. Intrabar order, gaps over weekends and rollover/financing are not modelled.
- Monthly returns are summed on fixed notional per trade. There is no compounding and no position sizing.
- The synthetic data has no regimes, fat tails or autocorrelation. It tests the plumbing and the bias controls, not whether the strategies work.
