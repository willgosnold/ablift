# Plan a test

`ablift duration` estimates the sample size and days a test needs under the chosen method. `ablift power` gives either the smallest lift a given sample can detect, or the power to detect a given lift. Both refuse to run without a method, because the method changes the answer.

## Sub-features

- `duration-flags` takes sample size and days from flags.
- `duration-file` takes the same from a CSV or XLSX of assumptions.
- `duration-needs-method` gives a usage error without `--method`.
- `power-mde` solves for the minimum detectable effect at a sample size.
- `power-power` solves for power at a given lift.

## How to get to it (user POV)

- `ablift duration --method <m> --baseline-rate <p> --relative-mde <r> --daily-traffic <n>`.
- `ablift duration --input <assumptions.csv|.xlsx>`.
- `ablift power --method <m> --baseline-rate <p> --n-per-variant <n> [--relative-mde <r>]`.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds.
- `$EX/duration_inputs.csv` is one row: `sequential,0.04,0.05,50000,3,0.05,0.8`, meaning three variants.

- **Duration from flags.** Run `$VA run dur -- duration --method sequential --baseline-rate 0.04 --relative-mde 0.05 --daily-traffic 50000`. Exit `0`. `.method` is `sequential`, `.n_per_variant` ≈ 325k, `.recommended_days` is `14`, and `.diagnostics.sequential_inflation` is above 2, meaning sequential needs about twice the fixed-horizon sample in `.diagnostics.fixed_horizon_n_per_variant`.
- **Duration from a file.** Run `$VA run dur-csv -- duration --input "$EX/duration_inputs.csv"`. Exit `0`. `.assumptions.n_variants` is `3`, `.diagnostics.alpha_per_comparison` is `0.025`, and `.n_by_variant` has 3 entries.
- **Duration from XLSX.** Run `$VA run dur-xlsx -- duration --input "$EX/duration_inputs.xlsx" --sheet Sheet1`. Exit `0`. This sheet holds a different, Bayesian scenario: `.method` is `bayesian`, `.assumptions.n_variants` is `2`, and `.recommended_days` is `7`.
- **Method required.** Run `$VA run dur-nomethod -- duration --baseline-rate 0.04 --relative-mde 0.05 --daily-traffic 50000`. Exit `2`, and stderr says `Missing --method`.
- **Power, solve for MDE.** Run `$VA run pow -- power --method fixed --baseline-rate 0.08 --n-per-variant 10000`. Exit `0`. `.solved_for` is `relative_mde`, `.power` is `0.8`, and `.relative_mde` ≈ 0.139.
- **Power, solve for power.** Run `$VA run pow-mde -- power --method fixed --baseline-rate 0.08 --n-per-variant 10000 --relative-mde 0.1`. Exit `0`. `.solved_for` is `power`, and `.power` ≈ 0.53, which is below the 0.8 target.
- **Proof.** Keep `$EV/{dur,dur-csv,dur-xlsx,dur-nomethod,pow,pow-mde}.*`.

## Gotchas

- `power --method fixed` reports `.method` as `fixed_horizon` in its output.
- With more than two variants, `alpha_per_comparison` is split across comparisons, which raises `n_per_variant`. Compare like with like.
- Rounding: `recommended_days` rounds `estimated_days` up to whole weeks.
- `duration_inputs.csv` and `duration_inputs.xlsx` hold different scenarios, so their outputs are not comparable.
- A method named in the input file satisfies the `--method` requirement.
