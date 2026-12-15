"""Choosing the morning's image associations.

Two problems with drawing 5 of 30 uniformly at random each day:

1. AMBIGUOUS CUES. The pool has cue words shared by two objects ("time" for
   watch and clock, "pet" for dog and cat). Drawing both on one day leaves the
   evening test with one cue and two correct answers, so the grader marks a
   correct recall wrong whenever the user names the other one.

2. PRACTICE EFFECTS. With a small pool, a daily user sees the same pairs again
   within days. Recall of a pair seen yesterday measures familiarity with the
   item set, not today's memory, and scores drift up over the first weeks.
   Rising scores from practice can hide a real decline.

So each day prefers the items this user has seen least often recently (ties
broken at random, so the order is not predictable), and never puts two items
with the same cue word, or the same object, into one set.
"""
from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from typing import Protocol, TypeVar

# How far back "seen recently" looks, in morning check-ins. With 30 items and 5
# a day, six days covers the whole pool once.
RECENT_MORNINGS = 6


class Association(Protocol):
    id: int
    object_name: str
    cue_word: str


T = TypeVar("T", bound=Association)


def recent_exposure(presented_sets: Sequence[Sequence[Mapping]]) -> dict[int, int]:
    """Count how often each association id appears in recent mornings' sets."""
    counts: dict[int, int] = {}
    for presented in presented_sets:
        for p in presented or []:
            pid = p.get("id")
            if pid is not None:
                counts[pid] = counts.get(pid, 0) + 1
    return counts


def select_associations(
    pool: Sequence[T],
    n: int,
    exposure: Mapping[int, int] | None = None,
    rng: random.Random | None = None,
) -> list[T]:
    """Pick `n` items: least-seen first, unique cue words and objects.

    Raises ValueError when the pool cannot supply `n` items with distinct cues.
    """
    rng = rng or random.Random()
    exposure = exposure or {}

    shuffled = list(pool)
    rng.shuffle(shuffled)
    # Stable sort after the shuffle: least exposure first, random within ties.
    shuffled.sort(key=lambda a: exposure.get(a.id, 0))

    chosen: list[T] = []
    cues: set[str] = set()
    objects: set[str] = set()
    for item in shuffled:
        cue = item.cue_word.strip().lower()
        obj = item.object_name.strip().lower()
        if cue in cues or obj in objects:
            continue
        chosen.append(item)
        cues.add(cue)
        objects.add(obj)
        if len(chosen) == n:
            break

    if len(chosen) < n:
        raise ValueError(
            f"Image-association pool has only {len(chosen)} items with distinct cue words; need {n}"
        )
    # Shuffle the final set so least-seen items are not always shown first.
    rng.shuffle(chosen)
    return chosen
