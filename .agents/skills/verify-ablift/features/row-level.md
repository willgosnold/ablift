# Row-level and cluster input

`ablift analyze` also accepts one row per randomization unit instead of one row per variant. It counts 0/1 outcomes into a conversion rate, treats other numbers as revenue per unit, compares a percentile such as p95 latency, and analyses one row per cluster as a ratio of cluster totals, so the interval reflects the units that were randomized.

## Sub-features

- `rows-conversion` counts 0/1 outcomes into a conversion rate per arm.
- `rows-revenue` analyses any other numeric outcome as ARPU.
- `rows-positional` detects a `variant,outcome` table as row-level without `--columns`.
- `rows-unit` checks that each unit appears once and in one arm.
- `rows-quantile` compares a percentile of the outcome between arms.
- `rows-cluster` analyses one row per cluster as a ratio metric.
- `rows-errors` rejects a metric the data cannot support.

## How to get to it (user POV)

- `ablift analyze <rows.csv> --columns variant=<header>,outcome=<header>[,unit=<header>]`.
- `... | ablift analyze -` with a two-column `variant,outcome` table.
- `ablift analyze <rows.csv> --method fixed --primary-metric quantile --quantile <Q>`.
- `ablift analyze <clusters.csv> --columns variant=<header>,numerator=<header>,denominator=<header>[,unit=<header>]`.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds, including `$FX`.
- `$FX/rows.csv` has 4000 users, 2000 per arm (`control`, `treatment`), with headers `user_id,arm,converted,revenue,pre_revenue,pre_biased,pre_converted`.
- `$EX/latency_rows.csv` has 1500 latency values per arm. `$EX/cluster_accounts.csv` has one row per account, 40 accounts per arm.

- **Conversion from 0/1 rows.** Run `$VA run rows-conv -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=converted,unit=user_id`. Exit `0`. `.analysis_settings.input_interpretation.source_type` is `row_level`, `.srm.observed` is `[2000, 2000]`, and `.comparisons[0]` has `metric: "conversion_rate"`, `control_rate` `0.1`, `treatment_rate` `0.201` and `significant: true`.
- **Unit checks.** In `$EV/rows-conv.stdout`, `.analysis_settings.input_interpretation.unit_checks` has `units` `4000` and `0` for `duplicate_rows`, `cross_arm_units` and `blank_units`, and `.risk_flags` is `[]`.
- **Positional rows on stdin.** Run `$VA sh rows-stdin -- 'cut -d, -f2,3 "$FX/rows.csv" | ablift analyze - --method fixed'`. Exit `0`, `source_type` is `row_level`, and `.comparisons` equals the one in `$EV/rows-conv.stdout`.
- **Revenue rows.** Run `$VA run rows-revenue -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue`. Exit `0`. `.comparisons[0]` has `metric: "arpu"`, `control_rate` ≈ 24.71, `treatment_rate` ≈ 25.27, and `significant: false` (p ≈ 0.18). `.analysis_settings.input_interpretation.arpu_tail_diagnostics` has `source: "row_level"` and `heavy_tailed: false`.
- **Wrong metric for the data.** Run `$VA run rows-wrong-metric -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue --primary-metric conversion_rate`. Exit `2`, and stderr says `conversion_rate needs 0/1 outcomes`.
- **p95 latency.** Run `$VA run rows-p95 -- analyze "$EX/latency_rows.csv" --method fixed --primary-metric quantile --quantile 0.95`. Exit `0`. `.comparisons[0]` has `metric: "quantile"`, `quantile` `0.95`, `control_rate` ≈ 546, `treatment_rate` ≈ 606, `ci_low` above 0 and `significant: true`.
- **Quantile needs fixed.** Run `$VA run rows-p95-bayes -- analyze "$EX/latency_rows.csv" --method bayesian --primary-metric quantile --quantile 0.95`. Exit `1`, and stderr says `quantile metrics support method 'fixed' only`.
- **Quantile needs rows.** Run `$VA run rows-p95-agg -- analyze "$EX/checkout_test.csv" --method fixed --primary-metric quantile --quantile 0.95`. Exit `1`, and stderr says `needs row-level input`.
- **One row per cluster.** Run `$VA run rows-cluster -- analyze "$EX/cluster_accounts.csv" --method fixed --columns variant=arm,numerator=converted_users,denominator=users,unit=account_id`. Exit `0`. `.comparisons[0]` has `metric: "ratio"`, `control_rate` ≈ 0.110, `treatment_rate` ≈ 0.132, `significant: false` (p ≈ 0.27), and a `ratio_components` object with `numerator` and `denominator`. `.srm.observed` is `[40, 40]`, and `unit_checks.units` is `80`.
- **The cluster interval is wider than the naive one.** Run `$VA sh rows-naive -- 'printf "variant,visitors,conversions\ncontrol,1655,182\ntreatment,1711,225\n" | ablift analyze - --method fixed'`, which is the same accounts with every user counted as a unit. `jq -s '(.[0].comparisons[0]) as $c | (.[1].comparisons[0]) as $n | {lift_gap: ($c.absolute_lift - $n.absolute_lift), width_ratio: (($c.ci_high - $c.ci_low) / ($n.ci_high - $n.ci_low))}' "$EV/rows-cluster.stdout" "$EV/rows-naive.stdout"` shows a `lift_gap` of 0 to nine decimal places and a `width_ratio` ≈ 1.75.
- **Proof.** Keep `$EV/rows-*.*`, and name the fixture file each drive read.

## Gotchas

- `$FX/rows.csv` is synthetic and built by `launch` from fixed integer hashes, so its numbers are the same in every run. They prove behaviour, not realism.
- Without `--columns`, a table is row-level only when its first column repeats. That is why the stdin recipe cuts the file down to `arm,converted`.
- `.srm.observed` counts rows. For a cluster file that is clusters (40 and 40), not users.
- `control_rate` and `treatment_rate` hold the arm's mean, ratio or quantile, whatever the metric.
- A quantile metric cannot be combined with `--covariate-column`, `--stratum-column`, `--winsorize` or `--bootstrap-samples`.
- The naive recipe's p-value (≈ 0.055) looks much stronger than the cluster one (≈ 0.27). That gap is the reason to analyse clusters as clusters, not a defect.
