# Data-quality checks and gates

Before a user trusts a result, ablift checks that the traffic split, the covariates and the units look like a properly randomized test. `--validate-only` runs those checks without any inference. `--aa` runs them on pre-period data and also confirms that no arm differs from control. With `--recommend`, a flag that means assignment or data is broken replaces the recommendation with `investigate_data_quality`, while a diagnostic flag only informs.

## Sub-features

- `dq-validate` checks an input and reports flags without estimating anything.
- `dq-validate-state` checks that a look continues a state file, without writing it.
- `dq-aa` passes pre-period data with a sound split, balanced covariate, unique units and no difference.
- `dq-aa-fail` fails on a broken split, a real difference, an imbalanced covariate, a covariate that copies the outcome, or repeated users.
- `dq-aa-resample` measures the false-positive rate by reassigning rows at random.
- `dq-gate` replaces the recommendation when a gating flag fires.
- `dq-diagnostic` leaves the recommendation alone when only a diagnostic flag fires.
- `dq-errors` rejects flag combinations that make no sense.

## How to get to it (user POV)

- `ablift analyze <input> --validate-only`, optionally with `--state <file>`.
- `ablift analyze <pre-period input> --aa`, optionally with `--aa-resamples <N>` on row-level data.
- `ablift analyze <input> --recommend`. The gates apply without any extra flag.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds, including `$FX`.
- In `$FX/rows.csv`, `pre_converted` and `pre_revenue` have no treatment effect, `converted` has a large one, and `pre_biased` is `pre_revenue` plus 5 in `treatment` only.
- `$FX/rows_repeated_users.csv` is `rows.csv` plus 10 users repeated in their own arm and 10 control users repeated in `treatment`.
- `$EV/dq.state.json` doesn't exist yet in this run.

