"""
Research benchmarks for ADRD prevalence by age, gender, and race/ethnicity.

All values are drawn from peer-reviewed and federal/official sources. Every
constant carries a citation comment. When possible we prefer the most recent
U.S.-representative figures.

PRIMARY SOURCES
---------------
[1] Alzheimer's Association. 2024 Alzheimer's Disease Facts and Figures.
    Alzheimer's & Dementia. 2024;20(5):3708-3821.
    https://doi.org/10.1002/alz.13809

[2] Rajan KB, Weuve J, Barnes LL, et al. Population estimate of people with
    clinical Alzheimer's disease and mild cognitive impairment in the
    United States (2020-2060). Alzheimer's & Dementia 2021;17(12):1966-1975.

[3] Matthews KA, Xu W, Gaglioti AH, et al. Racial and ethnic estimates of
    Alzheimer's disease and related dementias in the United States
    (2015-2060) in adults aged >=65 years. Alzheimer's & Dementia 2019;15:17-24.

[4] Taylor CA, Bouldin ED, McGuire LC. Subjective Cognitive Decline among
    Adults Aged >= 45 Years -- United States, 2015-2020. MMWR Morb Mortal
    Wkly Rep 2023;72(10):249-255.

[5] Mayeda ER, Glymour MM, Quesenberry CP, Whitmer RA. Inequalities in
    dementia incidence between six racial and ethnic groups over 14 years.
    Alzheimer's & Dementia 2016;12(3):216-224.

[6] Livingston G, Huntley J, Liu KY, et al. Dementia prevention, intervention,
    and care: 2024 report of the Lancet standing Commission. Lancet
    2024;404(10452):572-628.

[7] World Health Organization. Dementia fact sheet. 2025.
    https://www.who.int/news-room/fact-sheets/detail/dementia

[8] Alzheimer's Association. 2025 Alzheimer's Disease Facts and Figures.
    Alzheimer's & Dementia. 2025;21(4):e70235.
    https://pmc.ncbi.nlm.nih.gov/articles/PMC12040760/

CAVEAT: All prevalence figures reflect U.S. population-level estimates among
adults aged 65+ (except where noted). They are clinical-symptom-based and may
overestimate biomarker-confirmed AD by 15-30% per [1]. Under-diagnosis among
Black, Hispanic, Native American, and Asian American populations is
well-documented [3,4] and affects interpretation of these benchmarks.
"""

from dataclasses import dataclass
from typing import Literal, Optional


# -----------------------------------------------------------------------------
# AGE-STRATIFIED PREVALENCE (U.S. adults 65+)
# Source: [1] Alzheimer's Association 2024 Facts and Figures (derived from [2])
# -----------------------------------------------------------------------------

AGE_PREVALENCE = {
    # (min_age, max_age_inclusive): prevalence_proportion
    (30, 64): 0.0011,   # Younger-onset: ~110 per 100,000 age 30-64 [1]
    (65, 74): 0.050,    # 5.0% of adults 65-74 [1]
    (75, 84): 0.132,    # 13.2% of adults 75-84 [1]
    (85, 120): 0.334,   # 33.4% of adults 85+ [1]
}


# -----------------------------------------------------------------------------
# RACE/ETHNICITY PREVALENCE (U.S. adults 65+)
# Source: Matthews et al. 2019 [3] via Alzheimer's Association 2024 [1]
# -----------------------------------------------------------------------------

RACE_PREVALENCE_65_PLUS = {
    "black":           0.138,   # 13.8% -- highest AD prevalence of all racial groups [1,3]
    "hispanic":        0.122,   # 12.2% [1,3]
    "white":           0.103,   # 10.3% (non-Hispanic white) [1,3]
    "ai_an":           0.091,   # 9.1% American Indian / Alaska Native [1,3]
    "aapi":            0.084,   # 8.4% Asian American / Pacific Islander [1,3]
    "other":           0.103,   # Fallback to overall rate when unspecified
    "prefer_not":      0.103,
}

