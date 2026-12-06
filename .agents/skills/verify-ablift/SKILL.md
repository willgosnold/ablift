---
name: verify-ablift
description: Drive the ablift CLI from this checkout the way a user does and capture proof (command, stdout, stderr, exit code, written files). Use to reproduce a bug, prove an analyze/duration/power/srm/did change works end to end, or check exit codes and error messages, beyond what pytest covers.
---

# Verify ablift

ablift is a short-lived CLI, so there is no server to run. Each drive is one `ablift` process started from a scratch directory, with a checkout's code, and its output is recorded as evidence. Everything goes through one helper:

```
.agents/skills/verify-ablift/scripts/verify-ablift
```

Run it from the repo root. Below, `VA` means that path. It needs `uv`, `git` and `jq`.

## Launch

```bash
VA=.agents/skills/verify-ablift/scripts/verify-ablift
eval "$($VA launch)"
```

`launch` runs `uv sync` in this checkout, creates a new run under `${TMPDIR:-/tmp}/verify-ablift/<run id>/`, and exports four variables:

- `VERIFY_ABLIFT_RUN`: the run directory, which holds `work/` (the scratch cwd for every drive), `evidence/` and `fixtures/`.
- `EV`: the evidence directory. Point every `--output`, `--report` and `--state` path here.
- `EX`: the checkout's `examples/`, the read-only inputs the repo ships.
- `FX`: synthetic inputs that `examples/` lacks, written by `launch` and identical in every run:
  - `rows.csv`: one row per user (4000 users, two arms) with an outcome that has a treatment effect, pre-period columns that have none, and a covariate that is imbalanced between arms.
  - `rows_repeated_users.csv`: the same rows plus users repeated within an arm and across arms.
  - `rows_aggregated.json`: the per-arm sums of `rows.csv`, as aggregated CUPED input.

It also records the checkout's path in `$EV/_repo`, its commit in `$EV/_revision`, and product files with uncommitted changes in `$EV/_dirty`. Ready means `doctor` passes. Every launch makes a new, isolated run, so parallel runs never share a cwd, a state file or an output.

To drive another checkout, such as a worktree of `main` for a before-and-after comparison, pass its path: `eval "$($VA launch /path/to/other/checkout)"`. Every later command in that run drives that checkout. The `eval` replaces the exported variables, so save `$EV` from the first run before you launch a second.

## Doctor

```bash
$VA doctor
```

It checks that `ablift` imports from the run's checkout (not a globally installed copy), the version and commit, `ablift doctor --strict`, that `jq` is on `PATH`, and that the scratch cwd has no `pyproject.toml`. It changes nothing in the run. Run it before the first drive, and again after any result that surprises you. Any `FAIL` line exits non-zero. Don't drive until it passes.

## Drive

```bash
$VA run LABEL -- <ablift args...>     # one ablift command
$VA sh  LABEL -- '<shell pipeline>'   # pipes and stdin; `ablift` is a function bound to the run's checkout, $REPO is its root
```

- `LABEL` names the evidence files and can be used once per run. A reused label is refused, so evidence is never overwritten.
- The helper returns 0 even when ablift fails. Read `$EV/LABEL.exit` and assert on it.
- Use absolute paths for inputs (`"$EX/checkout_test.csv"`) and outputs (`"$EV/name.json"`). Relative paths resolve against the scratch cwd, which cleanup deletes.
- `$VA sh` runs your command in a new shell, so single-quote it. `$REPO` is always set there. `$EX`, `$EV` and `$FX` are set only because `launch`'s `eval` exported them.
- Always pass `--method`. Without it `analyze` falls back to `bayesian` with a deprecation warning on stderr, and `duration` and `power` exit 2.
- Assert on JSON fields with `jq`, not on printed text. `jq` prints `null` for a field that does not exist, so check a field's name against the output before you assert on it.

Examples:

```bash
$VA run seq -- analyze "$EX/checkout_test.csv" --method sequential
jq '.comparisons[0] | {treatment, absolute_lift, ci_low, ci_high, e_value, significant}' "$EV/seq.stdout"
$VA sh stdin -- 'ablift example-input | ablift analyze - --method fixed'
```

Exit codes: `0` success, `1` analysis or input error (one `Error: ...` on stderr, never a traceback), `2` usage error (a bad flag or a missing required option).

The feature map in [`features/README.md`](features/README.md) has a recipe per user-facing feature. Start there, and cover every entry point the map lists for the feature you are proving.

## Evidence

Each drive writes `LABEL.cmd`, `LABEL.stdout`, `LABEL.stderr` and `LABEL.exit` to `$EV`, plus whatever `--output`, `--report` or `--state` files you pointed there. Proof standards:

- Drive the real CLI with user-shaped input: a file, stdin or flags. Don't call `ablift.engine` from Python. That is what pytest is for.
- Prove the action and the result: the command, its exit code and the fields that changed. A green exit alone proves nothing.
- Check the side effects too: the file `--output` wrote (stdout is then empty), the `--report` Markdown, and the `--state` file's `looks` after each look, including that a rejected look added nothing.
- For a bug fix, show the same command failing before and passing after: one run launched on a checkout of the base commit, one on the branch.
- Quote `$EV` paths and the key JSON fields in your report. Name `$EV/_revision`, and mention uncommitted changes if `$EV/_dirty` is non-empty.

## Cleanup

```bash
$VA cleanup
```

This removes `$VERIFY_ABLIFT_RUN/work` only. Evidence stays at `$EV` for the user to inspect, and the fixtures stay beside it so a drive can be reproduced. Nothing runs in the background, so there are no processes to kill. A cleaned-up run can't be driven again. To retry after a failed attempt, run cleanup and then `eval "$($VA launch)"` for a fresh run. Never reuse one run's `--state` files in another.
