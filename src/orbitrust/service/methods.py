"""
The detection methods a claim may name: every registered scorer, with a
label and whether it can run on this machine.

A scorer that cannot be built here (torch or weights missing) is listed
as unavailable with the reason, so the front end can show it greyed out
and a claim that names it gets a clear refusal instead of a failed job.
"""

import inspect
import threading

from orbitrust import scoring
from orbitrust.config import settings
from orbitrust.contracts import ScorerInfo, ScorerList

# Short labels for the switch; a scorer missing here shows its name.
LABELS = {
    "departure": "Departure (classical)",
    "departure_all": "Departure, all cells",
    "departure_half": "Departure, top half",
    "departure_meanstd": "Departure, mean and std",
    "departure_medstd": "Departure, median and std",
    "departure_meanmad": "Departure, mean and MAD",
    "departure_rss": "Departure, VV and VH as RMS",
    "departure_drop": "Departure, drops only",
    "departure_vv": "Departure, VV only",
    "departure_smooth": "Departure, smoothed 90 m",
    "departure_pooled": "Departure, pooled spread",
    "logratio": "Log ratio (dB change)",
    "bright": "Brightest pixel loss",
    "pixel": "Departure per pixel",
    "cnn_c12": "CNN, destroyed and severe",
    "cnn_c14": "CNN, all damage classes",
    "cnn_s1_size": "CNN with change size",
    "departure_cnn": "Departure + CNN (rank average)",
    "vision": "Vision CNN (Siamese)",
}
# Descriptions where the class docstring says too little for a claimant.
DESCRIPTIONS = {
    "departure": (
        "How far each pass departs from the building's own normal (median and MAD of"
        " the earlier passes of its track, the larger of VV and VH, top quarter of"
        " cells), ranked among 300 look-alike patches; the recommended method."
    ),
}
LEARNED_MODULES = ["orbitrust.scorers.learned_cnn", "orbitrust.scorers.vision"]

lock = threading.Lock()
built = {}


class Unavailable(Exception):
    """The named method is registered but cannot run on this machine."""


def kind_of(cls):
    return "learned" if cls.__module__ in LEARNED_MODULES else "classical"


def description_of(cls):
    if cls.name in DESCRIPTIONS:
        return DESCRIPTIONS[cls.name]
    text = inspect.getdoc(cls) or ""
    return " ".join(text.split("\n\n")[0].split())


def scorer(name):
    """
    The scorer of that name, built once per process.

    Raises KeyError for an unknown name and Unavailable (with the
    reason) for one that cannot be built here.
    """
    import orbitrust.scorers  # noqa: F401 — side-effect: populates SCORERS

    if name not in scoring.SCORERS:
        raise KeyError(f"unknown method {name!r}; known: {sorted(scoring.SCORERS)}")
    with lock:
        if name not in built:
            try:
                built[name] = scoring.SCORERS[name]()
            except Exception as error:
                built[name] = Unavailable(f"{type(error).__name__}: {error}")
        found = built[name]
    if isinstance(found, Unavailable):
        raise Unavailable(f"method {name!r} cannot run on this service: {found}")
    return found


def check(name):
    """Refuse a claim's method early; None means the service default."""
    if name is None:
        return
    try:
        scorer(name)
    except KeyError as error:
        raise ValueError(error.args[0]) from None


def listing():
    """All registered scorers: default, then classical, learned."""
    import orbitrust.scorers  # noqa: F401

    default = settings().scorer
    out = []
    for name, cls in scoring.SCORERS.items():
        try:
            scorer(name)
            available, reason = True, None
        except Unavailable as error:
            available, reason = False, str(error).split(": ", 1)[-1]
        out.append(
            ScorerInfo(
                name=name,
                label=LABELS.get(name, name),
                kind=kind_of(cls),
                description=description_of(cls),
                available=available,
                reason=reason,
            )
        )
    out.sort(key=lambda item: (item.name != default, item.kind != "classical", item.label))
    return ScorerList(default=default, scorers=out)
