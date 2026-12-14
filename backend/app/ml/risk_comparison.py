"""
Risk comparison service.

Takes a user's recent behavioral scores and returns a RiskComparisonOut payload
that compares them against research benchmarks (age, gender, race). This is
what powers the "how am I doing vs. my demographic peers" report and the
attention-warning trigger.

KEY DESIGN CHOICE
-----------------
We do NOT claim to predict Alzheimer's. We produce two outputs:
  1. user_recent_avg_score  -- the user's own rolling daily cognitive score
                               from the PyTorch models. A drop over time in
                               THIS metric, not the absolute number, is the
                               concerning signal.
  2. peer_expected_prevalence -- population-level research benchmark, from
                                 Alzheimer's Association / CDC / Lancet data,
                                 for context only.

The attention warning fires when the user's *trajectory* is downward, not
because their raw score is "low." This avoids stigmatizing users whose
baselines are lower for cultural / educational reasons unrelated to AD.

WHAT THE MERGE CHANGED
----------------------
The trajectory test used to compare two bare means against two fixed
thresholds -- a 20% relative drop, or an absolute score below 0.35. Neither
carried any notion of how noisy the underlying daily scores were. A user with
four erratic check-ins and a user with forty steady ones would trip the same
warning off the same point estimate, and daily cognitive scores are noisy:
sleep, mood and time-of-day all move them independently of cognition.

Both tests now run through `core.stats`, and each requires its interval to
clear the threshold, not just its midpoint:

  - relative drop: the 95% CI on the change must exclude zero
  - absolute floor: the whole CI must sit below the floor

A 20% drop that could as easily be a 5% rise no longer tells somebody they may
be declining. When there is not yet enough data to separate those, the result
is reported as inconclusive rather than as reassurance -- see `TrajectoryResult
.inconclusive`, which the report surfaces explicitly.
"""

from __future__ import annotations
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Optional
import random

from app.data.research_benchmarks import (
    compute_benchmark,
    LANCET_2024_RISK_FACTORS,
    NON_DIAGNOSTIC_DISCLAIMER,
)
from app.memory.prospective import MIN_CHECKS_FOR_TREND, prospective_trajectory
from core.stats import MetricCI, bootstrap_delta_ci, bootstrap_stat_ci


# Thresholds for triggering the attention warning. Tunable.
WARNING_SCORE_DROP_THRESHOLD = 0.20       # 20% drop vs. user's own baseline
WARNING_ABSOLUTE_FLOOR = 0.35             # OR absolute score below 0.35
MINIMUM_CHECKINS_FOR_WARNING = 14         # Need 2+ weeks of data before warning


@dataclass
class TrajectoryResult:
    current: MetricCI          # mean of recent daily scores, with CI
    baseline: MetricCI         # mean of the user's earlier scores, with CI
    change: MetricCI           # relative change vs. baseline, with CI
    elevated_concern: bool
    reason: Optional[str]
    inconclusive: bool         # too few / too noisy to call either way
    inconclusive_reason: Optional[str] = None

    # Backwards-compatible scalar views, so existing callers and the API
    # response model keep working unchanged.
    @property
    def current_avg(self) -> float:
        return round(self.current.value or 0.0, 3)

    @property
    def baseline_avg(self) -> float:
        return round(self.baseline.value or 0.0, 3)

    @property
    def pct_change(self) -> float:
        return round(self.change.value or 0.0, 3)


def analyze_trajectory(
    recent_scores: list[float],
    baseline_scores: list[float],
    total_checkins: int,
    random_state: int = 42,
    recent_confounded: Optional[Sequence[bool]] = None,
) -> TrajectoryResult:
    """
    recent_scores: one score per day in the period being judged (0..1)
    baseline_scores: the user's earliest scored days before that period, up to
        14 (0..1). May be empty -- then there is nothing to compare with, and
        the answer is inconclusive; never pass the recent scores in its place.
    total_checkins: days with a scored check-in, all time.
    recent_confounded: optional, aligned with recent_scores; True where the
        user reported feeling unwell or sleeping very little. A warning must
        survive with those days removed -- see _confound_check.

    Returns a TrajectoryResult whose `elevated_concern` flag is only set when
    the evidence supports it -- see the module docstring.
    """
    result = _analyze(recent_scores, baseline_scores, total_checkins, random_state)
    if result.elevated_concern and recent_confounded and any(recent_confounded):
        result = _confound_check(
            result, recent_scores, baseline_scores, total_checkins,
            random_state, recent_confounded,
        )
    return result


