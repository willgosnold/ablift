# Check for sample ratio mismatch

`ablift srm` checks whether visitor counts per arm match the expected traffic split, without a full analysis. It reports `passed`, the p-value, observed and expected counts, and a plain reason, against an SRM threshold of p < 0.001.

## Sub-features

- `srm-pass` gives `passed: true` for counts close to an equal split.
- `srm-fail` gives `passed: false` for a mismatch, from plain counts or `name=count` pairs.
- `srm-split` checks against custom split weights.
- `srm-stdin` reads `visitors` from JSON on stdin.

## How to get to it (user POV)

- `ablift srm --visitors 50000,48500`, or `name=count` pairs.
- `ablift srm --visitors ... --expected-split 90,10`.
- `echo '{"visitors": [...]}' | ablift srm --input -`.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds.

- **Pass.** Run `$VA run srm-ok -- srm --visitors 50000,49800`. Exit `0`. `.passed` is `true`, `.p_value` ≈ 0.53, and `.expected` is `[49900, 49900]`.
- **Fail.** Run `$VA run srm-bad -- srm --visitors 50000,48500`. Exit `0`. `.passed` is `false`, `.p_value` ≈ 1.8e-06, and `.reason` starts with `Potential sample ratio mismatch`.
- **Named pairs.** Run `$VA run srm-named -- srm --visitors control=50000,treatment=48500`. Exit `0`, and the output matches **Fail** field for field.
- **Custom split.** Run `$VA run srm-split -- srm --visitors 90400,9600 --expected-split 90,10`. Exit `0`. `.expected_proportions` is `[0.9, 0.1]`, `.expected` is `[90000, 10000]`, and `.passed` is `false` (p ≈ 2.5e-05).
- **Stdin.** Run `$VA sh srm-stdin -- 'echo "{\"visitors\": [50000, 48500]}" | ablift srm --input -'`. Exit `0`, and the output matches **Fail** field for field.
- **Proof.** Keep `$EV/srm-*.*`.

## Gotchas

- A detected mismatch still exits `0`. Assert on `.passed`, not the exit code.
- The `--help` example `--visitors 90400,9600 --expected-split 90,10` fails the check. 400 extra visitors out of 100k is significant at this size. Don't use it as a passing case.
