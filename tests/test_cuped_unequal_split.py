"""CUPED with an unequal split and a slope that differs by arm (issue #169).

The unweighted within-arm slope is fitted almost entirely on the larger arm. When the smaller
arm's slope differs, subtracting it there adds variance, and the smaller arm carries most of the
variance of the difference, so the interval came out wider than without the covariate.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
import statsmodels.api as sm
from scipy import stats as scipy_stats

from ablift.engine import analyze, parse_payload


def _issue_arms(seed: int = 7) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """The issue's 90/10 split: slope 1.0 in control, 0.3 in treatment, true effect 3.0."""
    rng = np.random.default_rng(seed)
    xc, xt = rng.normal(10, 3, 45000), rng.normal(10, 3, 5000)
    yc = 1.0 * xc + rng.normal(0, 2, xc.size)
    yt = 3.0 + 0.3 * xt + 7.0 + rng.normal(0, 2, xt.size)
    return [("control", yc, xc), ("treatment", yt, xt)]


def _three_arms(seed: int = 11) -> list[tuple[str, np.ndarray, np.ndarray]]:
    rng = np.random.default_rng(seed)
    out = []
    for name, size, slope in (("control", 20000, 1.2), ("b", 3000, 0.2), ("c", 8000, -0.4)):
        x = rng.normal(5, 2, size)
        out.append((name, 4.0 + slope * x + rng.normal(0, 1.5, size), x))
    return out


def _payload(
    arms: list[tuple[str, np.ndarray, np.ndarray]], *, cuped: bool = True
) -> dict[str, Any]:
    variants = []
    for i, (name, y, x) in enumerate(arms):
        variant: dict[str, Any] = {
            "name": name,
            "is_control": i == 0,
            "visitors": int(y.size),
            "revenue_sum": float(y.sum()),
            "revenue_sum_squares": float((y * y).sum()),
        }
        if cuped:
            variant["covariate_sum"] = float(x.sum())
            variant["covariate_sum_squares"] = float((x * x).sum())
            variant["outcome_covariate_sum"] = float((y * x).sum())
        variants.append(variant)
    return {
        "method": "fixed",
        "primary_metric": "arpu",
        "correction": "none",
        "variants": variants,
    }


def _run(arms: list[tuple[str, np.ndarray, np.ndarray]], *, cuped: bool = True) -> dict[str, Any]:
    return analyze(parse_payload(_payload(arms, cuped=cuped))).to_dict()


def _se(comparison: dict[str, Any]) -> float:
    """Standard error behind a fixed-horizon interval at alpha 0.05."""
    t_crit = scipy_stats.t.ppf(0.975, comparison["degrees_of_freedom"])
    return (comparison["ci_high"] - comparison["ci_low"]) / (2.0 * t_crit)


def _stacked(
    arms: list[tuple[str, np.ndarray, np.ndarray]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    y = np.concatenate([a[1] for a in arms])
    x = np.concatenate([a[2] for a in arms])
    arm = np.repeat(np.arange(len(arms)), [a[1].size for a in arms])
    sizes = np.array([a[1].size for a in arms], dtype=float)[arm]
    return y, x, arm, sizes


def test_cuped_does_not_widen_the_interval_and_reports_the_real_reduction() -> None:
    arms = _issue_arms()
    plain = _run(arms, cuped=False)["comparisons"][0]
    result = _run(arms)
    adjusted = result["comparisons"][0]
    cuped = result["analysis_settings"]["input_interpretation"]["cuped"]

    assert adjusted["ci_high"] - adjusted["ci_low"] < plain["ci_high"] - plain["ci_low"]
    assert adjusted["ci_low"] < 3.0 < adjusted["ci_high"]
    # The fall in the variance of the estimated difference, not the within-arm R^2 (64%).
    realised = 100.0 * (1.0 - _se(adjusted) ** 2 / _se(plain) ** 2)
    assert cuped["variance_reduction_pct"] == pytest.approx(realised, rel=1e-6)
    assert 15.0 < cuped["variance_reduction_pct"] < 30.0
    assert cuped["r_squared"] > 0.6


@pytest.mark.parametrize("arms", [_issue_arms(), _three_arms()], ids=["90-10", "three-arms"])
def test_matches_statsmodels_weighted_ancova(arms: list[tuple[str, np.ndarray, np.ndarray]]) -> None:
    """The slope and lifts are those of WLS ``y ~ arm + x`` weighted by ``1 / (n_k (n_k - 1))``."""
    y, x, arm, sizes = _stacked(arms)
    dummies = (arm[:, None] == np.arange(1, len(arms))[None, :]).astype(float)
    design = np.column_stack([np.ones_like(y), dummies, x])
    fit = sm.WLS(y, design, weights=1.0 / (sizes * (sizes - 1.0))).fit(cov_type="HC2")

    result = _run(arms)
    cuped = result["analysis_settings"]["input_interpretation"]["cuped"]
    assert cuped["theta"] == pytest.approx(fit.params[-1], rel=1e-8)
    for k, comparison in enumerate(result["comparisons"], start=1):
        assert comparison["absolute_lift"] == pytest.approx(fit.params[k], rel=1e-8)
        assert _se(comparison) == pytest.approx(fit.bse[k], rel=2e-3)


def test_two_arm_standard_error_matches_lin_interacted_adjustment() -> None:
    """For two arms the weighted slope is as efficient as a slope per arm (Lin 2013).

    Lin's estimator is the treatment coefficient of ``y ~ t + x_c + t:x_c`` with ``x_c`` centred
    on the pooled mean. Its HC2 standard error treats that mean as fixed; for the effect in the
    population it also needs ``(theta_t - theta_c)^2 Var(x) / N``.
    """
    arms = _issue_arms()
    y, x, arm, _ = _stacked(arms)
    t = arm.astype(float)
    x_c = x - x.mean()
    lin = sm.OLS(y, np.column_stack([np.ones_like(y), t, x_c, t * x_c])).fit(cov_type="HC2")
    lin_se = np.sqrt(lin.bse[1] ** 2 + lin.params[3] ** 2 * x.var(ddof=1) / y.size)
    unadjusted = sm.OLS(y, np.column_stack([np.ones_like(y), t])).fit(cov_type="HC2")
    pooled = sm.OLS(y, np.column_stack([np.ones_like(y), t, x])).fit(cov_type="HC2")

    comparison = _run(arms)["comparisons"][0]
    assert _se(comparison) == pytest.approx(lin_se, rel=2e-3)
    assert comparison["absolute_lift"] == pytest.approx(lin.params[1], abs=0.01 * lin_se)
    assert _se(comparison) < unadjusted.bse[1]
    assert _se(comparison) < pooled.bse[1]


def test_equal_split_keeps_the_unweighted_within_arm_slope() -> None:
    rng = np.random.default_rng(3)
    arms = []
    for name, slope in (("control", 1.0), ("treatment", 0.3)):
        x = rng.normal(10, 3, 4000)
        arms.append((name, slope * x + rng.normal(0, 2, x.size), x))
    y, x, arm, _ = _stacked(arms)
    fit = sm.OLS(y, np.column_stack([np.ones_like(y), arm.astype(float), x])).fit()
    cuped = _run(arms)["analysis_settings"]["input_interpretation"]["cuped"]
    assert cuped["theta"] == pytest.approx(fit.params[2], rel=1e-9)