- **Validate only.** Run `$VA run dq-validate -- analyze "$EX/checkout_test.csv" --method sequential --validate-only`. Exit `0`. `.valid` is `true`, `.srm.passed` is `true`, `.variants` has 3 entries, `.risk_flags` is `[]`, and there is no `comparisons` key.
- **Validate reports a broken split.** Run `$VA sh dq-validate-srm -- 'printf "variant,visitors,conversions\ncontrol,50000,2000\nb,48500,2100\n" | ablift analyze - --method fixed --validate-only'`. Exit `0`. `.valid` is still `true`, `.srm.passed` is `false`, and `.risk_flags` is `["srm_detected"]`.
- **Validate reports covariate checks.** Run `$VA run dq-validate-cuped -- analyze "$FX/rows.csv" --method fixed --columns variant=arm,outcome=revenue,covariate=pre_biased --validate-only`. Exit `0`. `.risk_flags` is `["covariate_imbalance"]`, `.cuped.covariate_imbalanced` is `true`, and `.arpu_tail_diagnostics.source` is `row_level`.
- **Validate does not create a state file.** Run `$VA run dq-state-new -- analyze "$EX/sequential_looks/day1.csv" --method sequential --experiment-name dq --state "$EV/dq.state.json" --validate-only`. Exit `0`, and `$EV/dq.state.json` does not exist.
- **Validate checks continuity, read-only.** Record one real look with `$VA run dq-state-look -- analyze "$EX/sequential_looks/day2.csv" --method sequential --experiment-name dq --state "$EV/dq.state.json"`. Then run `$VA run dq-state-ok -- analyze "$EX/sequential_looks/day3.csv" --method sequential --experiment-name dq --state "$EV/dq.state.json" --validate-only` and `$VA run dq-state-bad -- analyze "$EX/sequential_looks/day1.csv" --method sequential --experiment-name dq --state "$EV/dq.state.json" --validate-only`. `dq-state-ok` exits `0` with `.valid` `true`. `dq-state-bad` exits `1` and stderr says `visitors for control decreased from 24000 to 12000`. Afterwards `jq '.looks|length' "$EV/dq.state.json"` still prints `1`.
- **Validate refuses a report.** Run `$VA run dq-validate-report -- analyze "$EX/checkout_test.csv" --method fixed --validate-only --report "$EV/dq.md"`. Exit `2`, and `$EV/dq.md` does not exist.
- **A/A passes on aggregated counts.** Run `$VA sh dq-aa-pass -- 'printf "variant,visitors,conversions\ncontrol,20000,800\ntreatment,20000,805\n" | ablift analyze - --method fixed --aa'`. Exit `0`. In `.aa_check`, `passed`, `srm_passed` and `null_preserved` are `true`, `flagged_variants` is `[]`, and `covariate_balanced` and `unit_checks_passed` are `null`. `.recommendation` is `null`.
- **A/A passes on rows.** Run `$VA run dq-aa-rows -- analyze "$FX/rows.csv" --method fixed --aa --columns variant=arm,outcome=pre_converted,covariate=pre_revenue,unit=user_id`. Exit `0`. In `.aa_check`, `passed`, `covariate_balanced` and `unit_checks_passed` are all `true`.
- **A/A fails on a broken split.** Run `$VA sh dq-aa-srm -- 'printf "variant,visitors,conversions\ncontrol,50000,2000\ntreatment,48500,1940\n" | ablift analyze - --method fixed --aa'`. Exit `0`. `.aa_check.srm_passed` and `.aa_check.passed` are `false`, and `.risk_flags` is `["srm_detected", "aa_validation_failed"]`.
- **A/A fails on a real difference.** Run `$VA run dq-aa-effect -- analyze "$FX/rows.csv" --method fixed --aa --columns variant=arm,outcome=converted`. Exit `0`. `.aa_check.flagged_variants` is `["treatment"]`, `null_preserved` and `passed` are `false`, and `.risk_flags` is `["aa_validation_failed"]`.
- **A/A fails on an imbalanced covariate.** Run `$VA run dq-aa-imbalance -- analyze "$FX/rows.csv" --method fixed --aa --columns variant=arm,outcome=pre_converted,covariate=pre_biased`. Exit `0`. `.aa_check.covariate_balanced` and `passed` are `false`, and `.risk_flags` is `["covariate_imbalance", "aa_validation_failed"]`.
- **A/A fails on a covariate that copies the outcome.** Run `$VA run dq-aa-leak -- analyze "$FX/rows.csv" --method fixed --aa --columns variant=arm,outcome=pre_biased,covariate=pre_revenue`. Within each arm the outcome is the covariate plus a constant, which is what a copy of the outcome looks like. Exit `0`. `.aa_check.passed` is `false`, `.aa_check.reason` names `covariate_leakage_suspected`, and `.risk_flags` is `["covariate_leakage_suspected", "aa_validation_failed"]`.
- **A/A fails on repeated users.** Run `$VA run dq-aa-units -- analyze "$FX/rows_repeated_users.csv" --method fixed --aa --columns variant=arm,outcome=pre_converted,unit=user_id`. Exit `0`. `.aa_check.unit_checks_passed` and `passed` are `false`, `.analysis_settings.input_interpretation.unit_checks` has `duplicate_rows` `10` and `cross_arm_units` `10`, and `.risk_flags` is `["duplicate_units", "cross_arm_units", "aa_validation_failed"]`.
- **A/A resampling.** Run `$VA run dq-aa-resample -- analyze "$FX/rows.csv" --method fixed --aa --aa-resamples 2000 --random-seed 7 --columns variant=arm,outcome=pre_revenue`. Exit `0`. In `.aa_check.resampling`, `passed` is `true`, `resamples` is `2000`, and `comparisons[0]` has `calibration: "consistent"` with a `false_positive_rate` between 0.04 and 0.06.
- **Gate: imbalanced covariate.** Run `$VA run dq-gate-imbalance -- analyze "$FX/rows.csv" --method fixed --recommend --columns variant=arm,outcome=revenue,covariate=pre_biased`. Exit `0`. `.recommendation.action` is `investigate_data_quality`, `.recommendation.evidence.kind` is `rule`, and `.risk_flags` is `["covariate_imbalance"]`.
- **Gate: a covariate that copies the outcome.** Run `$VA run dq-gate-leak -- analyze "$FX/rows.csv" --method fixed --recommend --columns variant=arm,outcome=pre_biased,covariate=pre_revenue`. Exit `0`. `.recommendation.action` is `investigate_data_quality`, `.risk_flags` is `["covariate_leakage_suspected"]`, and `.analysis_settings.input_interpretation.cuped` has `covariate_leakage_suspected: true` with `r_squared` above 0.99.
- **Gate: repeated users.** Run `$VA run dq-gate-units -- analyze "$FX/rows_repeated_users.csv" --method fixed --recommend --columns variant=arm,outcome=converted,unit=user_id`. Exit `0`. `.recommendation.action` is `investigate_data_quality`, and `.risk_flags` is `["duplicate_units", "cross_arm_units"]`.
- **No gate on clean rows.** Run `$VA run dq-gate-clean -- analyze "$FX/rows.csv" --method fixed --recommend --columns variant=arm,outcome=converted,unit=user_id`. Exit `0`. `.recommendation.action` is `ship_treatment`, `.recommendation.evidence.kind` is `p_value`, and `.risk_flags` is `[]`. The 20 extra rows are the only difference from the previous drive.
- **A diagnostic flag does not gate.** Run `$VA run dq-peek -- analyze "$EX/sequential_looks/day3.csv" --method fixed --recommend --look-id day-3`. Exit `0`. `.risk_flags` is `["fixed_horizon_peeking"]`, and `.recommendation.action` is `ship_new_checkout`.
- **A/A refuses a recommendation.** Run `$VA run dq-aa-recommend -- analyze "$EX/checkout_test.csv" --method fixed --aa --recommend`. Exit `2`, and stderr says `--aa cannot be combined with --recommend`.
- **Resampling needs rows.** Run `$VA run dq-aa-resample-agg -- analyze "$EX/checkout_test.csv" --method fixed --aa --aa-resamples 200`. Exit `1`, and stderr says `needs row-level`.
- **Proof.** Keep `$EV/dq-*.*` and `$EV/dq.state.json`. For a gate, quote the flag, the action and the rationale together.

