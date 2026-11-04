"""Performance metrics, including a multiple-testing adjusted Sharpe."""
from __future__ import annotations

import math

import pandas as pd

_EULER = 0.5772156649


def sharpe(monthly: pd.Series) -> float:
    """Annualised Sharpe of a monthly return series (0 if flat)."""
    sd = monthly.std(ddof=1)
    return float(monthly.mean() / sd * math.sqrt(12)) if sd and sd > 0 else 0.0


def max_drawdown(monthly: pd.Series) -> float:
    """Maximum drawdown of the additive equity curve (returns on fixed notional)."""
    eq = monthly.cumsum()
    return float((eq - eq.cummax()).min()) if len(eq) else 0.0


def _norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _norm_ppf(p: float) -> float:
    # Bisection on the CDF; plenty accurate for this use and needs no scipy.
    lo, hi = -10.0, 10.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def deflated_sharpe(monthly: pd.Series, n_trials: int, trial_sr_std: float) -> float:
    """Probability that the true Sharpe is above zero after picking the best of
    ``n_trials`` (Bailey and Lopez de Prado, 2014). Uses per-period Sharpe.

    ``trial_sr_std`` is the standard deviation of the per-period Sharpe across
    the trials. The original pipeline defaulted ``n_trials`` to 1, which turns
    this into a plain significance test and hides the search.
    """
    r = monthly.dropna()
    n = len(r)
    if n < 3 or r.std(ddof=1) == 0:
        return 0.0
    sr = r.mean() / r.std(ddof=1)
    skew = float(r.skew())
    kurt = float(r.kurt()) + 3.0
    if n_trials > 1:
        sr0 = trial_sr_std * ((1 - _EULER) * _norm_ppf(1 - 1 / n_trials)
                              + _EULER * _norm_ppf(1 - 1 / (n_trials * math.e)))
    else:
        sr0 = 0.0
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    return _norm_cdf((sr - sr0) * math.sqrt(n - 1) / denom)


def summarize(monthly: pd.Series) -> dict[str, float]:
    """Headline statistics for a monthly return series."""
    return {
        "months": int(len(monthly)),
        "total_ret": float(monthly.sum()),
        "sharpe": sharpe(monthly),
        "max_dd": max_drawdown(monthly),
        "pct_pos_months": float((monthly > 0).mean()) if len(monthly) else 0.0,
    }


__all__ = ["sharpe", "max_drawdown", "deflated_sharpe", "summarize"]
