---
name: verify-ablift
description: Drive the ablift CLI from this checkout the way a user does and capture proof (command, stdout, stderr, exit code, written files). Use to reproduce a bug, prove an analyze/duration/power/srm/did change works end to end, or check exit codes and error messages, beyond what pytest covers.
---

# Verify ablift

ablift is a short-lived CLI, so there is no server to run. Each drive is one `ablift` process started from a scratch directory, with this checkout's code, and its output is recorded as evidence. Everything goes through one helper:

```
.agents/skills/verify-ablift/scripts/verify-ablift
```

Run it from the repo root. Below, `VA` means that path.

## Launch

```bash
VA=.agents/skills/verify-ablift/scripts/verify-ablift
eval "$($VA launch)"
```

`launch` runs `uv sync` in this checkout, creates a fresh run under `${TMPDIR:-/tmp}/verify-ablift/<run id>/`, and exports three variables:

- `VERIFY_ABLIFT_RUN`: the run directory, which holds `work/` (the scratch cwd for every drive) and `evidence/`.
- `EV`: the evidence directory. Point every `--output`, `--report` and `--state` path here.
- `EX`: this checkout's `examples/`, the read-only fixture inputs.

It also records the checkout's commit in `$EV/_revision`, and product files with uncommitted changes in `$EV/_dirty`. Ready means `doctor` passes. Every run is isolated, so parallel runs never share a cwd, a state file or an output.

## Doctor

```bash
$VA doctor
```

This is read-only. It checks four things: `ablift` imports from this checkout's `ablift/` (not a globally installed copy), the version and commit, `ablift doctor --strict`, and that the scratch cwd has no `pyproject.toml`. Run it before the first drive, and again after any result that surprises you. Any `FAIL` line exits non-zero. Don't drive until it passes.

## Drive

```bash
$VA run LABEL -- <ablift args...>     # one ablift command
$VA sh  LABEL -- '<shell pipeline>'   # pipes and stdin; `ablift` is a function bound to this checkout, $REPO is its root
```

- `LABEL` names the evidence files, so make it unique within the run: `[A-Za-z0-9._-]+`.
- The helper returns 0 even when ablift fails. Read `$EV/LABEL.exit` and assert on it.
- Use absolute paths for inputs (`"$EX/checkout_test.csv"`) and outputs (`"$EV/name.json"`). Relative paths resolve against the scratch cwd.
- Always pass `--method`. The analyze default (`bayesian`) is being removed, and `duration` and `power` exit 2 without it.
- `jq` is installed. Assert on JSON fields, not on printed text.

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
- For a bug fix, run the same command on `main` (a separate worktree) and on the branch, and show both outputs.
- Quote `$EV` paths and the key JSON fields in your report. Name `$EV/_revision`, and mention a dirty tree if `$EV/_dirty` is non-empty.

## Cleanup

```bash
$VA cleanup
```

This removes `$VERIFY_ABLIFT_RUN/work` only. Evidence stays at `$EV` for the user to inspect. Nothing runs in the background, so there are no processes to kill. To discard a failed attempt, run cleanup and then launch a fresh run. Never reuse one run's `--state` files in another.
