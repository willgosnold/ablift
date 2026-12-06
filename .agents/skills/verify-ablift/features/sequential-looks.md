# Repeated looks with a state file

A user re-runs `ablift analyze` on cumulative totals as data arrives, and passes `--state` so ablift records every look. Under `sequential`, a crossed threshold stays significant on the running max e-value. Under `group-sequential`, each look is checked against an alpha-spending boundary up to a planned maximum sample. A look whose counts went down, whose settings changed, or that comes after the final look is rejected and not recorded.

## Sub-features

- `looks-sequential` records looks, and significance follows the running max e-value.
- `looks-reject-decrease` rejects a look whose counts went down (per-period data instead of cumulative).
- `looks-reject-settings` rejects a look whose settings changed (for example `--alpha`).
- `looks-group-sequential` gives an O'Brien-Fleming boundary per look, cumulative alpha spent, and a final look.
- `looks-gs-over` rejects a look after the planned maximum.
- `looks-gs-needs-state` requires `--state` for group-sequential.

## How to get to it (user POV)

- `ablift analyze <cumulative.csv> --method sequential --state <file>` once per look.
- `ablift analyze <cumulative.csv> --method group-sequential --max-n-total <N> --state <file>`, where `--max-n-total` is needed on the first look only.

## Driving it with verify-ablift

Preconditions:

- The baseline from the README holds.
- `$EX/sequential_looks/day1.csv`, `day2.csv` and `day3.csv` hold cumulative totals of 12000, 24000 and 36000 visitors per arm for `control` and `new_checkout`.
- `$EV/checkout.state.json` and `$EV/gs.state.json` don't exist yet in this run.

- **Three sequential looks.** Run `for d in 1 2 3; do $VA run look$d -- analyze "$EX/sequential_looks/day$d.csv" --method sequential --recommend --experiment-name checkout --state "$EV/checkout.state.json" --output "$EV/look$d.json"; done`. Each exit is `0`. `jq -c '{n:.analysis_settings.sequential_state.look_number,e:.comparisons[0].e_value,sig:.comparisons[0].significant,max:.analysis_settings.sequential_state.running_max_e_values,rec:.recommendation.action}' "$EV"/look{1,2,3}.json` gives:
  - look 1 is not significant and recommends `continue_collecting_data`.
  - look 2 crosses (`e_value` ≈ 47 > 20) and recommends `ship_new_checkout`.
  - look 3's own `e_value` falls to ≈ 10, but `significant` stays `true` and `running_max_e_values.new_checkout` stays ≈ 47.
- **State file.** `jq '.looks|length' "$EV/checkout.state.json"` prints `3`.
- **Reject decreasing counts.** Run `$VA run look-decrease -- analyze "$EX/sequential_looks/day2.csv" --method sequential --experiment-name checkout --state "$EV/checkout.state.json"`. Exit `1`. stderr says `visitors for control decreased from 36000 to 24000` and `Pass --force`. The state file still has 3 looks.
- **Reject changed settings.** Run `$VA run look-alpha -- analyze "$EX/sequential_looks/day3.csv" --method sequential --alpha 0.1 --experiment-name checkout --state "$EV/checkout.state.json"`. Exit `1`, and stderr says `alpha: 0.05 in the state file, 0.1 now`. The state file still has 3 looks.
- **Group-sequential looks.** Run `for d in 1 2 3; do $VA run gs$d -- analyze "$EX/sequential_looks/day$d.csv" --method group-sequential --max-n-total 72000 --experiment-name checkout-gs --state "$EV/gs.state.json" --output "$EV/gs$d.json"; done`. Each exit is `0`. `jq -c '.analysis_settings.group_sequential|{look_number,final_look,crit:.critical_values,spent:.alpha_spent,first:.first_crossing_look}' "$EV"/gs{1,2,3}.json` shows:
  - critical values fall across looks (≈ 3.71, 2.51, 1.99).
  - `alpha_spent` rises to exactly `0.05` at look 3.
  - `first_crossing_look.new_checkout` is `2` from look 2 onwards.
  - `final_look` is `true` only at look 3.
- **Over the maximum.** Run `$VA run gs4 -- analyze "$EX/sequential_looks/day3.csv" --method group-sequential --experiment-name checkout-gs --state "$EV/gs.state.json"`. Exit `1`, and stderr says `reached its planned maximum (max_n_total 72000) at look 3 and is over`.
- **Needs state.** Run `$VA run gs-nostate -- analyze "$EX/sequential_looks/day1.csv" --method group-sequential --max-n-total 72000`. Exit `2`, and stderr says `needs --state PATH`.
- **Proof.** Keep both state files, `look{1,2,3}.json`, `gs{1,2,3}.json`, and the `.cmd/.stderr/.exit` files of the rejected looks.

## Gotchas

- Each look's input must be cumulative. Feeding one day's counts triggers the decreasing-count rejection.
- Under `running_max`, a comparison can be `significant` with its own `e_value` below `e_threshold`, and with a `ci_low`/`ci_high` that contains 0. Read `sequential_state.running_intervals` for the interval that matches the verdict.
- A state file belongs to one experiment and one run. Reusing it across runs or recipes adds looks and changes every later result.
- `--force` records a rejected look anyway (flagged `state_mismatch`). Don't use it to make a recipe pass.