def _confound_check(
    result: TrajectoryResult,
    recent_scores: list[float],
    baseline_scores: list[float],
    total_checkins: int,
    random_state: int,
    recent_confounded: Sequence[bool],
) -> TrajectoryResult:
    """Re-run the test without confounded days; downgrade if the warning goes away.

    Poor sleep and acute illness lower recall the next day. A drop carried by
    those days is real, but it is not evidence of cognitive change, and telling
    someone to see a doctor about memory because they had flu for a week is the
    false alarm this whole module is built to avoid. If too few clean days
    remain to judge, that is also "can't tell yet", not "fine".
    """
    clean = [s for s, c in zip(recent_scores, recent_confounded) if not c]
    n_conf = len(recent_scores) - len(clean)
    clean_result = _analyze(clean, baseline_scores, total_checkins, random_state)
    if clean_result.elevated_concern:
        return result
    days = "day" if n_conf == 1 else "days"
    result.elevated_concern = False
    result.reason = None
    result.inconclusive = True
    result.inconclusive_reason = (
        f"Your recent scores are lower, but {n_conf} of the {len(recent_scores)} "
        f"{days} behind that were days you reported feeling unwell or sleeping "
        f"under 5 hours. Without them, the drop is not clear enough to call. "
        f"Poor sleep and illness lower memory scores on their own, so keep "
        f"checking in on ordinary days."
    )
    return result


def _analyze(
    recent_scores: list[float],
    baseline_scores: list[float],
    total_checkins: int,
    random_state: int,
) -> TrajectoryResult:
    current = bootstrap_stat_ci(
        recent_scores, name="recent_avg", random_state=random_state
    )
    baseline = bootstrap_stat_ci(
        baseline_scores, name="baseline_avg", random_state=random_state
    )
    change = bootstrap_delta_ci(
        baseline_scores, recent_scores, relative=True,
        name="relative_change", random_state=random_state,
    )

    elevated = False
    reason: Optional[str] = None
    inconclusive = False
    inconclusive_reason: Optional[str] = None

    # Whole interval below the floor, not just the midpoint. Needs no baseline.
    real_floor = (
        current.is_estimable
        and current.ci_high is not None
        and current.ci_high < WARNING_ABSOLUTE_FLOOR
    )

    if total_checkins < MINIMUM_CHECKINS_FOR_WARNING:
        inconclusive = True
        inconclusive_reason = (
            f"Only {total_checkins} day{'' if total_checkins == 1 else 's'} with "
            f"a scored check-in so far. We need at least "
            f"{MINIMUM_CHECKINS_FOR_WARNING} before reading anything into a trend."
        )
    elif current.n == 0:
        inconclusive = True
        inconclusive_reason = (
            "No scored check-ins in this period yet, so there is nothing recent "
            "to compare with your earlier baseline."
        )
    elif baseline.n == 0:
        # Every scored day falls inside this period. Callers used to substitute
        # the recent scores for the missing baseline, which compared the period
        # with itself: a change of 0% by construction, shown as no concern. The
        # floor needs no baseline, so it is still checked; anything else is
        # the "can't tell yet" it really is.
        if real_floor:
            elevated = True
            reason = _floor_reason(current)
        else:
            inconclusive = True
            inconclusive_reason = (
                "There is no earlier baseline to compare with yet: all of your "
                "scored days fall inside this period. Keep checking in."
            )
    elif not change.is_estimable:
        inconclusive = True
        inconclusive_reason = (
            "Not enough scored days on both sides to compare your recent scores "
            "against your earlier baseline yet."
        )
    else:
        real_drop = (
            change.value is not None
            and change.value <= -WARNING_SCORE_DROP_THRESHOLD
            and change.excludes(0.0)          # interval clears zero
        )

        if real_drop:
            elevated = True
            reason = (
                f"Your average daily cognitive score has dropped about "
                f"{abs(change.value) * 100:.0f}% compared with your own earlier "
                f"baseline (95% CI {change.ci_low * 100:+.0f}% to "
                f"{change.ci_high * 100:+.0f}%). The whole range is below zero, "
                f"so this looks like a real change rather than day-to-day noise."
            )
        elif real_floor:
            elevated = True
            reason = _floor_reason(current)
        elif (
            change.value is not None
            and change.value <= -WARNING_SCORE_DROP_THRESHOLD
        ):
            # Point estimate looks bad but the interval spans zero. Say so
            # rather than either warning or implying all-clear.
            inconclusive = True
            inconclusive_reason = (
                f"Your recent average is about {abs(change.value) * 100:.0f}% below "
                f"your earlier baseline, but your day-to-day scores vary enough "
                f"that this could still be normal fluctuation (95% CI "
                f"{change.ci_low * 100:+.0f}% to {change.ci_high * 100:+.0f}%). "
                f"Keep checking in -- more days will make this clearer."
            )

    return TrajectoryResult(
        current=current,
        baseline=baseline,
        change=change,
        elevated_concern=elevated,
        reason=reason,
        inconclusive=inconclusive,
        inconclusive_reason=inconclusive_reason,
    )