# Literature relative risk vs. non-Hispanic white [1,3]. REFERENCE ONLY: these
# are the "about twice / about 1.5 times as likely" figures quoted across many
# studies, and they do not match the prevalence table above (13.8 / 10.3 is
# 1.34, not 2.0). They are kept for display and analytics; compute_benchmark()
# does not use them. See RACE_PREVALENCE_RATIO.
RACE_RELATIVE_RISK = {
    "black":       2.0,   # ~2x more likely than whites [1,3]
    "hispanic":    1.5,   # ~1.5x more likely than whites [1,3]
    "white":       1.0,
    "ai_an":       0.88,  # 9.1/10.3 -- lower, but likely under-diagnosed [1,3]
    "aapi":        0.82,  # 8.4/10.3 -- lower, but likely under-diagnosed [1,3]
    "other":       1.0,
    "prefer_not":  1.0,
}

# Overall share of U.S. adults 65+ with Alzheimer's dementia: about 1 in 9 [8].
OVERALL_PREVALENCE_65_PLUS = 0.11

# The multiplier compute_benchmark() applies, derived from the SAME table it
# describes: each group's 65+ prevalence divided by the all-groups 65+
# prevalence. Normalising against the population average, not against White,
# matters because AGE_PREVALENCE is itself an all-groups average. Multiplying
# an all-groups figure by a "vs. White" ratio counts every non-White group's
# excess twice and shifts White users below their true rate. With this ratio,
# the population-weighted average of the adjusted figures stays close to the
# age-band figure it started from. Assumes the ratio is roughly constant across
# age bands, which is the best the published tables support.
RACE_PREVALENCE_RATIO = {
    race: round(prev / OVERALL_PREVALENCE_65_PLUS, 3)
    for race, prev in RACE_PREVALENCE_65_PLUS.items()
}
# Unspecified race: no adjustment at all, rather than the White rate.
RACE_PREVALENCE_RATIO["other"] = 1.0
RACE_PREVALENCE_RATIO["prefer_not"] = 1.0


# -----------------------------------------------------------------------------
# SUBJECTIVE COGNITIVE DECLINE (SCD) PREVALENCE -- adults 45+
# Source: CDC MMWR 2023 [4], BRFSS 2015-2020, age-adjusted
# SCD is a self-reported early marker, relevant to CogniSense's check-in data
# -----------------------------------------------------------------------------

SCD_PREVALENCE_BY_RACE = {
    "ai_an":       0.167,   # 16.7% -- highest [4]
    "hispanic":    0.114,   # 11.4% [4]
    "black":       0.101,   # 10.1% [4]
    "white":       0.093,   # 9.3% [4]
    "aapi":        0.050,   # 5.0% [4]
    "other":       0.096,   # Overall rate 9.6% [4]
    "prefer_not":  0.096,
}


# -----------------------------------------------------------------------------
# GENDER / SEX DIFFERENCES
# About 12% of U.S. women and 10% of U.S. men aged 65+ have Alzheimer's
# dementia, and almost two-thirds of cases are women [8]. That gap is mostly
# LONGEVITY: women live longer and age is the largest risk factor. Most U.S.
# incidence studies find no meaningful sex difference at a given age [8].
# WHO: women carry disproportionate disease burden globally [7].
#
# CogniSense already conditions on age band, so the sex gap is already inside
# AGE_PREVALENCE. Multiplying by a further "women are 1.2x" factor counted
# longevity twice. Within an age band the multiplier is therefore 1.0 for
# everyone; the sex figures stay here as context for the report.
# -----------------------------------------------------------------------------

SEX_PREVALENCE_65_PLUS = {
    "female": 0.12,   # [8]
    "male":   0.10,   # [8]
}

GENDER_WITHIN_AGE_BAND_MULTIPLIER = {
    "female":       1.0,
    "male":         1.0,
    "nonbinary":    1.0,   # No age-specific prevalence data; Brady et al. 2024 covers risk scores only
    "other":        1.0,
    "prefer_not":   1.0,
}

