"""Metric comparisons, guardrails, secondary metrics, A/A checks, and recommendations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

from .bayesian import _draw_bayesian_samples, _summarize_bayesian_draws
from .comparison import _control_mean_is_zero, _relative, _unadjusted_control_mean
from .frequentist import DefaultTau, _frequentist_comparisons
from .models import (
    AnalysisInput,
    AnalysisResult,
    BayesianArmSummary,
    ComparisonResult,
    GuardrailInput,
    GuardrailResult,
    Recommendation,
    SecondaryMetricResult,
    SrmResult,
    VariantInput,
)
from .parsing import (
    _has_cuped,
    _resolve_submetric_variants,
    _split_arms,
    _unit_risk_flags,
)
from .stats import CupedArm, default_guardrail_sequential_tau, default_sequential_tau

if TYPE_CHECKING:
    from .state import TauPins


def _is_bayesian_aa_flagged(comp: ComparisonResult, alpha: float) -> bool:
    if comp.probability_beats_control is None:
        return False
    # Exact zero-difference zero-width intervals (e.g. identical zero-variance arms where
    # P(treatment > control) == 0.0) represent exact null equality, not an A/A failure.
    if comp.absolute_lift == 0.0 and comp.ci_low == 0.0 and comp.ci_high == 0.0:
        return False
    half_alpha = alpha / 2.0
    return (
        comp.probability_beats_control >= 1.0 - half_alpha
        or comp.probability_beats_control <= half_alpha
    )


def evaluate_aa_check(result: AnalysisResult, inp: AnalysisInput) -> dict[str, Any]:
    """Evaluate A/A pre-period validation checks on a completed analysis result."""
    srm_passed = bool(result.srm.passed)
    cuped = result.analysis_settings.input_interpretation.get("cuped")
    covariate_balanced: bool | None = (
        not bool(cuped.get("covariate_imbalanced")) if isinstance(cuped, dict) else None
    )
    if inp.method in {"fixed", "sequential"}:
        flagged_variants = [c.treatment for c in result.comparisons if c.significant]
    else:
        flagged_variants = [
            c.treatment for c in result.comparisons if _is_bayesian_aa_flagged(c, inp.alpha)
        ]
    null_preserved = len(flagged_variants) == 0
    passed = srm_passed and null_preserved and (covariate_balanced is not False)
    if passed:
        if covariate_balanced is True:
            reason = (
                "A/A validation passed: no SRM, pre-experiment covariate is balanced, and no "
                "variant showed a false-positive difference from control."
            )
        else:
            reason = (
                "A/A validation passed: no SRM and no variant showed a false-positive difference "
                "from control."
            )
    else:
        failures: list[str] = []
        if not srm_passed:
            failures.append(f"SRM detected (p={result.srm.p_value:.6g})")
        if covariate_balanced is False:
            failures.append("CUPED pre-experiment covariate imbalance detected")
        if not null_preserved:
            failures.append(
                f"false-positive difference detected for variant(s): {', '.join(flagged_variants)}"
            )
        reason = f"A/A validation failed: {'; '.join(failures)}."
    return {
        "srm_passed": srm_passed,
        "covariate_balanced": covariate_balanced,
        "flagged_variants": flagged_variants,
        "null_preserved": null_preserved,
        "passed": passed,
        "reason": reason,
    }


def _run_metric_comparisons(
    inp: AnalysisInput,
    control: VariantInput,
    treatments: list[VariantInput],
    *,
    cuped_arms: dict[str, CupedArm] | None = None,
    sequential_taus: TauPins | None = None,
    default_tau: DefaultTau = default_sequential_tau,
) -> tuple[list[ComparisonResult], list[BayesianArmSummary] | None]:
    if inp.method == "bayesian":
        rates, draws, control_denom_draws = _draw_bayesian_samples(
            inp, [control, *treatments], cuped_arms=cuped_arms
        )
        return _summarize_bayesian_draws(
            inp.variants,
            control,
            treatments,
            inp.primary_metric,
            rates,
            draws,
            control_denom_draws=control_denom_draws,
            rope=inp.rope,
        )
    return (
        _frequentist_comparisons(
            inp,
            control,
            treatments,
            cuped_arms=cuped_arms,
            sequential_taus=sequential_taus,
            default_tau=default_tau,
        ),
        None,
    )


def _submetric_analysis_input(
    inp: AnalysisInput,
    *,
    name: str,
    metric: str,
    variants: list[VariantInput],
    sequential_tau: float | None,
    correction: str | None = None,
    alpha: float | None = None,
) -> AnalysisInput:
    return AnalysisInput(
        experiment_name=f"{inp.experiment_name}:{name}",
        method=inp.method,
        variants=variants,
        primary_metric=metric,
        alpha=inp.alpha if alpha is None else alpha,
        # A sub-metric has its own scale and unit: its own tau or its own default, never the
        # primary metric's. Likewise primary priors and ROPE never leak into sub-metrics.
        sequential_tau=sequential_tau,
        correction=correction if correction is not None else inp.correction,
        decision_policy=inp.decision_policy,
        random_seed=inp.random_seed,
        samples=inp.samples,
        priors=None,
        rope=None,
    )


def expected_loss_cutoff(inp: AnalysisInput, control: VariantInput) -> float | None:
    """Absolute expected-loss cutoff for the Bayesian ship rule.

    ``max_relative_expected_loss`` scales with ``|unadjusted control value|`` (the same
    baseline ``relative_lift`` uses), so the cutoff is in metric units and the decision does
    not depend on them. Returns ``None`` when that baseline is 0 up to rounding: a loss
    relative to 0 is undefined, so no treatment can meet it.
    """
    thresholds = inp.decision_policy.thresholds
    assert thresholds is not None
    if thresholds.max_relative_expected_loss is None:
        assert thresholds.max_expected_loss is not None
        return float(thresholds.max_expected_loss)
    if _control_mean_is_zero(control, inp.primary_metric):
        return None
    baseline = abs(_unadjusted_control_mean(control, inp.primary_metric))
    return float(thresholds.max_relative_expected_loss) * baseline


def _relative_change(control: float, treatment: float) -> float | None:
    return _relative(treatment - control, control)


def _regression_margin(max_relative_change: float, control: float) -> float:
    """Absolute regression margin for a relative limit. A relative limit on a control of 0
    allows no change at all, so the margin is 0 then (any regression counts)."""
    return max_relative_change * abs(control)


def _zero_control_note(control: float, max_relative_change: float) -> str:
    """Note for a guardrail reason when a control of 0 turns a non-zero relative limit into
    a margin of 0. A limit of 0 already allows no regression, so it gets no note."""
    if control == 0 and max_relative_change != 0:
        return "control is 0, so a relative limit allows no regression"
    return ""


def guardrail_test_level(alpha: float) -> float:
    """One-sided level of every statistical guardrail's tests (issue #173).

    Each arm's guardrail is tested on its own at ``alpha`` in each direction, with no
    correction across arms, whatever the method. It is capped at 0.5, where the one-sided
    bound reaches the point estimate, so a larger ``alpha`` cannot make the harm and the
    non-inferiority tests both pass.
    """
    return min(alpha, 0.5)


def _guardrail_reason(
    test: str, limit: str, regressed: bool, safe: bool, harm_detail: str, safe_detail: str
) -> str:
    if regressed:
        return f"Statistically significant regression beyond {limit} ({harm_detail})"
    if test == "harm":
        return f"No statistically significant regression beyond {limit} ({harm_detail})"
    if safe:
        return f"Non-inferior within {limit} ({safe_detail})"
    return (
        f"Inconclusive: no statistically significant regression beyond {limit}, but "
        f"non-inferiority is not shown ({safe_detail})"
    )


def _evaluate_statistical_guardrail(
    inp: AnalysisInput, item: GuardrailInput, direction: str
) -> list[GuardrailResult]:
    assert item.variants is not None and item.metric is not None
    ordered, control, treatments = _resolve_submetric_variants(
        inp.variants, item.variants, item.metric, f"Guardrail {item.name!r}"
    )
    test = item.test or "harm"
    level = guardrail_test_level(inp.alpha)
    # Every method tests each arm at one-sided ``level``, uncorrected across arms (issue #173).
    # Fixed and sequential runs get there through the two-sided interval at 2 * level: its
    # bounds are the one-sided bounds, the harm test reads one and the non-inferiority test
    # the other.
    sub_inp = _submetric_analysis_input(
        inp,
        name=item.name,
        metric=item.metric,
        variants=ordered,
        sequential_tau=item.sequential_tau,
        correction="none",
        alpha=2.0 * level,
    )
    limit = f"{item.max_relative_change * 100:.2f}%"
    control_is_zero = _control_mean_is_zero(control, item.metric)

    verdicts: list[tuple[ComparisonResult, bool, bool, str]] = []
    if inp.method == "bayesian":
        rates, draws, _ = _draw_bayesian_samples(sub_inp, [control, *treatments])
        comparisons, _ = _summarize_bayesian_draws(
            ordered, control, treatments, item.metric, rates, draws
        )
        effective_control = 0.0 if control_is_zero else rates[0]
        margin = _regression_margin(item.max_relative_change, effective_control)
        note = _zero_control_note(effective_control, item.max_relative_change)
        note = f"; {note}" if note else ""
        for comp, t_draws in zip(comparisons, draws[1:], strict=True):
            diff = t_draws - draws[0]
            prob = float(np.mean(diff > margin if direction == "decrease" else diff < -margin))
            regressed = prob >= 1.0 - level
            safe = not regressed and prob <= level
            shown = f"P(regressed > {limit})={prob:.3f}"
            harm_detail = f"{shown} {'>=' if regressed else '<'} {1.0 - level:.3f}{note}"
            safe_detail = f"{shown} {'<=' if safe else '>'} {level:.3f}{note}"
            if test == "harm":
                # The wording of the reasons from before the non-inferiority test.
                reason = (
                    f"Statistically significant regression detected ({harm_detail})"
                    if regressed
                    else f"No statistically significant regression ({harm_detail})"
                )
            else:
                reason = _guardrail_reason(test, limit, regressed, safe, harm_detail, safe_detail)
            verdicts.append((comp, regressed, safe, reason))
    else:
        comparisons, _ = _run_metric_comparisons(
            sub_inp, control, treatments, default_tau=default_guardrail_sequential_tau
        )
        for comp in comparisons:
            effective_control = 0.0 if control_is_zero else comp.control_rate
            margin = _regression_margin(item.max_relative_change, effective_control)
            # (bound, name, op, cut): the bound shows harm, or rules it out, when it lies
            # beyond the cut in the direction of op.
            if direction == "decrease":
                harm_side = (comp.ci_low, "lower", ">", margin)
                safe_side = (comp.ci_high, "upper", "<", margin)
            else:
                harm_side = (comp.ci_high, "upper", "<", -margin)
                safe_side = (comp.ci_low, "lower", ">", -margin)
            safe, safe_detail = _interval_beyond(*safe_side)
            # Branch on the effective margin, not the configured limit: a control of 0 makes
            # every relative limit a margin of 0, and the significance test and the interval
            # bound can disagree at 0 (Fisher's exact p vs the Newcombe interval).
            if margin == 0.0:
                lift = comp.absolute_lift
                regressed = bool(comp.significant) and (
                    lift > 0 if direction == "decrease" else lift < 0
                )
                p_display = f"{comp.p_value:.6g}" if comp.p_value is not None else "n/a"
                harm_detail = f"p={p_display}"
            else:
                # The p-value tests a zero difference, not the margin, so show the interval
                # bound that decided instead.
                regressed, harm_detail = _interval_beyond(*harm_side)
            safe = safe and not regressed
            if note := _zero_control_note(effective_control, item.max_relative_change):
                harm_detail += f"; {note}"
                safe_detail += f"; {note}"
            reason = _guardrail_reason(test, limit, regressed, safe, harm_detail, safe_detail)
            verdicts.append((comp, regressed, safe, reason))

    return [
        GuardrailResult(
            name=item.name,
            direction=direction,
            control=comp.control_rate,
            treatment=comp.treatment_rate,
            relative_change=comp.relative_lift,
            max_relative_change=item.max_relative_change,
            passed=not regressed if test == "harm" else safe,
            reason=reason,
            variant=comp.treatment,
            mode="statistical",
            comparison=comp,
            test=test,
            outcome="regressed" if regressed else "non_inferior" if safe else "inconclusive",
        )
        for comp, regressed, safe, reason in verdicts
    ]


def _interval_beyond(bound: float | None, name: str, op: str, cut: float) -> tuple[bool, str]:
    """Whether an interval bound lies strictly beyond ``cut`` in the direction of ``op``,
    and the detail a guardrail reason quotes for it."""
    if bound is None:
        return False, "no interval"
    beyond = bound > cut if op == ">" else bound < cut
    shown = op if beyond else {">": "<=", "<": ">="}[op]
    return beyond, f"interval {name} bound {bound:.6g} {shown} {cut:.6g}"


def evaluate_guardrails(inp: AnalysisInput) -> list[GuardrailResult]:
    results: list[GuardrailResult] = []
    for item in inp.guardrails:
        direction = item.direction.lower().strip()
        if direction not in {"increase", "decrease"}:
            raise ValueError(
                f"guardrail direction must be 'increase' or 'decrease' for {item.name}."
            )
        if item.variants is not None:
            results.extend(_evaluate_statistical_guardrail(inp, item, direction))
            continue

        assert item.control is not None and item.treatment is not None
        relative_change = _relative_change(item.control, item.treatment)
        if relative_change is None:
            # Control is 0: any move in the bad direction is unbounded in relative terms.
            change = item.treatment - item.control
            passed = change <= 0 if direction == "decrease" else change >= 0
        elif direction == "decrease":
            passed = relative_change <= item.max_relative_change
        else:
            passed = relative_change >= -item.max_relative_change
        if direction == "decrease":
            reason = (
                "Within allowed increase" if passed else "Guardrail worsened above allowed increase"
            )
        else:
            reason = (
                "Within allowed decrease" if passed else "Guardrail dropped below allowed decrease"
            )
        if note := _zero_control_note(item.control, item.max_relative_change):
            reason += f" ({note})"
        results.append(
            GuardrailResult(
                name=item.name,
                direction=direction,
                control=item.control,
                treatment=item.treatment,
                relative_change=relative_change,
                max_relative_change=item.max_relative_change,
                passed=passed,
                reason=reason,
            )
        )
    return results


def evaluate_secondary_metrics(inp: AnalysisInput) -> list[SecondaryMetricResult]:
    results: list[SecondaryMetricResult] = []
    for sec in inp.secondary_metrics:
        ordered, control, treatments = _resolve_submetric_variants(
            inp.variants, sec.variants, sec.metric, f"Secondary metric {sec.name!r}"
        )
        sub_inp = _submetric_analysis_input(
            inp,
            name=sec.name,
            metric=sec.metric,
            variants=ordered,
            sequential_tau=sec.sequential_tau,
        )
        comparisons, bayesian_arms = _run_metric_comparisons(sub_inp, control, treatments)
        results.append(SecondaryMetricResult(sec.name, sec.metric, comparisons, bayesian_arms))
    return results


def guardrail_is_inconclusive(g: GuardrailResult) -> bool:
    """A non-inferiority guardrail that neither showed a regression nor ruled one out: it
    holds its variant's ship decision rather than blocking the variant (issue #172)."""
    return g.variant is not None and not g.passed and g.outcome == "inconclusive"


