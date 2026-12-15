"""Tests for the accuracy pass: benchmarks, grading, item selection, scoring,
confounded days and prospective memory.

Everything here is pure logic, so none of it needs FastAPI, SQLAlchemy or torch.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

import pytest

from app.data.research_benchmarks import (
    AGE_PREVALENCE,
    MAX_EXPECTED_PREVALENCE,
    OVERALL_PREVALENCE_65_PLUS,
    RACE_PREVALENCE_65_PLUS,
    RACE_PREVALENCE_RATIO,
    compute_benchmark,
)
from app.item_selection import recent_exposure, select_associations
from app.ml.answer_matching import grade_answer
from app.ml.risk_comparison import (
    analyze_trajectory,
    assess_prospective,
    build_risk_comparison,
)
from app.scoring import UnpresentedAssociation, composite, score_evening


# ---------------------------------------------------------------- benchmarks

def test_benchmark_no_longer_exceeds_anything_a_study_observed():
    # Used to be 0.334 * 1.5 * 1.2 = 60%. No published cell is that high.
    b = compute_benchmark(88, "female", "hispanic")
    assert b.combined_expected_prevalence <= MAX_EXPECTED_PREVALENCE
    assert b.combined_expected_prevalence < 0.45


def test_sex_does_not_change_expected_prevalence_within_an_age_band():
    # The female excess is longevity, which the age band already carries.
    f = compute_benchmark(72, "female", "white")
    m = compute_benchmark(72, "male", "white")
    assert f.combined_expected_prevalence == m.combined_expected_prevalence


def test_race_ratios_come_from_the_same_prevalence_table():
    for race in ("black", "hispanic", "white", "ai_an", "aapi"):
        expected = RACE_PREVALENCE_65_PLUS[race] / OVERALL_PREVALENCE_65_PLUS
        assert RACE_PREVALENCE_RATIO[race] == pytest.approx(expected, abs=0.001)


def test_white_users_are_not_pinned_to_the_all_groups_average():
    # The age band is an all-groups figure; White prevalence is below average.
    band = AGE_PREVALENCE[(65, 74)]
    assert compute_benchmark(70, "male", "white").combined_expected_prevalence < band
    assert compute_benchmark(70, "male", "black").combined_expected_prevalence > band


def test_unspecified_race_gets_no_adjustment():
    band = AGE_PREVALENCE[(75, 84)]
    assert compute_benchmark(80, "male", "prefer_not").combined_expected_prevalence == band


# ---------------------------------------------------------------- grading

@pytest.mark.parametrize("answer,obj,kind", [
    ("cup", "cup", "exact"),
    ("  Cup ", "cup", "exact"),
    ("a cup", "cup", "exact"),
    ("cups", "cup", "exact"),
    ("mug", "cup", "synonym"),
    ("the kitten", "cat", "synonym"),
    ("key", "keys", "exact"),
    ("glases", "glasses", "typo"),
    ("scisors", "scissors", "typo"),
    ("umbrela", "umbrella", "typo"),
])
def test_lenient_grading_accepts_what_is_not_a_memory_failure(answer, obj, kind):
    grade = grade_answer(answer, obj)
    assert grade.correct is True
    assert grade.match_type == kind


@pytest.mark.parametrize("answer,obj", [
    ("wrong", "lamp"),
    ("no idea", "cup"),
    ("", "cup"),
    ("plate", "cup"),        # same category, different object
    ("car", "cat"),          # too short to treat as a typo
    ("clock", "watch"),      # shares a cue word, still a different object
    ("dog", "cat"),
])
def test_lenient_grading_still_rejects_wrong_objects(answer, obj):
    assert grade_answer(answer, obj).correct is False


# ---------------------------------------------------------------- selection

@dataclass
class Item:
    id: int
    object_name: str
    cue_word: str


POOL = [
    Item(1, "watch", "time"), Item(2, "clock", "time"),
    Item(3, "dog", "pet"), Item(4, "cat", "pet"),
    Item(5, "apple", "fruit"), Item(6, "chair", "furniture"),
    Item(7, "lamp", "light"), Item(8, "book", "reading"),
    Item(9, "keys", "door"), Item(10, "wallet", "money"),
]


def test_a_set_never_holds_two_items_with_the_same_cue():
    for seed in range(200):
        chosen = select_associations(POOL, 5, rng=random.Random(seed))
        cues = [c.cue_word for c in chosen]
        assert len(cues) == len(set(cues))


def test_recently_seen_items_are_avoided_when_others_are_available():
    seen = recent_exposure([[{"id": i} for i in (5, 6, 7, 8, 9)]])
    for seed in range(50):
        chosen = {c.id for c in select_associations(POOL, 4, exposure=seen, rng=random.Random(seed))}
        # Items 1-4 and 10 are unseen; four can be drawn with distinct cues
        # (one of watch/clock, one of dog/cat, wallet, and one more unseen).
        assert len(chosen & {5, 6, 7, 8, 9}) <= 1


def test_a_pool_without_enough_distinct_cues_is_an_error():
    with pytest.raises(ValueError):
        select_associations(POOL[:4], 3)


# ---------------------------------------------------------------- scoring

@dataclass
class Resp:
    association_id: int
    user_answer: str
    response_latency_ms: int


PRESENTED = [
    {"id": 1, "object_name": "cup", "cue_word": "coffee"},
    {"id": 2, "object_name": "glasses", "cue_word": "vision"},
]


def _score(**overrides):
    kwargs = dict(
        presented=PRESENTED,
        responses=[Resp(1, "mug", 1200), Resp(2, "glases", 1400)],
        planned_activities="walk the dog, call mom",
        recalled_activities="walked dog called mom",
        prior_latencies_ms=[],
        prior_checkin_count=0,
        speech_measured=None,
    )
    kwargs.update(overrides)
    return score_evening(**kwargs)


def test_scoring_records_how_each_answer_matched():
    r = _score()
    assert r.association_accuracy == 1.0
    assert [g["match_type"] for g in r.graded] == ["synonym", "typo"]


def test_scoring_without_a_model_uses_the_heuristic_and_says_so():
    r = _score()
    assert r.behavioral_source == "heuristic"
    assert r.daily_score == composite(r.behavioral_score, r.association_accuracy, 0.75)
    assert r.speech_measured is None, "the neutral speech value is never stored"


def test_a_failing_model_falls_back_instead_of_crashing():
    def broken(_):
        raise FileNotFoundError("no checkpoint")
    r = _score(behavioral_model=broken, build_features=lambda **k: k)
    assert r.behavioral_source == "heuristic"


def test_a_working_model_is_used():
    r = _score(behavioral_model=lambda f: 0.9, build_features=lambda **k: k)
    assert r.behavioral_source == "model" and r.behavioral_score == 0.9


def test_an_unpresented_answer_is_rejected():
    with pytest.raises(UnpresentedAssociation):
        _score(responses=[Resp(99, "cup", 1000)])


# ---------------------------------------------------------------- confounders

BASELINE = [0.80, 0.82, 0.79, 0.81, 0.80, 0.83, 0.78, 0.81, 0.80, 0.79]


def test_a_drop_carried_by_sick_days_is_inconclusive_not_a_warning():
    recent = [0.80, 0.81, 0.79, 0.45, 0.42, 0.44, 0.43, 0.46, 0.41, 0.44]
    flags = [False, False, False, True, True, True, True, True, True, True]
    plain = analyze_trajectory(recent, BASELINE, 40)
    checked = analyze_trajectory(recent, BASELINE, 40, recent_confounded=flags)
    assert plain.elevated_concern is True
    assert checked.elevated_concern is False
    assert checked.inconclusive is True
    assert "unwell" in checked.inconclusive_reason


def test_a_drop_that_survives_without_confounded_days_still_warns():
    recent = [0.50, 0.52, 0.49, 0.51, 0.50, 0.48, 0.52, 0.30]
    flags = [False] * 7 + [True]
    t = analyze_trajectory(recent, BASELINE, 40, recent_confounded=flags)
    assert t.elevated_concern is True


def test_no_flags_changes_nothing():
    recent = [0.52, 0.50, 0.54, 0.51, 0.49, 0.53, 0.50, 0.52]
    a = analyze_trajectory(recent, BASELINE, 40)
    b = analyze_trajectory(recent, BASELINE, 40, recent_confounded=[False] * len(recent))
    assert (a.elevated_concern, a.reason) == (b.elevated_concern, b.reason)


# ---------------------------------------------------------------- prospective

PM_BASE = [0.9, 1.0, 0.8, 1.0, 0.9, 1.0, 0.9, 0.8, 1.0, 0.9]


def test_prospective_needs_enough_checks_before_it_says_anything():
    pm = assess_prospective(PM_BASE, [0.2, 0.3], n_checks=12)
    assert pm.concern is False and "at least" in pm.note


def test_a_clear_prospective_decline_raises_the_report_warning():
    recent = [0.3, 0.4, 0.3, 0.2, 0.4, 0.3, 0.3, 0.4]
    payload = build_risk_comparison(
        age=72, gender="female", race="white",
        recent_scores=[0.8] * 8, baseline_scores=BASELINE, total_checkins=40,
        prospective_baseline=PM_BASE, prospective_recent=recent,
        prospective_checks=len(PM_BASE) + len(recent),
    )
    assert payload["prospective_concern"] is True
    assert payload["elevated_concern"] is True
    assert "reminders" in payload["concern_reason"]
    assert payload["suggestions"][0].startswith("Schedule an appointment")
    assert payload["prospective_change_ci_high_pct"] < 0


def test_report_without_reminder_data_is_unchanged():
    payload = build_risk_comparison(
        age=72, gender="female", race="white",
        recent_scores=[0.8] * 8, baseline_scores=BASELINE, total_checkins=40,
    )
    assert payload["prospective_checks"] == 0
    assert payload["prospective_concern"] is False
    assert payload["prospective_note"] is None
    assert payload["elevated_concern"] is False