def _floor_reason(current: MetricCI) -> str:
    return (
        f"Your recent daily cognitive scores have been consistently low "
        f"(average {current.value:.2f} out of 1.0, 95% CI "
        f"{current.ci_low:.2f} to {current.ci_high:.2f}), with the whole "
        f"range below {WARNING_ABSOLUTE_FLOOR}."
    )


def personalized_suggestions(
    age: int,
    elevated_concern: bool,
    n: int = 4,
) -> list[str]:
    """
    Pick n suggestions from the Lancet 2024 modifiable risk factors, biased
    toward life-stage-appropriate factors.
    """
    if age < 45:
        stage_priority = ["early life (<18)", "across life"]
    elif age < 65:
        stage_priority = ["midlife (45-65)", "midlife", "midlife+", "midlife (40-65)", "across life"]
    else:
        stage_priority = ["later life (65+)", "later life", "midlife+", "across life"]

    priority = [
        f for f in LANCET_2024_RISK_FACTORS
        if any(stage in f["life_stage"] for stage in stage_priority)
    ]
    rest = [f for f in LANCET_2024_RISK_FACTORS if f not in priority]

    # If elevated concern, prepend social-engagement + physical activity (strong universal recs)
    suggestions: list[str] = []
    if elevated_concern:
        suggestions.append(
            "Schedule an appointment with your primary care doctor to discuss memory "
            "concerns. Early evaluation leads to better options and support."
        )

    random.shuffle(priority)

    def _label(factor: dict) -> str:
        # Prefer the user-facing action-oriented label; fall back to the
        # Lancet risk-factor name only if `display_label` is missing.
        return factor.get("display_label") or factor["name"]

    for factor in priority[: max(0, n - len(suggestions))]:
        suggestions.append(f"{_label(factor)}: {factor['suggestion']}")

    # Top up from rest if needed
    for factor in rest:
        if len(suggestions) >= n + (1 if elevated_concern else 0):
            break
        suggestions.append(f"{_label(factor)}: {factor['suggestion']}")

    return suggestions


@dataclass
class ProspectiveAssessment:
    n_checks: int
    change: Optional[MetricCI]
    concern: bool
    note: Optional[str]