def _hold_inconclusive_winner(
    inp: AnalysisInput, rec: Recommendation | None, guardrails: list[GuardrailResult] | None
) -> Recommendation | None:
    """Turn ``ship_<v>`` into a hold when a non-inferiority guardrail on ``v`` is inconclusive.

    More data can still settle the guardrail, so sequential and Bayesian runs keep collecting.
    A fixed-horizon run has had its one look, so it keeps the control.
    """
    if rec is None or guardrails is None or not rec.action.startswith("ship_"):
        return rec
    winner = rec.action.removeprefix("ship_")
    pending = [g.name for g in guardrails if g.variant == winner and guardrail_is_inconclusive(g)]
    if not pending:
        return rec
    fixed = inp.method == "fixed"
    names = ", ".join(pending)
    return Recommendation(
        action="do_not_ship" if fixed else "continue_collecting_data",
        rationale=(
            f"{rec.rationale} Not shipped: the non-inferiority guardrail(s) {names} on "
            f"{winner} are inconclusive."
        ),
        decision_confidence=rec.decision_confidence,
        next_best_action=(
            "Keep the control, and plan a new fixed-horizon run powered for the guardrail "
            "margin before shipping."
            if fixed
            else "Collect more data until the non-inferiority guardrail(s) pass or fail."
        ),
        risk_flags=[*rec.risk_flags, "guardrail_inconclusive"],
    )