# Backwards-compatible name, now holding the within-age-band multipliers.
GENDER_RELATIVE_RISK = GENDER_WITHIN_AGE_BAND_MULTIPLIER

# No adjusted figure may exceed this. The highest published age-by-race cell
# (Black adults 85+, CHAP) is a little under half, so anything above it means
# the multipliers have compounded past what any study observed.
MAX_EXPECTED_PREVALENCE = 0.50


# -----------------------------------------------------------------------------
# LANCET 2024 MODIFIABLE RISK FACTORS (14 factors, ~45% attributable risk) [6]
# Used to generate personalized activity suggestions.
# -----------------------------------------------------------------------------

# NOTE on labels:
#   `name` is the Lancet 2024 risk-factor name verbatim ("Less education", etc.)
#   and is the canonical key for any analytics joining back to the research.
#   `display_label` is the user-facing, action-oriented phrasing to use in the
#   app — never show the raw `name` in suggestion UIs, since labels like
#   "Less education" or "Obesity" read as personal judgments to the end user.
LANCET_2024_RISK_FACTORS = [
    {
        "name": "Less education",
        "display_label": "Lifelong learning",
        "life_stage": "early life (<18)",
        "pop_attributable_fraction": 0.05,
        "suggestion": "Engage in lifelong learning: online courses, reading, language apps.",
    },
    {
        "name": "Hearing loss",
        "display_label": "Hearing care",
        "life_stage": "midlife (45-65)",
        "pop_attributable_fraction": 0.07,
        "suggestion": "Get a hearing test annually after 50. Use hearing aids if needed -- treating hearing loss is one of the strongest dementia-prevention measures.",
    },
    {
        "name": "High LDL cholesterol",
        "display_label": "Cholesterol management",
        "life_stage": "midlife (45-65)",
        "pop_attributable_fraction": 0.07,
        "suggestion": "Check LDL cholesterol yearly. Heart-healthy diet (Mediterranean/MIND), exercise, statins if prescribed.",
    },
    {
        "name": "Depression",
        "display_label": "Mental health",
        "life_stage": "across life",
        "pop_attributable_fraction": 0.03,
        "suggestion": "Treat depression early. Talk therapy, SSRIs, social connection, regular exercise.",
    },
    {
        "name": "Traumatic brain injury",
        "display_label": "Head-injury prevention",
        "life_stage": "midlife",
        "pop_attributable_fraction": 0.03,
        "suggestion": "Wear helmets (bike, ski), use seatbelts, fall-proof the home after 65.",
    },
    {
        "name": "Physical inactivity",
        "display_label": "Physical activity",
        "life_stage": "midlife+",
        "pop_attributable_fraction": 0.02,
        "suggestion": "Aim for 150 min/week moderate-vigorous activity (brisk walking, swimming, dancing).",
    },
    {
        "name": "Diabetes",
        "display_label": "Blood-sugar control",
        "life_stage": "midlife+",
        "pop_attributable_fraction": 0.02,
        "suggestion": "Monitor HbA1c; manage blood sugar via diet, exercise, medication.",
    },
    {
        "name": "Smoking",
        "display_label": "Smoking cessation",
        "life_stage": "across life",
        "pop_attributable_fraction": 0.02,
        "suggestion": "Quit smoking. Within 5 years of quitting, dementia risk starts dropping.",
    },
    {
        "name": "Hypertension",
        "display_label": "Blood-pressure control",
        "life_stage": "midlife (40-65)",
        "pop_attributable_fraction": 0.02,
        "suggestion": "Keep systolic BP <= 130 mmHg in midlife. Monitor, take prescribed meds.",
    },
    {
        "name": "Obesity",
        "display_label": "Healthy weight",
        "life_stage": "midlife",
        "pop_attributable_fraction": 0.01,
        "suggestion": "Maintain healthy BMI through balanced diet and regular physical activity.",
    },
    {
        "name": "Excessive alcohol",
        "display_label": "Alcohol moderation",
        "life_stage": "across life",
        "pop_attributable_fraction": 0.01,
        "suggestion": "Limit alcohol to <=21 units/week; fewer is better.",
    },
    {
        "name": "Social isolation",
        "display_label": "Social connection",
        "life_stage": "later life (65+)",
        "pop_attributable_fraction": 0.05,
        "suggestion": "Maintain regular social contact -- calls, visits, community groups, volunteering.",
    },
    {
        "name": "Air pollution",
        "display_label": "Air quality",
        "life_stage": "later life",
        "pop_attributable_fraction": 0.03,
        "suggestion": "Reduce exposure: indoor air filters, avoid high-pollution days outdoors.",
    },
    {
        "name": "Untreated vision loss",
        "display_label": "Vision care",
        "life_stage": "later life",
        "pop_attributable_fraction": 0.02,
        "suggestion": "Annual eye exam after 60. Treat cataracts promptly; wear prescribed corrective lenses.",
    },
]