## Gotchas

- Every failed check here exits `0`. Assert on `.aa_check.passed`, `.srm.passed`, `.risk_flags` and `.recommendation.action`, never on the exit code.
- `.valid: true` means the input can be analysed, not that the data is healthy. Read `.risk_flags`.
- `--validate-only` output has its own shape: `cuped` and `arpu_tail_diagnostics` sit at the top level, and there is no `analysis_settings`.
- `aa_check.covariate_balanced` and `unit_checks_passed` are `null`, not `true`, when no covariate or unit column was mapped.
- A calibrated test still reports `inflated` on about 2.5% of seeds. On this fixture `--aa-resamples 200 --random-seed 1` does (17 of 200), and 2000 resamples with the same seed is `consistent`. Don't read one small resampling run as a product bug.
- The leak recipes also flag `treatment` in `aa_check.flagged_variants`, because `pre_biased` is 5 higher there. The leak flag is what they prove.
- The leak recipes trip the variance check (`r_squared` above 0.99). The exact-copy check, which fills `cuped.covariates_equal_to_outcome`, is not driven: no fixture column equals another on every row.
- The traffic-split gate on the recommendation is the `srm-gate` recipe in [analyze.md](./analyze.md). `stratum_srm_detected` is not driven here, because stratified analysis is not mapped yet.
- `dq-state-look` records day 2 as look 1 of a new state file. That is why day 3 continues it and day 1 does not.