def recommend(
    inp: AnalysisInput,
    comparisons: list[ComparisonResult],
    guardrails_passed: bool,
    srm: SrmResult,
    *,
    guardrails: list[GuardrailResult] | None = None,
    decision_e_values: dict[str, float] | None = None,
) -> Recommendation | None:
    """``decision_e_values``: the e-values the sequential verdicts were decided on, when they
    are not each comparison's own (the running maxima of a ``--state`` history)."""
    rec = _recommend(
        inp,
        comparisons,
        guardrails_passed,
        srm,
        guardrails=guardrails,
        decision_e_values=decision_e_values,
    )
    return _hold_inconclusive_winner(inp, rec, guardrails)


def _recommend(
    inp: AnalysisInput,
    comparisons: list[ComparisonResult],
    guardrails_passed: bool,
    srm: SrmResult,
    *,
    guardrails: list[GuardrailResult] | None = None,
    decision_e_values: dict[str, float] | None = None,
) -> Recommendation | None:
    if not inp.decision_policy.enabled:
        return None
    if inp.method == "bayesian" and inp.decision_policy.thresholds is None:
        return None

    if not srm.passed:
        return Recommendation(
            action="investigate_data_quality",
            rationale="SRM check failed; assignment or tracking may be biased.",
            decision_confidence=float(1.0 - srm.p_value),
            next_best_action="Audit randomization, traffic filters, and event logging before shipping.",
            risk_flags=["srm_detected"] + ([] if guardrails_passed else ["guardrail_failure"]),
        )
    unit_flags = _unit_risk_flags(inp.input_interpretation)
    if unit_flags:
        return Recommendation(
            action="investigate_data_quality",
            rationale=(
                "Units repeat within an arm or appear in more than one arm, so rows are not "
                "independent units assigned to one arm."
            ),
            decision_confidence=1.0,
            next_best_action=(
                "Deduplicate exposures and drop or audit units seen in both arms before shipping."
            ),
            risk_flags=unit_flags + ([] if guardrails_passed else ["guardrail_failure"]),
        )

    if guardrails is None:
        global_guardrail_failed = not guardrails_passed
        blocked_variants: set[str] = set()
    else:
        global_guardrail_failed = any(g.variant is None and not g.passed for g in guardrails)
        blocked_variants = {
            g.variant
            for g in guardrails
            if g.variant is not None and not g.passed and not guardrail_is_inconclusive(g)
        }
        if (
            not guardrails_passed
            and not global_guardrail_failed
            and not blocked_variants
            and not any(guardrail_is_inconclusive(g) for g in guardrails)
        ):
            global_guardrail_failed = True

    if global_guardrail_failed:
        return Recommendation(
            action="do_not_ship",
            rationale="One or more guardrails failed. Keep test running or roll back.",
            # Legacy threshold guardrails are deterministic rules, not statistical tests.
            decision_confidence=1.0,
            next_best_action="Fix guardrail regressions or reduce impact before re-testing.",
            risk_flags=["guardrail_failure"],
        )

    eligible = [c for c in comparisons if c.treatment not in blocked_variants]
    excluded = [c.treatment for c in comparisons if c.treatment in blocked_variants]

    if not eligible:
        return Recommendation(
            action="do_not_ship",
            rationale=(
                f"All treatments failed guardrails ({', '.join(excluded)}). "
                "Keep test running or roll back."
            ),
            decision_confidence=1.0,
            next_best_action="Fix guardrail regressions or reduce impact before re-testing.",
            risk_flags=["guardrail_failure"],
        )

    excluded_note = (
        f" Excluded due to guardrail failure: {', '.join(excluded)}." if excluded else ""
    )

    if inp.method == "bayesian":
        assert inp.decision_policy.thresholds is not None
        prob_threshold = inp.decision_policy.thresholds.bayes_prob_beats_control
        control_arm, treatment_arms = _split_arms(inp.variants)
        loss_threshold = expected_loss_cutoff(inp, control_arm)
        arpu_no_cuped = inp.primary_metric == "arpu" and not _has_cuped(inp.variants)
        single_visitor_treatments = {
            t.name for t in treatment_arms if arpu_no_cuped and t.visitors < 2
        }
        if arpu_no_cuped and control_arm.visitors < 2:
            leading_prob = max(
                (
                    c.probability_beats_control
                    for c in eligible
                    if c.probability_beats_control is not None
                ),
                default=0.5,
            )
            risk_flags = ["some_variants_guardrail_failure"] if excluded else []
            return Recommendation(
                action="continue_collecting_data",
                rationale=(
                    "Control arm has fewer than 2 visitors, so ARPU variance cannot be "
                    f"estimated for a ship decision.{excluded_note}"
                ),
                decision_confidence=float(leading_prob),
                next_best_action="Collect at least 2 visitors per arm before making a decision.",
                risk_flags=[*risk_flags, "insufficient_arpu_variance"],
            )

        qualifying_winners = [
            c
            for c in eligible
            if c.treatment not in single_visitor_treatments
            and c.probability_beats_control is not None
            and c.expected_loss is not None
            and c.probability_beats_control > 0.5
            and c.probability_beats_control >= prob_threshold
            and loss_threshold is not None
            and c.expected_loss <= loss_threshold
        ]
        if qualifying_winners:
            winner = min(
                qualifying_winners,
                key=lambda x: (
                    x.multi_arm_expected_loss
                    if x.multi_arm_expected_loss is not None
                    else (x.expected_loss if x.expected_loss is not None else float("inf")),
                    -(x.probability_beats_control or 0.0),
                    -x.absolute_lift,
                ),
            )
            multi_arm_detail = (
                f", P(best)={winner.probability_best:.3f}, "
                f"multi_arm_expected_loss={winner.multi_arm_expected_loss:.6f}"
                if len(comparisons) > 1
                and winner.probability_best is not None
                and winner.multi_arm_expected_loss is not None
                else ""
            )
            return Recommendation(
                action=f"ship_{winner.treatment}",
                rationale=(
                    f"{winner.treatment} passes Bayesian thresholds "
                    f"(P(win)={winner.probability_beats_control:.3f}, "
                    f"expected_loss={winner.expected_loss:.6f}{multi_arm_detail}).{excluded_note}"
                ),
                decision_confidence=float(winner.probability_beats_control or 0.0),
                next_best_action="Roll out gradually and monitor guardrails.",
                risk_flags=["other_variant_guardrail_failure"] if excluded else [],
            )

        qualifying_losers = [
            c
            for c in eligible
            if c.treatment not in single_visitor_treatments
            and c.probability_beats_control is not None
            and c.expected_loss is not None
            and c.probability_beats_control < 0.5
            and c.probability_beats_control <= (1.0 - prob_threshold)
            and c.expected_loss > 0
        ]
        if qualifying_losers and len(qualifying_losers) == len(eligible):
            if len(qualifying_losers) == 1:
                loser = qualifying_losers[0]
                rationale = (
                    f"{loser.treatment} is unlikely to beat control "
                    f"(P(win)={loser.probability_beats_control:.3f}, "
                    f"expected_loss={loser.expected_loss:.6f}).{excluded_note}"
                )
            else:
                worst = min(
                    qualifying_losers,
                    key=lambda x: (
                        x.probability_beats_control
                        if x.probability_beats_control is not None
                        else 1.0,
                        -(x.expected_loss or 0.0),
                    ),
                )
                rationale = (
                    f"Every treatment is unlikely to beat control "
                    f"(worst: {worst.treatment}, "
                    f"P(win)={worst.probability_beats_control:.3f}, "
                    f"expected_loss={worst.expected_loss:.6f}).{excluded_note}"
                )
            max_p_win = max(c.probability_beats_control or 0.0 for c in qualifying_losers)
            return Recommendation(
                action="do_not_ship",
                rationale=rationale,
                decision_confidence=float(1.0 - max_p_win),
                next_best_action="Keep the control, or redefine the metric and test design before rerunning.",
                risk_flags=["guardrail_failure"] if excluded else [],
            )

        leading_prob = max(
            (
                c.probability_beats_control
                for c in eligible
                if c.probability_beats_control is not None
            ),
            default=0.5,
        )
        risk_flags = ["some_variants_guardrail_failure"] if excluded else []
        if single_visitor_treatments:
            risk_flags.append("insufficient_arpu_variance")
        if loss_threshold is None:
            return Recommendation(
                action="continue_collecting_data",
                rationale=(
                    "max_relative_expected_loss is undefined because the control value is 0, "
                    f"so no treatment can meet the expected-loss threshold.{excluded_note}"
                ),
                decision_confidence=float(leading_prob),
                next_best_action=(
                    "Collect data until the control value is non-zero, or set an absolute "
                    "max_expected_loss in metric units."
                ),
                risk_flags=[*risk_flags, "relative_expected_loss_undefined"],
            )
        return Recommendation(
            action="continue_collecting_data",
            rationale=(
                f"Bayesian confidence or expected loss thresholds were not met.{excluded_note}"
            ),
            decision_confidence=float(leading_prob),
            next_best_action="Collect more samples until decision thresholds are reached.",
            risk_flags=risk_flags,
        )

    # Fixed-horizon and sequential share the decision logic; only the evidence and the advice
    # differ, because a fixed-horizon test is valid for one planned look only.
    fixed = inp.method == "fixed"

    def e_evidence(c: ComparisonResult) -> str:
        decided = decision_e_values.get(c.treatment) if decision_e_values else None
        if decided is not None and decided != c.e_value:
            return (
                f"running max e-value={decided:.3f} >= threshold={c.e_threshold:.1f}; "
                f"this look's e-value={c.e_value:.3f}"
            )
        return f"e-value={c.e_value:.3f} >= threshold={c.e_threshold:.1f}"

    winners = [c for c in eligible if c.significant and c.absolute_lift > 0]
    losers = [c for c in eligible if c.significant and c.absolute_lift < 0]

    if winners:
        winner = max(winners, key=lambda x: x.absolute_lift)
        evidence = (
            f"Fixed-horizon significance reached for {winner.treatment} "
            f"(adjusted p={winner.p_value:.6g} <= alpha={inp.alpha:g}). "
            "Valid only when evaluated once at the planned experiment end."
            if fixed
            else f"mSPRT significance reached for {winner.treatment} ({e_evidence(winner)})."
        )
        return Recommendation(
            action=f"ship_{winner.treatment}",
            rationale=evidence + excluded_note,
            decision_confidence=float(1.0 - (winner.p_value or 0.0)),
            next_best_action=(
                "Roll out gradually and continue guardrail monitoring. "
                "Do not reuse fixed-horizon testing for repeated peeking."
                if fixed
                else "Roll out gradually and continue guardrail monitoring."
            ),
            risk_flags=(["other_variant_significantly_worse"] if losers else [])
            + (["other_variant_guardrail_failure"] if excluded else []),
        )

    if losers and len(losers) == len(eligible):
        worst = min(losers, key=lambda x: x.absolute_lift)
        evidence = (
            f"Fixed-horizon significant negative lift detected for every treatment "
            f"(worst: {worst.treatment}, adjusted p={worst.p_value:.6g} "
            f"<= alpha={inp.alpha:g}). "
            "Valid only when evaluated once at the planned experiment end."
            if fixed
            else f"Significant negative lift detected for every treatment "
            f"(worst: {worst.treatment}, {e_evidence(worst)})."
        )
        return Recommendation(
            action="do_not_ship" if fixed else "stop_and_rollback",
            rationale=evidence + excluded_note,
            decision_confidence=float(1.0 - max(c.p_value or 0.0 for c in losers)),
            next_best_action=(
                "Keep the control and investigate adverse drivers before re-testing."
                if fixed
                else "Roll back treatments and investigate adverse drivers."
            ),
            risk_flags=["guardrail_failure"] if excluded else [],
        )

    best_p = min((c.p_value for c in eligible if c.p_value is not None), default=1.0)
    return Recommendation(
        action="do_not_ship" if fixed else "continue_collecting_data",
        rationale=(
            f"No treatment reached fixed-horizon significance at the planned look "
            f"(min adjusted p={best_p:.6g} > alpha={inp.alpha:g}). "
            "Fixed-horizon results are only valid for a single planned evaluation."
            if fixed
            else "mSPRT significance threshold not reached yet; it is safe to keep looking."
        )
        + excluded_note,
        # Strength of evidence for the leading comparison (1 - p-value), on the same scale as
        # the ship/rollback confidences. For sequential it stays below 1 - alpha here.
        decision_confidence=float(1.0 - best_p),
        next_best_action=(
            "Keep the control rather than peeking repeatedly; use --method sequential "
            "for continuous monitoring or plan a new fixed-horizon run."
            if fixed
            else "Collect more data and re-run; the always-valid test controls the error rate "
            "no matter how often you look."
        ),
        risk_flags=(["some_variants_significantly_worse"] if losers else [])
        + (["some_variants_guardrail_failure"] if excluded else []),
    )
