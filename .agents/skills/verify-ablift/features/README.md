# ablift verification map

This directory is the maintained source for verifying ablift's user-facing behaviour. Read this index before you drive the CLI, then use the matching feature file as the recipe.

## Baseline preconditions

- Run from the repo root. `eval "$(.agents/skills/verify-ablift/scripts/verify-ablift launch)"` has run, and `$VA doctor` passes, where `VA=.agents/skills/verify-ablift/scripts/verify-ablift`.
- `$EV` (evidence), `$EX` (this checkout's `examples/`), `$FX` (the run's synthetic fixtures) and `$VERIFY_ABLIFT_RUN` are exported.
- Every drive runs through `$VA run` or `$VA sh`, so its cwd is the run's scratch `work/` directory and the repo's `[tool.ablift]` defaults never apply.

## Driving conventions

- Pass `--method` on every `analyze`, `duration` and `power` call.
- Inputs come from `$EX`, or from `$FX` when the repo ships no example for the feature. Outputs, reports and state files go to `$EV`. Use absolute paths.
- Labels are unique within a run, and the helper refuses a reused one. To repeat a recipe, launch a new run. A recipe that writes a `--state` file uses a state path that no earlier drive in this run has used.
- Assert with `jq` on the JSON fields named in the recipe, and on `$EV/LABEL.exit`. The helper returns 0 whenever the drive ran, whatever ablift's exit code.
- Single-quote the command given to `$VA sh`. Inside it, `$REPO` is the checkout root.
- Treat every command as literal.

## Proof and skip reporting

- CLI proof includes `LABEL.cmd`, `LABEL.stdout`, `LABEL.stderr` and `LABEL.exit`.
- When `--output` is given, prove the written file and that stdout is empty.
- A mutation (a `--state` look) is proved by reading the state file back after the look, and after a rejected look.
- Record the feature ID and the entry point (file argument, `--input`, stdin, flags) with each piece of evidence.
- Don't report an entry point as verified through a different one. If you skipped one, say so.
- Floating-point outputs can change in the last digits between platforms. Assert on signs, significance, thresholds and ordering, or round.

## Feature entry contract

Each feature file starts with an H1 and one paragraph describing the user-visible behaviour, then exactly four H2s in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with verify-ablift` (starting with `Preconditions:`, then labelled bullets that pair a user action with an exact command and an observable result), and `Gotchas`. Keep implementation details out of the map.

## Upkeep

- The map is wrong as soon as the CLI changes and nobody updates it. When you change a feature, re-run its recipes and correct its file in the same PR.
- For a full pass, run `/maintain-verification-skill` (`$maintain-verification-skill` in Codex). The skill is vendored beside this one, in `.agents/skills/maintain-verification-skill/`. It reads each feature from source, drives every feature live, and opens at most one PR of proven corrections to this directory.
- When a recipe fails, work out which side is wrong before you edit. A wrong description is fixed here. A helper that cannot drive working behaviour is fixed in `scripts/verify-ablift`. Behaviour that is broken in ablift is reported, and the recipe keeps describing the intended result.

## Features

- [Analyze an experiment](./analyze.md): `ablift analyze` under bayesian, sequential and fixed, from CSV, XLSX and JSON files, stdin and wide exports, with reports, opt-in recommendations, the SRM gate and input errors.
- [Repeated looks with a state file](./sequential-looks.md): `--state` for sequential (mSPRT) and group-sequential tests, including rejected and final looks.
- [Plan a test](./planning.md): `ablift duration` and `ablift power`.
- [Row-level and cluster input](./row-level.md): one row per unit for conversion, revenue and quantile metrics, unit checks, and one row per cluster as a ratio.
- [CUPED variance reduction](./cuped.md): a pre-experiment covariate from rows, `--columns` or aggregated JSON, under each method, with cross-fitting and the balance check.
- [Data-quality checks and gates](./data-quality.md): `--validate-only`, `--aa` and `--aa-resamples`, and which flags replace an opted-in recommendation.
- [Check for sample ratio mismatch](./srm.md): standalone `ablift srm` from flags and stdin, with custom splits.
- [Geo and switchback tests](./did.md): `ablift did` difference-in-differences, a validate-only pre-flight and a report.

Not yet mapped: `ablift schema`, `ablift doctor` and `ablift example-input` as features of their own, stratified analysis (and its `stratum_srm_detected` gate), guardrails beyond the one JSON example, secondary metrics, row-level XLSX, `--winsorize` and `--bootstrap-samples`, multivariate CUPED, `--cuped-missing`, CUPED with `--state`, `--correction`, `--expected-split` on `analyze`, and `--force` on a state file. Add a feature file, or a bullet in an existing one, when you first prove one of these.
