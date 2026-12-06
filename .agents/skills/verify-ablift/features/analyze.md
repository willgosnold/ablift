# Analyze an experiment

`ablift analyze` reads per-variant results and returns JSON with lifts, intervals and the evidence the chosen method produces: a posterior probability for bayesian, an e-value and always-valid p-value for sequential, a p-value for fixed. It also returns SRM and data-quality flags, and an opt-in recommendation.

## Sub-features

- `analyze-bayesian` gives the probability each arm beats control and `probability_best` across arms.
- `analyze-sequential` gives an mSPRT e-value against a threshold, with always-valid intervals.
- `analyze-fixed` gives a single-look p-value per comparison.
- `analyze-recommend` gives an opt-in `recommendation` naming the statistic it rests on.
- `analyze-srm-gate` reports a sample ratio mismatch and makes it the recommendation. The other gates are in [data-quality.md](./data-quality.md).
- Row-level input and CUPED have their own files: [row-level.md](./row-level.md) and [cuped.md](./cuped.md).
- `analyze-report` writes a Markdown report and the JSON output to files.
- `analyze-inputs` reads CSV, XLSX and JSON files, and CSV or JSON piped on stdin.
- `analyze-columns` maps a wide warehouse export by header.
- `analyze-no-method` warns when no method is given and falls back to `bayesian`.
- `analyze-errors` gives clean errors with exit codes 1 and 2.

## How to get to it (user POV)

- `ablift analyze <file>` with a CSV, XLSX or JSON file.
- `ablift analyze --input <file>`, the same as the positional argument.
- `... | ablift analyze -` with CSV or JSON on stdin.
- `--output <path>` and `--report <path>` write files instead of stdout.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds.
- `$EX/checkout_test.csv` has `control`, `new_checkout` and `express_pay` at 30000 visitors each.
- `$EX/conversion_multivariant.csv` has `control`, `v1` and `v2` at 50000 users each, with an `is_control` column.

- **Sequential (CSV file).** Run `$VA run seq -- analyze "$EX/checkout_test.csv" --method sequential`. Exit `0`. `jq '[.comparisons[]|{treatment,e_value,e_threshold,significant}]' "$EV/seq.stdout"` shows `e_threshold` `40` on both rows (two comparisons, Bonferroni: 1 / 0.025), `new_checkout` significant with `e_value` far above it, and `express_pay` not significant with an `e_value` below 1.
- **Fixed.** Run `$VA run fixed -- analyze "$EX/checkout_test.csv" --method fixed`. Exit `0`. `new_checkout` has `significant: true` with `p_value` below 0.001, `express_pay` has `significant: false`, and every `e_value` is `null`.
- **Bayesian with recommendation and report.** Run `$VA run bayes -- analyze "$EX/conversion_multivariant.csv" --method bayesian --recommend --output "$EV/bayes.json" --report "$EV/bayes.md"`. Exit `0` and `$EV/bayes.stdout` is empty. In `$EV/bayes.json`, `.recommendation.action` is `ship_v2`, `.recommendation.evidence.kind` is `probability_beats_control`, and `v2` has the highest `.bayesian_arms[].probability_best`. `$EV/bayes.md` starts with `# A/B Analysis Report: conversion_multivariant`, and its Executive Summary reads `Ship \`v2\``.
- **Recommendation off by default.** In `$EV/seq.stdout` and `$EV/fixed.stdout`, `.recommendation` is `null`.
- **SRM gates the recommendation.** Run `$VA sh srm-gate -- 'printf "variant,visitors,conversions\ncontrol,50000,2000\nb,48500,2100\n" | ablift analyze - --method fixed --recommend'`. Exit `0`. `.srm.passed` is `false`, `.risk_flags` contains `srm_detected`, `.recommendation.action` is `investigate_data_quality`, and `.recommendation.evidence.kind` is `srm_p_value`.
- **XLSX through `--input`.** Run `$VA run xlsx -- analyze --input "$EX/arpu_bayesian.xlsx" --sheet Sheet1 --method bayesian`. Exit `0`. Every `.comparisons[].metric` is `arpu`, and `v1` has `probability_beats_control` above 0.99.
- **JSON file.** Run `$VA run json -- analyze "$EX/latency_guardrail.json" --method fixed`. Exit `0`. `.experiment_name` is `checkout_latency_guardrail`, `.guardrails[0].name` is `p95_latency_ms` with `passed: true`, and `.guardrails_passed` is `true`.
- **Stdin (JSON).** Run `$VA sh stdin -- 'ablift example-input | ablift analyze - --method sequential'`. Exit `0`, and the stdout JSON has `"schema_version": "1"` and a non-empty `.comparisons`. The **SRM** bullet above covers CSV on stdin.
- **Wide export.** Run `$VA run wide -- analyze "$EX/warehouse_export.csv" --method fixed --columns variant=variant_name,visitors=exposed_users,conversions=converters,is_control=is_control`. Exit `0`. `.analysis_settings.input_interpretation.column_roles` echoes the mapping, and `.control_variant` is `control`.
- **No method.** Run `$VA run no-method -- analyze "$EX/checkout_test.csv"`. Exit `0`, `.method` is `bayesian`, and stderr starts with `Warning: no method given`.
- **Input error.** Run `$VA sh bad-input -- 'printf "variant,visitors,conversions\ncontrol,100,150\nb,100,10\n" | ablift analyze - --method fixed'`. Exit `1`. stderr starts with `Error:`, says `looks like revenue, not conversions`, and has no `Traceback`.
- **Usage error.** Run `$VA run bad-flag -- analyze "$EX/checkout_test.csv" --method nope`. Exit `2`, and stderr names the valid `--method` choices.
- **Proof.** Keep `$EV/{seq,fixed,bayes,srm-gate,xlsx,json,stdin,wide,no-method,bad-input,bad-flag}.*`, `$EV/bayes.json` and `$EV/bayes.md`.

## Gotchas

- Without `--method`, `analyze` falls back to `bayesian` and prints a deprecation warning on stderr. The fallback is removed in 1.0. Always pass `--method`, or the warning lands in your evidence.
- Running from the repo root would pick up the repo's `[tool.ablift]` (`samples`, `random_seed`, `method`). `$VA` avoids that. Never `cd` into the repo inside a `$VA sh` command.
- Comparison rows name arms in `treatment` and `control`, not `variant`.
- The sequential `e_threshold` is `1 / alpha_per_comparison`, so it is 20 with one treatment and 40 with two. Assert `e_value > e_threshold`, not a fixed number.
- With `--output`, stdout is empty, so read the file.
- A failing SRM check does not change the exit code. Read `.srm.passed` and `.risk_flags`.
- `examples/latency_guardrail.json` has a quantile guardrail, which only `--method fixed` accepts. Under `bayesian` it exits `1`.
