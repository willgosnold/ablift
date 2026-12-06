# CUPED variance reduction

A user who has a pre-experiment measurement for each unit, such as last month's revenue, passes it as a covariate. ablift uses it to remove predictable variation from the outcome, which narrows the interval without biasing the lift. It reports how much variance it removed and checks that the covariate is balanced between arms.

## Sub-features

- `cuped-rows` adjusts a row-level analysis with `--covariate-column`.
- `cuped-columns` takes the covariate as a `covariate=` role in `--columns`.
- `cuped-json` takes per-arm sufficient statistics from aggregated JSON.
- `cuped-methods` applies under `fixed`, `sequential` and `bayesian`.
- `cuped-folds` cross-fits the slope with `--cuped-folds`.
- `cuped-balance` flags a covariate that differs between arms.
- `cuped-errors` rejects inputs and metrics CUPED cannot use.

## How to get to it (user POV)

- `ablift analyze <rows.csv> --covariate-column <header>` on row-level data.
- `ablift analyze <rows.csv> --columns variant=<h>,outcome=<h>,covariate=<h>`.
- `ablift analyze <input.json>` whose variants carry `covariate_sum`, `covariate_sum_squares` and `outcome_covariate_sum`.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds, including `$FX`.
- In `$FX/rows.csv`, `revenue` is `5 + 0.8 * pre_revenue + noise`, plus `0.6` in `treatment`. `pre_biased` is `pre_revenue + 5` in `treatment` only.
- `$FX/rows_aggregated.json` holds the per-arm sums of the same `revenue` and `pre_revenue` columns.

- **Baseline without CUPED.** Run `$VA run cuped-off -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue`. Exit `0`. `.comparisons[0]` has `absolute_lift` ≈ 0.559, an interval that contains 0 (≈ -0.25 to 1.37) and `significant: false`.
- **With CUPED.** Run `$VA run cuped-on -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue --covariate-column pre_revenue`. Exit `0`. `.comparisons[0]` has `absolute_lift` ≈ 0.585, `ci_low` above 0 (≈ 0.21 to 0.96) and `significant: true` (p ≈ 0.002). `.analysis_settings.input_interpretation.cuped` has `enabled: true`, `theta` ≈ 0.795, `r_squared` ≈ 0.787, `variance_reduction_pct` ≈ 78.7 and `covariate_imbalanced: false`.
- **The interval narrows by the reported amount.** `jq -s '((.[1].comparisons[0] | .ci_high - .ci_low) / (.[0].comparisons[0] | .ci_high - .ci_low))' "$EV/cuped-off.stdout" "$EV/cuped-on.stdout"` prints ≈ 0.461, which is the square root of `1 - 0.787`.
- **`covariate=` in `--columns`.** Run `$VA run cuped-columns -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue,covariate=pre_revenue`. Exit `0`, and `.comparisons` equals the one in `$EV/cuped-on.stdout`.
- **Aggregated JSON.** Run `$VA run cuped-json -- analyze "$FX/rows_aggregated.json" --method fixed`. Exit `0`. `absolute_lift`, `ci_low`, `ci_high` and `cuped.theta` match `$EV/cuped-on.stdout` to nine decimal places.
- **Sequential.** Run `$VA run cuped-seq-off -- analyze "$FX/rows.csv" --method sequential --columns variant=arm,outcome=revenue` and `$VA run cuped-seq -- analyze "$FX/rows.csv" --method sequential --columns variant=arm,outcome=revenue --covariate-column pre_revenue`. Both exit `0`. `.comparisons[0].e_value` rises from ≈ 0.4 to ≈ 8.4. Both stay below `e_threshold` (20), so `significant` is `false` in both.
- **Bayesian.** Run `$VA run cuped-bayes-off -- analyze "$FX/rows.csv" --method bayesian --columns variant=arm,outcome=revenue` and `$VA run cuped-bayes -- analyze "$FX/rows.csv" --method bayesian --columns variant=arm,outcome=revenue --covariate-column pre_revenue`. Both exit `0`. `.comparisons[0].probability_beats_control` rises from ≈ 0.91 to above 0.99.
- **Cross-fitting.** Run `$VA run cuped-folds -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue --covariate-column pre_revenue --cuped-folds 5`. Exit `0`. `cuped.cross_fitted` is `true`, `cuped.folds` is `5`, `.analysis_settings.random_seed` is `7`, and the comparison is still `significant` with `absolute_lift` ≈ 0.587.
- **Imbalanced covariate.** Run `$VA run cuped-imbalance -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue,covariate=pre_biased`. Exit `0`. `.risk_flags` contains `covariate_imbalance`, `cuped.covariate_imbalanced` is `true`, and `cuped.covariate_balance_p_value` is below 0.001.
- **Needs rows.** Run `$VA run cuped-agg-csv -- analyze "$EX/checkout_test.csv" --method fixed --covariate-column 3`. Exit `2`, and stderr says `--covariate-column requires row-level`.
- **Not with a quantile metric.** Run `$VA run cuped-quantile -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue --primary-metric quantile --quantile 0.5 --covariate-column pre_revenue`. Exit `2`, and stderr says `cannot be combined with`.
- **Unknown header.** Run `$VA run cuped-bad-header -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue --covariate-column nope`. Exit `2`, and stderr lists `Available headers: user_id, arm, converted, revenue, pre_revenue, pre_biased, pre_converted`.
- **Proof.** Keep `$EV/cuped-*.*`. Quote the lift, the interval and `cuped.variance_reduction_pct` from the off and on runs side by side.

## Gotchas

- CUPED changes the point estimate as well as the interval (0.559 to 0.585 here). A lift that moves is expected, not a bug.
- `theta` is close to the fixture's slope of 0.8, not equal to it. ablift fits one slope per arm (`theta_by_arm`), and `theta` is the control arm's.
- `variance_reduction_pct` is the fall in the variance of the treatment-minus-control difference. It is close to `r_squared` here only because the arms are the same size and share a slope.
- A covariate unrelated to the outcome gives a `variance_reduction_pct` near zero, and it can be slightly negative. With `outcome=converted,covariate=pre_revenue` on this fixture it is about -0.05.
- A covariate that copies the outcome, or explains at least 99% of its variance, raises `covariate_leakage_suspected`, which gates the recommendation. This fixture's `r_squared` of 0.787 is well below that. The gate is driven in [data-quality.md](./data-quality.md).
- The comparison under `sequential` is not significant even with CUPED on this fixture. Assert that the e-value rose, not that it crossed.
- The JSON entry point needs the sums, not the rows, and loses precision when the covariate has a huge constant offset. See `docs/methods.md`.
- `--bootstrap-samples` also exits `2` with a covariate, and CUPED does not apply to ratio metrics.
