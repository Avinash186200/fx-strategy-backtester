# FX Strategy Backtester

[![CI](https://github.com/Avinash186200/fx-strategy-backtester/actions/workflows/ci.yml/badge.svg)](https://github.com/Avinash186200/fx-strategy-backtester/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.11-blue) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

## Watch

- Video walkthrough: [Data Leakage, Walk-Forward Validation, Purging and Embargo](https://youtu.be/QTZUTdkPCxQ)
- Video walkthrough: [Combinatorial Purged CV, Deflated Sharpe and PBO Explained](https://youtu.be/6KIUmIWWHMQ)

## What problem this solves

If you test enough trading rules and parameter settings on past prices, one of them will look good by luck. This repo shows how to test a family of FX rules honestly: pick parameters using only the past, trade them in the next month, pay the spread, and count every trade. On pure noise it reports no edge, which is how you know the test itself is not fooling you.

## Overview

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

## What you will learn

- How to turn a trading rule into a pure signal function that only looks at past bars, and how to test that it does.
- Why a signal computed on today's close has to be filled at tomorrow's open, and what bid/ask and slippage do to small edges.
- How walk-forward selection works, and why the in-sample best parameter set is a biased number.
- How to correct a Sharpe ratio for the number of things you tried (the deflated Sharpe).
- How a grid backtest fails silently, and the cheap checks that catch it.

## Key concepts

- **Bid/ask bars.** Each day has an ask price (what you pay to buy) and a bid price (what you get when you sell). The gap is the spread.
- **Pip.** The usual price step for a currency pair: 0.0001, or 0.01 for yen pairs. Slippage here is set in pips.
- **Look-ahead bias.** Using information in a decision that you would not have had at that moment.
- **Next-bar fill.** A signal decided at bar t's close is traded at bar t+1's open, so the trade never uses the price that created it.
- **Parameter grid.** Every combination of a rule's settings (for example lookback 3, 5, 7, 10 times weekday cut-off 2, 4). Each combination is one "combo".
- **Selection bias.** If you pick the best of many combos after seeing the results, its backtest is better than its true skill.
- **Walk-forward selection.** Each month, pick the combo using only earlier months, then trade it in the coming month. Only those next-month returns are reported.
- **Recency-weighted Sharpe.** A Sharpe ratio over the last 60 months where recent months count for more. It is the score used to pick a combo.
- **Deflated Sharpe.** The probability that a Sharpe ratio is above zero after allowing for how many combos were tried (Bailey and López de Prado, 2014).
- **Open trade at the end of the data.** A trade with no exit yet. Dropping it hides losers, so it is kept and marked to the last price.

## How it works

```
bars ──► signals ──► simulate ──► monthly rollup ──► walk-forward select ──► portfolio ──► report
(CSV)   strategies.py  engine.py    selection.py       selection.py            selection.py  metrics.py
```

```mermaid
flowchart LR
    A[Daily bid/ask bars] --> B[Signal functions<br/>strategies.py]
    B --> C[Simulate trades<br/>engine.py]
    C --> D[Monthly returns per combo<br/>selection.py]
    D --> E[Walk-forward pick<br/>months up to m-1]
    E --> F[Trade month m<br/>equal-weight portfolio]
    F --> G[Sharpe, drawdown,<br/>deflated Sharpe<br/>metrics.py]
    C --> H[Zero-trade check<br/>engine.py]
```

1. **Signals.** Each strategy is a pure function of the bars up to bar t. It returns an entry flag and an exit flag.
2. **Simulate.** An entry on bar t fills at bar t+1's open: longs buy the ask, shorts sell the bid, and slippage is added on top. The trade exits at the open after the first exit flag. If no flag comes within `max_hold` bars, it is closed then. Only one position is open at a time per run.
3. **Roll up.** Each trade's return is summed by exit month into one column per parameter set.
4. **Select.** For each (pair, strategy, side) and each month m, I score every parameter set on a recency-weighted Sharpe over the 60 months ending at m-1. If the best one scores at least 1.0, it is traded in month m. Only trades **entered** in month m count toward month m.
5. **Report.** I equal-weight the selected sleeves each month. Then I compute Sharpe, drawdown and a deflated Sharpe that uses the true number of combos searched.

Strategies ported: N-day extreme reversion, Bollinger band reversion, internal bar strength, short-period RSI, channel breakout and big-move reversal. Each has a Long and a Short side.

## Results on synthetic data

These numbers come from synthetic random-walk prices, not real markets. They show that the pipeline reports no edge when there is none.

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

The data is a driftless random walk, so the right answer is "no edge, lose the costs", and that is what the pipeline reports. The gap between the in-sample best (+0.04) and the median (-0.22) is pure selection bias: picking the best of 4 to 9 parameter sets on noise lifts the number with no real skill behind it. The walk-forward result removes that lift, and the deflated Sharpe confirms there is nothing there. A noise test in CI enforces this.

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
src/fxbt/
  data.py          synthetic bid/ask bars, schema check, pip size
  strategies.py    six signal functions and their parameter grids
  engine.py        trade simulation, grid runner, zero-trade report
  selection.py     monthly rollup, recency weights, walk-forward selection, portfolio
  metrics.py       Sharpe, drawdown, deflated Sharpe
scripts/
  run_backtest.py  end-to-end run; writes results/
tests/
  test_backtester.py  look-ahead, fills, spread, open trades, broken breakout,
                      dead strategy, walk-forward, noise
docs/
  README.md        index
  methodology.md   method notes and the bias audit in full
  walkthrough.md   a guided first run, and how to read each output
original/          the original research code (read-only)
results/           created by the script (git-ignored): trades.csv, selection.csv, report.json
```

## Quick start

```bash
pip install -r requirements.txt
python -m pytest -q
python scripts/run_backtest.py                              # synthetic
```

To run on your own data, save daily bid/ask bars as a CSV with the columns listed under "At a glance". To try the CSV path first, write the synthetic bars to a file and run on that:

```bash
python -c "import sys; sys.path.insert(0, 'src'); from fxbt.data import make_synthetic_prices; make_synthetic_prices().to_csv('your_bars.csv', index=False)"
python scripts/run_backtest.py --prices your_bars.csv --slippage-pips 1.0
```

With 1 pip of slippage instead of 0.5, the same bars give a walk-forward Sharpe of -0.71 and a mean trade return of -6.0 bp. The mean trade gets worse, as it should. The walk-forward Sharpe is less negative than at 0.5 pip, which looks odd. It is not a benefit of paying more: the extra cost changes which combos clear the 1.0 score filter in each month, and on noise that reshuffle moves the result around. It is a good reminder that one run on one data set is a sample, not a measurement.

[docs/walkthrough.md](docs/walkthrough.md) goes through a first run step by step.

## Original research code

[`original/`](original/README.md) holds the code as I first wrote it for this project. It is kept so you can
read the first version alongside the maintained one; some of it contains the issues in the audit table above,
and comparing the two shows each fix.

## License

MIT

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [CHANGELOG](CHANGELOG.md).
