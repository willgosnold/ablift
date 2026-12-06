# Geo and switchback tests

`ablift did` estimates a treatment effect from a unit-by-period panel with difference-in-differences. It uses cluster-robust (CR2) standard errors, a pre-trend check and leave-one-unit-out refits. `--validate-only` checks the panel without estimating, and `--report` writes a Markdown summary.

## Sub-features

- `did-estimate` gives the effect estimate, CI, p-value and relative lift.
- `did-report` writes the JSON and the Markdown report to files.
- `did-validate` runs a pre-flight panel check without an estimate.
- `did-columns` maps headers to `unit`, `period`, `outcome` and `treated`, and errors when they are missing.

## How to get to it (user POV)

- `ablift did <panel.csv> --columns unit=...,period=...,outcome=...,treated=...`.
- `ablift did <panel> --validate-only`.
- `cat panel.csv | ablift did -`.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds.
- `$EX/geo_panel.csv` has headers `region,week,sales,live`: 12 regions by 10 weeks, 6 treated from week 7.

- **Estimate with report.** Run `$VA run did -- did "$EX/geo_panel.csv" --columns unit=region,period=week,outcome=sales,treated=live --output "$EV/did.json" --report "$EV/did.md"`. Exit `0` and stdout is empty. In `$EV/did.json`, `.method` is `did`, `.design` is `common_timing`, `.standard_error_type` is `cluster_robust_cr2`, `.effect.estimate` ≈ 7.78 with `.effect.ci_low` > 0, `.effect.significant` is `true`, and `.pre_trend.status` is `passed`. `$EV/did.md` starts with `# Difference-in-Differences Report` and says `12 units x 10 periods`.
- **Validate only.** Run `$VA run did-validate -- did "$EX/geo_panel.csv" --columns unit=region,period=week,outcome=sales,treated=live --validate-only`. Exit `0`. `.valid` is `true`, `.risk_flags` is `[]`, and the output has no `effect` key.
- **Missing columns.** Run `$VA run did-nocols -- did "$EX/geo_panel.csv"`. Exit `2`, and stderr lists `Available headers: region, week, sales, live`.
- **Stdin.** Run `$VA sh did-stdin -- 'cat "$REPO/examples/geo_panel.csv" | ablift did - --columns unit=region,period=week,outcome=sales,treated=live'`. Exit `0`, and `.effect.estimate` matches **Estimate**.
- **Proof.** Keep `$EV/did.json`, `$EV/did.md` and `$EV/did-*.*`.

## Gotchas

- Without `--columns`, the headers must be literally `unit,period,outcome,treated`.
- The pre-trend verdict is `.pre_trend.status` (`passed` here). There is no `.pre_trend.passed` field, and `.pre_trend.joint_p_value` is `null` for this panel because only the linear-slope test runs.
- Inside `$VA sh`, `$REPO` is the checkout's root, so `$REPO/examples` is the same directory as `$EX`.
- Staggered rollouts are rejected. Only common-timing panels are estimated.
