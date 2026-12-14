"""Grading one image-association answer: did the user name the object?

WHY THIS EXISTS
The evening test used to require an exact, case-folded string match. Someone
shown a cup who typed "mug", "a cup" or "cups", or shown glasses who typed
"glases", was marked as having forgotten it. Those are not memory failures. They are a synonym, an article, a
plural and a typo, and counting them as misses adds noise that has nothing to
do with cognition, and that falls hardest on users who type slowly or with
less accuracy, which is to say many older users.

THE RULES, IN ORDER
  1. exact    normalised answer equals the object
  2. synonym  normalised answer is a listed synonym of the object
  3. typo     a near spelling of the object or a synonym (one or two letters
              off on a word of 4+ letters, SequenceMatcher ratio >= 0.8)

Normalising lowercases, trims, drops a leading article ("a", "an", "the",
"my", "some") and a trailing plural "s"/"es". Nothing else: the answer must
still name the object. A wrong object that happens to share a category
("plate" for "cup") stays wrong, and the synonym lists are kept to genuine
same-object names on purpose.

The failure mode chosen is a slightly generous pass rather than a false fail,
for the same reason the prospective-memory matcher makes that choice: wrongly
telling someone they forgot something they remembered is the more harmful
error, and the trajectory analysis compares a user with their own baseline,
so a consistent, small leniency does not bias the trend.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

# Same object, different word. Keyed by the object_name in the image pool.
SYNONYMS: dict[str, frozenset[str]] = {
    "apple": frozenset(),
    "bread": frozenset({"loaf", "bread loaf"}),
    "carrot": frozenset(),
    "chair": frozenset(),
    "lamp": frozenset({"desk lamp", "table lamp"}),
    "book": frozenset(),
    "phone": frozenset({"cellphone", "cell phone", "smartphone", "mobile", "mobile phone", "iphone", "telephone"}),
    "laptop": frozenset({"computer", "notebook computer", "laptop computer"}),
    "keys": frozenset({"key", "house key", "house keys", "car key", "car keys"}),
    "wallet": frozenset({"billfold"}),
    "umbrella": frozenset({"brolly"}),
    "glasses": frozenset({"eyeglasses", "spectacles", "specs", "reading glasses"}),
    "watch": frozenset({"wristwatch"}),
    "shoes": frozenset({"shoe", "sneaker", "sneakers", "trainers"}),
    "jacket": frozenset({"coat"}),
    "cup": frozenset({"mug", "coffee cup", "teacup", "coffee mug"}),
    "plate": frozenset({"dish", "dinner plate"}),
    "fork": frozenset(),
    "broom": frozenset(),
    "hammer": frozenset(),
    "scissors": frozenset({"scissor", "shears"}),
    "toothbrush": frozenset({"tooth brush"}),
    "pencil": frozenset(),
    "envelope": frozenset(),
    "clock": frozenset({"alarm clock", "wall clock"}),
    "mirror": frozenset(),
    "bottle": frozenset({"water bottle"}),
    "flower": frozenset(),
    "dog": frozenset({"puppy", "doggy", "pup"}),
    "cat": frozenset({"kitten", "kitty"}),
}

_ARTICLES = ("a ", "an ", "the ", "my ", "some ")

# A typo on a short word is indistinguishable from a different word ("cat" vs
# "car", "cup" vs "cap"), so fuzzy matching only applies from this length up.
MIN_LEN_FOR_TYPO = 4
TYPO_RATIO = 0.8

MATCH_EXACT = "exact"
MATCH_SYNONYM = "synonym"
MATCH_TYPO = "typo"


@dataclass(frozen=True)
class AnswerGrade:
    correct: bool
    match_type: str | None   # exact | synonym | typo | None when wrong


def normalise(text: str) -> str:
    t = " ".join((text or "").lower().strip().strip(".,!?\"'").split())
    for article in _ARTICLES:
        if t.startswith(article):
            t = t[len(article):]
            break
    return t


def _singular(t: str) -> str:
    if len(t) > 3 and t.endswith("es") and t[:-2] and t[-3] in "sxz":
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def _forms(t: str) -> set[str]:
    return {t, _singular(t)}


def _close(a: str, b: str) -> bool:
    if min(len(a), len(b)) < MIN_LEN_FOR_TYPO:
        return False
    return SequenceMatcher(None, a, b).ratio() >= TYPO_RATIO


def grade_answer(user_answer: str, object_name: str) -> AnswerGrade:
    """Grade one answer against the object that was shown."""
    answer = normalise(user_answer)
    target = normalise(object_name)
    if not answer:
        return AnswerGrade(False, None)

    answer_forms = _forms(answer)
    if answer_forms & _forms(target):
        return AnswerGrade(True, MATCH_EXACT)

    synonyms = SYNONYMS.get(target, frozenset())
    synonym_forms = set().union(*(_forms(s) for s in synonyms)) if synonyms else set()
    if answer_forms & synonym_forms:
        return AnswerGrade(True, MATCH_SYNONYM)

    for candidate in {target} | set(synonyms):
        if any(_close(a, c) for a in answer_forms for c in _forms(candidate)):
            return AnswerGrade(True, MATCH_TYPO)

    return AnswerGrade(False, None)