# -----------------------------------------------------------------------------
# UTILITY: compute expected ADRD prevalence for a user given demographics
# -----------------------------------------------------------------------------

Gender = Literal["female", "male", "nonbinary", "other", "prefer_not"]
Race = Literal["white", "black", "hispanic", "aapi", "ai_an", "other", "prefer_not"]


@dataclass
class RiskBenchmark:
    """Expected ADRD prevalence for a user's demographic group, with context."""
    age_group_prevalence: float
    race_adjusted_prevalence: float
    gender_adjusted_prevalence: float
    combined_expected_prevalence: float
    scd_peer_prevalence: float
    citations: list[str]


def get_age_group_prevalence(age: int) -> float:
    """Return population-level prevalence of AD for a user's age band."""
    for (lo, hi), prev in AGE_PREVALENCE.items():
        if lo <= age <= hi:
            return prev
    # Below 30: no established prevalence benchmark
    return 0.0


def compute_benchmark(age: int, gender: Gender, race: Race) -> RiskBenchmark:
    """
    Compute the expected ADRD prevalence for a user's demographic group:
    the age-band prevalence, scaled by the race prevalence ratio (normalised to
    the population average) and the within-age-band sex multiplier (1.0, see
    the GENDER section above), capped at MAX_EXPECTED_PREVALENCE.

    This is a population-level reference only -- NOT a personal diagnosis.
    """
    age_prev = get_age_group_prevalence(age)
    race_ratio = RACE_PREVALENCE_RATIO.get(race, 1.0)
    gender_mult = GENDER_WITHIN_AGE_BAND_MULTIPLIER.get(gender, 1.0)

    def cap(value: float) -> float:
        return min(value, MAX_EXPECTED_PREVALENCE)

    race_adjusted = cap(age_prev * race_ratio)
    gender_adjusted = cap(age_prev * gender_mult)
    combined = cap(age_prev * race_ratio * gender_mult)

    scd = SCD_PREVALENCE_BY_RACE.get(race, 0.096)

    return RiskBenchmark(
        age_group_prevalence=round(age_prev, 4),
        race_adjusted_prevalence=round(race_adjusted, 4),
        gender_adjusted_prevalence=round(gender_adjusted, 4),
        combined_expected_prevalence=round(combined, 4),
        scd_peer_prevalence=round(scd, 4),
        citations=[
            "Alzheimer's Association 2024 Facts and Figures (Alz & Dementia 20:3708-3821)",
            "Alzheimer's Association 2025 Facts and Figures (Alz & Dementia 21:e70235)",
            "Matthews et al. 2019 (Alz & Dementia 15:17-24)",
            "CDC MMWR 2023;72(10):249-255",
            "Livingston et al. 2024 Lancet Commission (Lancet 404:572-628)",
        ],
    )


NON_DIAGNOSTIC_DISCLAIMER = (
    "CogniSense is a self-tracking tool, NOT a medical diagnostic device. "
    "The output above is a suggestion based on population-level research, "
    "not professional advice. If you are noticing worsening memory or "
    "cognitive changes -- in yourself or someone you care about -- please "
    "speak with a licensed physician or neurologist."
)