def assess_prospective(
    baseline: Sequence[float],
    recent: Sequence[float],
    n_checks: int,
    random_state: int = 42,
) -> ProspectiveAssessment:
    """Judge the reminder checks by the same rule as the daily scores.

    Prospective memory (remembering to do what you meant to) often slips before
    the retrospective recall the evening test measures, so it is reported
    beside the daily-score trajectory and can raise the warning on its own. It
    is NOT mixed into the daily score: that would change the inputs every
    stored score was computed from.
    """
    if n_checks == 0:
        return ProspectiveAssessment(0, None, False, None)
    if n_checks < MIN_CHECKS_FOR_TREND or not baseline or not recent:
        return ProspectiveAssessment(
            n_checks, None, False,
            f"{n_checks} reminder check(s) answered so far. A trend needs at least "
            f"{MIN_CHECKS_FOR_TREND}, with some before this period.",
        )
    change = prospective_trajectory(list(baseline), list(recent), random_state=random_state)
    if not change.is_estimable:
        return ProspectiveAssessment(
            n_checks, change, False,
            "Not enough answered reminder checks on both sides to compare yet.",
        )
    concern = (
        change.value is not None
        and change.value <= -WARNING_SCORE_DROP_THRESHOLD
        and change.excludes(0.0)
    )
    if concern:
        note = (
            f"You have been remembering fewer of your own reminders without "
            f"prompting: about {abs(change.value) * 100:.0f}% fewer than earlier "
            f"(95% CI {change.ci_low * 100:+.0f}% to {change.ci_high * 100:+.0f}%). "
            f"The whole range is below zero."
        )
    elif change.excludes(0.0):
        note = "Your reminder recall has changed by more than day-to-day variation, but not by enough to flag."
    else:
        note = "Your reminder recall is within normal day-to-day variation."
    return ProspectiveAssessment(n_checks, change, concern, note)


def _pct_or_none(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(value * 100, 1)


def build_risk_comparison(
    age: int,
    gender: str,
    race: str,
    recent_scores: list[float],
    baseline_scores: list[float],
    total_checkins: int,
    recent_confounded: Optional[Sequence[bool]] = None,
    prospective_baseline: Sequence[float] = (),
    prospective_recent: Sequence[float] = (),
    prospective_checks: int = 0,
) -> dict:
    """
    Returns a dict ready to be serialized as RiskComparisonOut.
    """
    traj = analyze_trajectory(
        recent_scores, baseline_scores, total_checkins,
        recent_confounded=recent_confounded,
    )
    pm = assess_prospective(prospective_baseline, prospective_recent, prospective_checks)
    bench = compute_benchmark(age, gender, race)  # type: ignore[arg-type]

    elevated = traj.elevated_concern or pm.concern
    reasons = [r for r in (traj.reason, pm.note if pm.concern else None) if r]
    suggestions = personalized_suggestions(age, elevated)

    return {
        # None, not 0.0, when the period has no scored days: a new user used to
        # be shown "your recent average: 0%" built from nothing at all.
        "user_recent_avg_score": (
            None if traj.current.value is None else round(traj.current.value, 3)
        ),
        "user_recent_avg_ci_low": traj.current.ci_low,
        "user_recent_avg_ci_high": traj.current.ci_high,
        "trajectory_change_pct": (
            None if traj.change.value is None else round(traj.change.value * 100, 1)
        ),
        "trajectory_change_ci_low_pct": (
            None if traj.change.ci_low is None else round(traj.change.ci_low * 100, 1)
        ),
        "trajectory_change_ci_high_pct": (
            None if traj.change.ci_high is None else round(traj.change.ci_high * 100, 1)
        ),
        "n_scored_days": traj.current.n,
        "peer_expected_prevalence_pct": round(bench.combined_expected_prevalence * 100, 2),
        "scd_peer_prevalence_pct": round(bench.scd_peer_prevalence * 100, 2),
        "elevated_concern": elevated,
        "concern_reason": " ".join(reasons) if reasons else None,
        "inconclusive": traj.inconclusive,
        "inconclusive_reason": traj.inconclusive_reason,
        "confounded_days": sum(1 for c in (recent_confounded or []) if c),
        "prospective_checks": pm.n_checks,
        "prospective_change_pct": _pct_or_none(pm.change.value if pm.change else None),
        "prospective_change_ci_low_pct": _pct_or_none(pm.change.ci_low if pm.change else None),
        "prospective_change_ci_high_pct": _pct_or_none(pm.change.ci_high if pm.change else None),
        "prospective_concern": pm.concern,
        "prospective_note": pm.note,
        "suggestions": suggestions,
        "citations": bench.citations,
        "disclaimer": NON_DIAGNOSTIC_DISCLAIMER,
    }
