"""Scoring one evening check-in: the whole calculation, with no web or database code.

This used to live inline in `routes/checkins.py`, mixed in with request
validation and persistence. Pulled out here so that:

  - it can be tested directly, without FastAPI, SQLAlchemy or torch;
  - the route, the validation harness and any future batch re-scoring run the
    exact same arithmetic instead of drifting copies of it.

The formulas are unchanged from the route except for answer grading, which now
goes through `app.ml.answer_matching` (synonyms, articles, plurals and small
typos count as correct). Every graded answer records how it matched.

The behavioral model is passed in as a callable so this module never imports
torch. When it fails or no trained checkpoint exists, the documented heuristic
is used, and the result says so in `behavioral_source`.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Optional, Protocol

from app.ml.answer_matching import grade_answer
from app.ml.text_features import activity_overlap

# Stands in for a missing speech measurement inside the composite only. Never
# stored or shown as a result.
NEUTRAL_SPEECH = 0.75
DEFAULT_BASELINE_LATENCY_MS = 1500
CONSISTENCY_SATURATION = 30


class Response(Protocol):
    association_id: int
    user_answer: str
    response_latency_ms: int


class UnpresentedAssociation(ValueError):
    """An answer refers to an association that was not shown that morning."""

    def __init__(self, association_id: int):
        super().__init__(f"Association {association_id} was not presented this morning")
        self.association_id = association_id


@dataclass
class EveningScore:
    graded: list[dict] = field(default_factory=list)
    association_accuracy: float = 0.0
    activity_recall_accuracy: float = 0.0
    avg_latency_ms: int = 0
    latency_variance: float = 0.0
    baseline_latency_ms: int = DEFAULT_BASELINE_LATENCY_MS
    behavioral_score: float = 0.0
    behavioral_source: str = "model"      # model | heuristic
    speech_measured: Optional[float] = None
    daily_score: float = 0.0


def latency_variance(latencies: Sequence[int]) -> float:
    """Within-test variance of response latency, unitless and clipped to [0, 1]."""
    if len(latencies) < 2:
        return 0.0
    mean_l = sum(latencies) / len(latencies)
    if mean_l <= 0:
        return 0.0
    var = sum((l - mean_l) ** 2 for l in latencies) / len(latencies)
    return min(var / (mean_l ** 2 + 1), 1.0)


def heuristic_behavioral(assoc_accuracy: float, act_recall: float, speech: float) -> float:
    return 0.5 * assoc_accuracy + 0.3 * act_recall + 0.2 * speech


def composite(behav: float, assoc_accuracy: float, speech: float) -> float:
    return round(0.45 * behav + 0.35 * assoc_accuracy + 0.20 * speech, 3)


def score_evening(
    *,
    presented: Sequence[Mapping],
    responses: Sequence[Response],
    planned_activities: str,
    recalled_activities: str,
    prior_latencies_ms: Sequence[int],
    prior_checkin_count: int,
    speech_measured: Optional[float],
    behavioral_model: Optional[Callable] = None,
    build_features: Optional[Callable] = None,
) -> EveningScore:
    """Grade the test and compute the day's composite score.

    behavioral_model: callable(features) -> float in [0, 1], or None.
    build_features: the feature-vector builder (behavioral_model's own), or None.
        Both are passed in so this module stays free of torch and numpy.
    """
    by_id = {p["id"]: p for p in presented}
    graded: list[dict] = []
    latencies: list[int] = []
    correct = 0

    for resp in responses:
        expected = by_id.get(resp.association_id)
        if expected is None:
            raise UnpresentedAssociation(resp.association_id)
        grade = grade_answer(resp.user_answer, expected["object_name"])
        correct += int(grade.correct)
        latencies.append(resp.response_latency_ms)
        graded.append({
            "association_id": resp.association_id,
            "cue_word": expected["cue_word"],
            "expected_answer": expected["object_name"],
            "user_answer": resp.user_answer,
            "correct": grade.correct,
            "match_type": grade.match_type,
            "response_latency_ms": resp.response_latency_ms,
        })

    assoc_accuracy = correct / max(len(graded), 1)
    avg_latency = int(sum(latencies) / len(latencies)) if latencies else 0
    act_recall = activity_overlap(planned_activities, recalled_activities)

    baseline_latency = (
        int(sum(prior_latencies_ms) / len(prior_latencies_ms))
        if prior_latencies_ms else DEFAULT_BASELINE_LATENCY_MS
    )
    consistency = min(prior_checkin_count + 1, CONSISTENCY_SATURATION) / CONSISTENCY_SATURATION
    lat_var = latency_variance(latencies)
    speech = speech_measured if speech_measured is not None else NEUTRAL_SPEECH

    behav: Optional[float] = None
    source = "heuristic"
    if behavioral_model is not None and build_features is not None:
        try:
            feats = build_features(
                activity_recall_accuracy=act_recall,
                association_accuracy=assoc_accuracy,
                avg_response_latency_ms=avg_latency,
                baseline_latency_ms=baseline_latency,
                recalled_text=recalled_activities,
                latency_variance=lat_var,
                checkin_consistency=consistency,
                speech_biomarker_score=speech,
            )
            behav = float(behavioral_model(feats))
            source = "model"
        except Exception as exc:   # missing checkpoint, bad install, etc.
            print(f"[behav] scoring failed, using heuristic: {exc}")
            behav = None
    if behav is None:
        behav = heuristic_behavioral(assoc_accuracy, act_recall, speech)

    return EveningScore(
        graded=graded,
        association_accuracy=assoc_accuracy,
        activity_recall_accuracy=act_recall,
        avg_latency_ms=avg_latency,
        latency_variance=lat_var,
        baseline_latency_ms=baseline_latency,
        behavioral_score=behav,
        behavioral_source=source,
        speech_measured=speech_measured,
        daily_score=composite(behav, assoc_accuracy, speech),
    )


__all__ = [
    "EveningScore",
    "UnpresentedAssociation",
    "score_evening",
    "latency_variance",
    "composite",
    "heuristic_behavioral",
]
