# FX Strategy Backtester

[![CI](https://github.com/Avinash186200/fx-strategy-backtester/actions/workflows/ci.yml/badge.svg)](https://github.com/Avinash186200/fx-strategy-backtester/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.11-blue) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A daily-bar backtester for rule-based FX strategies. It runs a grid of parameter sets per strategy and per currency pair, and picks parameters month by month with a walk-forward rule. Then it reports how the picks actually did out of sample, after spread and slippage.

I built the original as a research pipeline: a few hundred strategy notebooks (rule families, each with a Long and a Short copy), plus scripts for the monthly rollup, the walk-forward selection and portfolio construction. This repo is a clean rewrite of the core engine and six representative strategies. The price data was proprietary, so it is not included. Everything runs on **synthetic bid/ask daily bars with the same columns**.

## At a glance

| | |
|---|---|
| **Input** | Daily bid/ask OHLC bars per pair (`date`, `Currency`, `askopen` ... `bidclose`, `volume`) |
| **Method** | Signal functions → trade simulation (next-bar-open fills, bid/ask, slippage, max hold) → monthly rollup → walk-forward recency-weighted Sharpe selection → equal-weight portfolio |
| **Output** | Trade list, monthly selection, out-of-sample portfolio stats, a deflated Sharpe that accounts for the number of combos searched, and a zero-trade check per strategy |
| **Leakage controls** | Next-bar fills, past-only signals (tested by perturbing future bars), selection that never sees the trade month, open trades kept, multiple-testing adjustment |
| **Status** | Engine complete. On synthetic noise it shows no edge, as it should. Real-data results are not published (see below) |

## How it works

```
bars ──► signals ──► simulate ──► monthly rollup ──► walk-forward select ──► portfolio ──► report
(CSV)   strategies.py  engine.py    selection.py       selection.py            selection.py  metrics.py
```

1. **Signals.** Each strategy is a pure function of the bars up to bar t. It returns an entry flag and an exit flag.
2. **Simulate.** An entry on bar t fills at bar t+1's open: longs buy the ask, shorts sell the bid, and slippage is added on top. The trade exits at the open after the first exit flag. If no flag comes within `max_hold` bars, it is closed then. Only one position is open at a time per run.
3. **Roll up.** Each trade's return is summed by exit month into one column per parameter set.
4. **Select.** For each (pair, strategy, side) and each month m, I score every parameter set on a recency-weighted Sharpe over the 60 months ending at m-1. If the best one scores at least 1.0, it is traded in month m. Only trades **entered** in month m count toward month m.
5. **Report.** I equal-weight the selected sleeves each month. Then I compute Sharpe, drawdown and a deflated Sharpe that uses the true number of combos searched.

Strategies ported: N-day extreme reversion, Bollinger band reversion, internal bar strength, short-period RSI, channel breakout and big-move reversal. Each has a Long and a Short side.

## Results on synthetic data

`python scripts/run_backtest.py` (seed 7, 4 pairs, 2,600 business days, 312 parameter combos, 59,694 trades, 0.5 pip slippage plus a 1 pip spread):

| | Value |
|---|---|
| Mean trade return | -5.1 bp |
| Median full-period Sharpe across all 312 combos | -0.22 |
| Mean full-period Sharpe of the **in-sample best** combo per (pair, strategy, side) | +0.04 |
| Walk-forward out-of-sample Sharpe (60 months) | **-0.97** |
| Walk-forward max drawdown (on notional) | -12.9% |
| Deflated Sharpe probability | ~0.00 |
| Strategies with zero trades | none |

The data is a driftless random walk, so the right answer is "no edge, lose the costs", and that is what the pipeline reports. The gap between the in-sample best (+0.04) and the median (-0.22) is pure selection bias: picking the best of 13 parameter sets on noise lifts the number with no real skill behind it. The walk-forward result removes that lift, and the deflated Sharpe confirms there is nothing there. A noise test in CI enforces this.

Two caveats on the deflated Sharpe: the trial dispersion is measured across the full-period Sharpes of individual combos, while the series being tested is the equal-weighted walk-forward portfolio, so it is an approximation; and with 60 out-of-sample months the test has little power to confirm a modest real edge even when one exists.

> **About the real data.** I don't publish real-data figures here. The original selection step searched thousands of combos per strategy. Its report computed the deflated Sharpe with a default of one trial, the vol-targeting step used same-day returns, and trades left open at the end of the data were dropped. Until the corrected engine is re-run on the real data and checked on a final hold-out, any number would be the inflated one.

## Finding: about one in ten of the original strategies were broken before any optimisation

While I was vectorising the original notebooks, I checked each one by running the old and new code side by side. Most matched exactly. **About one in ten did not run correctly in the original code at all**, and this had nothing to do with my changes. They had been part of the strategy universe all along:

| Defect | Effect |
|---|---|
| Exit-signal line commented out | Notebook crashes; the strategy never produced results |
| Integer entry flag compared to the string "Long"/"Short" (or the wrong side's label) | No trade ever opens |
| Rolling max/min includes the current bar, so `close > max` can never be true | No trade ever opens |
| Column compared to itself (`ma1 < ma1`) | No trade ever opens |
| Columns from a different (equity) data schema | Notebook crashes |
| Unfinished `ERROR` placeholder in the entry code | Notebook crashes |
| Unclosed parenthesis | Syntax error |
| Zero trades across the whole grid, cause not pinned down | Needs review |

None of these fail loudly in a grid run. A strategy that never trades just looks like a boring strategy. In the rewrite, `validate_prices` rejects missing columns, `trade_count_report` flags any strategy/side with zero trades, and a test shows that the "rolling max includes today" breakout can never fire while the fixed `shift(1)` version does.

## Leakage and bias audit

The details are in [docs/methodology.md](docs/methodology.md).

| Issue | Effect | Fix |
|---|---|---|
| Entry filled at the **same close** that generated the signal | Same-bar fill; optimistic, and you can't trade it without a pre-close proxy | Fill at the next bar's open |
| Trades with no exit by the end of the data were **dropped** from P&L | Survivorship in the trade list: losers still open vanish | Marked to the last bar and flagged `open`; excluded from scoring only |
| Vol-targeting window included **the same day's** return when sizing that day | Look-ahead in position size | Not ported: the rewrite equal-weights the sleeves. Any vol scaling must use returns up to t-1 |
| Deflated Sharpe computed with `n_trials = 1` by default, after a search over thousands of combos | Significance overstated | `n_trials` = actual number of combos searched |
| Best-of-N parameters per month, with a Sharpe >= 1 filter | Selection bias in in-sample stats | Only walk-forward out-of-sample returns are reported; in-sample best shown next to them for contrast |
| Parameter grids thinned by "keep every other row" twice | Arbitrary 1-in-4 subsample of the grid, which changes the selection universe | Grids are written out explicitly |
| Some exits could trigger on the entry bar itself (`>=` instead of `>`) | Zero-length trades | Exit flags are only checked from the fill bar onward, and exits fill at the next open |
| Trade-level P&L had the spread but no slippage; slippage was added only at the portfolio stage | Parameter selection ran on pre-slippage returns | Slippage is charged per trade, before selection |

The walk-forward step itself was sound: it scored on months up to m-1 and traded in month m. I kept that design. I added a test that perturbs returns from month m onward and checks that the selection for month m does not change.

## Repo layout

```
src/fxbt/   data.py · strategies.py · engine.py · selection.py · metrics.py
scripts/    run_backtest.py
tests/      look-ahead, fills, spread, open trades, broken-breakout, dead-strategy, walk-forward, noise
docs/       methodology.md
```

## Quick start

```bash
pip install -r requirements.txt
python -m pytest -q
python scripts/run_backtest.py                              # synthetic
python scripts/run_backtest.py --prices your_bars.csv --slippage-pips 1.0
```

## Original research code

[`original/`](original/README.md) holds the code as I first wrote it for this work, sanitised and nothing else:
client, company and person names replaced, credentials and local paths removed, data files and notebook outputs
dropped. It is kept so the real work can be read alongside the maintained version. Some of it contains the issues
described above; comparing the two shows each fix.

## License

MIT

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [CHANGELOG](CHANGELOG.md).
