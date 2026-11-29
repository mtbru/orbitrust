"""
Fixed wording: verdict texts and colours, limits and credits.

The front end reads these through GET /api/method, so every screen and
the certificate use the same words.

The Ukrainian texts are still missing on purpose; a native speaker
writes them, not a machine.
"""

# headline: the verdict in a few words, printed large; en: the line
# under it. The window itself is printed with its pass times beside it.
# Inconclusive's line is its reasons as a sentence: reason_sentence().
VERDICTS = [
    {
        "verdict": "supported",
        "colour": "green",
        "headline": "Date supported",
        "en": "The building changed in the window below, which includes the stated date.",
        "uk": None,
    },
    {
        "verdict": "date_differs",
        "colour": "amber",
        "headline": "Date differs",
        "en": (
            "The building changed in the window below, which does not include the"
            " stated date. For review by a person."
        ),
        "uk": None,
    },
    {
        "verdict": "not_detectable",
        "colour": "grey",
        "headline": "Not detectable",
        "en": "No lasting change at this sensitivity. That does not rule damage out.",
        "uk": None,
    },
    {
        "verdict": "inconclusive",
        "colour": "grey",
        "headline": "Inconclusive",
        "en": "{reasons}.",
        "uk": None,
    },
]

LIMITS = [
    (
        "The record shows when a lasting change appeared in Sentinel-1 radar images. "
        "It does not show the cause, the cost, or who owns the building."
    ),
    (
        "Buildings below about 2,000 m² are too small for 10 m radar pixels; "
        "for them the result is always inconclusive."
    ),
    "A missed detection says nothing about whether damage occurred.",
    "The record supports photos, witness statements and official acts; it does not replace them.",
]

CREDITS = [
    "Contains modified Copernicus Sentinel data {year}",
    "Building outlines © OpenStreetMap contributors (ODbL)",
]

CONTEXT_OUTSIDE_UKRAINE = (
    " The fire detections (FIRMS) and news reports (VIINA) here cover"
    " Ukraine only, so there are none for this place."
)
CONTEXT_NOTE = (
    "Independent reports near this place, for orientation only; they say "
    "nothing about this building."
)


def verdict_entry(verdict):
    return next(item for item in VERDICTS if item["verdict"] == verdict)


def reason_sentence(phrases):
    """Reason phrases as one sentence body: joined, capital first."""
    text = "; ".join(phrases) or "no reason given"
    return text[0].upper() + text[1:]


def verdict_line(verdict, phrases=()):
    """The line under the headline; phrases fill inconclusive's."""
    return verdict_entry(verdict)["en"].format(reasons=reason_sentence(phrases))


def verdict_text(verdict, phrases=()):
    """Headline and line as one text: Result.verdict_text."""
    return f"{verdict_entry(verdict)['headline']}. {verdict_line(verdict, phrases)}"


def percent(share):
    """A share as a whole percent; under 1 and over 99 kept apart."""
    if share < 0.005:
        return "under 1 %"
    if share > 0.995:
        return "over 99 %"
    return f"{share:.0%}".replace("%", " %")


def damage_rows(damage):
    """
    Certificate rows for Result.damage, as [label, text]; none without.
    """
    if damage is None:
        return []
    if damage.probability is None:
        text = f"not computed: {damage.note}" if damage.note else "not computed"
    else:
        assumed = (
            "a claim is as likely real as not"
            if damage.prior == 0.5
            else f"{percent(damage.prior)} of claims are real"
        )
        text = (
            f"{percent(damage.probability)} ({percent(damage.probability_low)} to"
            f" {percent(damage.probability_high)}), assuming {assumed};"
            " a low value does not rule damage out"
        )
    rows = [["Damage probability", text]]
    if damage.changed_share is not None:
        rows.append(
            [
                "Changed area",
                f"{percent(damage.changed_share)} of {damage.building_cells} radar cells"
                f" of {damage.cell_m} m",
            ]
        )
    return rows


def damage_source(damage):
    """Where the damage probability comes from, or None without one."""
    if damage is None or damage.probability is None:
        return None
    return f'model "{damage.model}", fit on UNOSAT damage labels ({damage.calibration})'
