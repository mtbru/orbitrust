"""Per-AOI config: label file names + pre/post imagery windows."""

# All 18 UNOSAT AOIs.
ALL_AOIS = [f"UKR{i}" for i in range(1, 19)]

# MVP set used for the 3-AOI pipeline evaluated in the initial deliverables.
# The overnight run expands to ALL_AOIS.
MVP_AOIS = ["UKR1", "UKR2", "UKR6"]

# Pre windows (shared): pre-invasion S1 Oct-Feb, cloud-free S2 summer 2021.
S1_PRE = ("2021-10-01", "2022-02-20")
S2_PRE = ("2021-06-01", "2021-09-30")

# Post windows per AOI: day after latest UNOSAT assessment + 60 days.
# Computed from unosat_labels.geojson date column.
POST_WINDOWS = {
    "UKR1":  {"s1": ("2022-05-13", "2022-07-11"), "s2": ("2022-05-13", "2022-07-11")},
    "UKR2":  {"s1": ("2022-04-01", "2022-05-30"), "s2": ("2022-04-01", "2022-05-30")},
    "UKR3":  {"s1": ("2022-09-22", "2022-11-20"), "s2": ("2022-09-22", "2022-11-20")},
    "UKR4":  {"s1": ("2022-05-31", "2022-07-29"), "s2": ("2022-05-31", "2022-07-29")},
    "UKR5":  {"s1": ("2022-09-21", "2022-11-19"), "s2": ("2022-09-21", "2022-11-19")},
    "UKR6":  {"s1": ("2022-04-29", "2022-06-27"), "s2": ("2022-04-29", "2022-06-27")},
    "UKR7":  {"s1": ("2022-10-18", "2022-12-16"), "s2": ("2022-10-18", "2022-12-16")},
    "UKR8":  {"s1": ("2022-05-03", "2022-07-01"), "s2": ("2022-05-03", "2022-07-01")},
    "UKR9":  {"s1": ("2022-03-17", "2022-05-15"), "s2": ("2022-03-17", "2022-05-15")},
    "UKR10": {"s1": ("2022-07-22", "2022-09-19"), "s2": ("2022-07-22", "2022-09-19")},
    "UKR11": {"s1": ("2022-07-08", "2022-09-05"), "s2": ("2022-07-08", "2022-09-05")},
    "UKR12": {"s1": ("2022-07-09", "2022-09-06"), "s2": ("2022-07-09", "2022-09-06")},
    "UKR13": {"s1": ("2022-03-26", "2022-05-24"), "s2": ("2022-03-26", "2022-05-24")},
    "UKR14": {"s1": ("2022-07-25", "2022-09-22"), "s2": ("2022-07-25", "2022-09-22")},
    "UKR15": {"s1": ("2022-03-26", "2022-05-24"), "s2": ("2022-03-26", "2022-05-24")},
    "UKR16": {"s1": ("2022-10-15", "2022-12-13"), "s2": ("2022-10-15", "2022-12-13")},
    "UKR17": {"s1": ("2022-06-30", "2022-08-28"), "s2": ("2022-06-30", "2022-08-28")},
    "UKR18": {"s1": ("2022-08-03", "2022-10-01"), "s2": ("2022-08-03", "2022-10-01")},
}

# Holdout AOIs for the full-dataset model evaluation.
#   UKR5 Avdiivka  (Donetsk front line, late 2022)
#   UKR6 Chernihiv (northern siege, spring 2022) — same holdout as the MVP
#   UKR17 Kremenchuk (held out for a second industrial demo, 2022-06 strike)
HOLDOUT_AOIS = ["UKR5", "UKR6", "UKR17"]

# AOIs dropped entirely from training AND evaluation.
# UKR7 Kharkiv assessments span 2022-04 .. 2022-10 (6 months); our single
# post-image window can't honestly align with per-label state, which polluted
# training and produced ROC-AUC 0.42 on the first full run. Fixing this
# requires a per-assessment-date pipeline we don't have time for.
EXCLUDE_AOIS = ["UKR7"]

S2_BANDS = ["B02", "B03", "B04", "B08", "B8A", "B11", "B12", "SCL"]
S1_BANDS = ["VV", "VH"]
