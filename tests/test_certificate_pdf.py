"""
The certificate PDF: readable wording, optional fields, one page.
"""

import re

import pytest

from orbitrust import certificate_pdf
from orbitrust.contracts import Result
from orbitrust.service import common
from orbitrust.service.mock import load

URL = "/api/results/demo-0001/certificate.pdf"
ISO_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


def example(**changes):
    return Result.model_validate(load("result") | changes)


def pages(data):
    return len(re.findall(rb"/Type /Page\b", data))


def test_mock_example_keeps_its_pictures():
    result = example()
    pictures = {image.name: common.placeholder_png(300, 300, "x") for image in result.images}
    _, step, fits = certificate_pdf.layout(result, "en", "abc", pictures.get)
    assert fits
    assert certificate_pdf.STEPS[step]["picture"] > 0


def test_finding_and_dates_are_readable():
    facts = certificate_pdf.Facts(example(), "en", "abc")
    printed = [facts.headline(), facts.issued(), facts.stated()]
    printed += [value for _, value in facts.window_lines()]
    printed += [value for _, value in facts.building_rows() + facts.evidence_rows()]
    for text in printed:
        assert not ISO_TIME.search(text), text
    assert facts.headline() == "Date supported"
    assert facts.stated() == "25 May 2024"
    assert facts.window_lines()[0] == (
        "Last pass without change",
        "Fri 24 May 2024, 15:21 UTC (18:21 Kyiv time) · orbit 43",
    )


def test_signature_row_only_with_a_key_id():
    with_key = dict(certificate_pdf.Facts(example(), "en", "3f9a1c0e").check_rows())
    assert with_key["Signature"] == "Ed25519, key 3f9a1c0e; timestamp token present"
    untimed = example().model_copy(deep=True)
    untimed.record.timestamped = False
    without = dict(certificate_pdf.Facts(untimed, "en", "3f9a1c0e").check_rows())
    assert without["Signature"] == "Ed25519, key 3f9a1c0e; no timestamp token in this record"
    assert "Signature" not in dict(certificate_pdf.Facts(example(), "en", None).check_rows())


@pytest.mark.parametrize(
    "verdict", ["supported", "date_differs", "not_detectable", "inconclusive"]
)
def test_every_verdict_fits_one_page(verdict):
    changes = {"verdict": verdict, "reasons": ["too_small"] if verdict == "inconclusive" else []}
    if verdict in ("not_detectable", "inconclusive"):
        changes["brackets"] = {"all_track": None, "same_track": None}
    data, _, fits = certificate_pdf.layout(example(**changes))
    assert fits
    assert pages(data) == 1


def test_long_cyrillic_name_still_one_page():
    label = "Склад, вулиця Героїв Праці, будинок 9А, Київський район, Харків " * 4
    data, _, fits = certificate_pdf.layout(example(label=label, warnings=[]), "uk", "abc")
    assert fits
    assert pages(data) == 1


def test_optional_reference_and_notes():
    plain = dict(certificate_pdf.Facts(example(), "en", None).evidence_rows())
    assert "Reference" not in plain and "Notes" not in plain

    result = example().model_copy(update={"reference": "own_history", "notes": ["one", "two"]})
    rows = dict(certificate_pdf.Facts(result, "en", None).evidence_rows())
    assert rows["Reference"] == "own history"
    assert rows["Notes"] == "one; two"

    same = example().model_copy(update={"reference": "same-pass"})
    assert "Reference" not in dict(certificate_pdf.Facts(same, "en", None).evidence_rows())


def test_inconclusive_keeps_its_reasons_in_the_data():
    result = example(verdict="inconclusive", reasons=["change_before", "too_few_passes"])
    facts = certificate_pdf.Facts(result, "en", None)
    assert facts.headline() == "Inconclusive"
    assert dict(facts.evidence_rows())["Reasons"] == (
        "the building already changed before the test period;"
        " too few radar passes after the claimed date"
    )


def test_building_rows_are_the_numbers_alone():
    rows = dict(certificate_pdf.Facts(example(), "en", None).building_rows())
    assert "Outline" not in rows and "Outline area" not in rows
    assert rows["Area"] == "11,199 m²"
    assert rows["Damage probability"] == "99 %"


REMOVED = [
    "A record of what Sentinel-1 radar passes show at one building",
    "this is not an official decision on a claim",
    "The building changed in the window below",
    "No lasting change at this sensitivity",
    "Outline",
    "Compared with",
    "Method",
    "Probability",
    "Check this record",
    "Scan the code or open the address",
    "The record proves who issued it",
    "Limits",
    "It does not decide a claim and never rejects one",
    "A missed detection says nothing",
    "With 2 days' tolerance",
    "Position",
    "Changed area",
    "Orbits",
    "Date-of-Loss",
    "comparison places",
]


def pdf_text(data):
    import pypdfium2

    document = pypdfium2.PdfDocument(data)
    return "\n".join(page.get_textpage().get_text_range() for page in document)


@pytest.mark.parametrize(
    "verdict", ["supported", "date_differs", "not_detectable", "inconclusive"]
)
def test_removed_words_are_not_printed(verdict):
    changes = {"verdict": verdict, "reasons": ["too_small"] if verdict == "inconclusive" else []}
    data, _, fits = certificate_pdf.layout(example(**changes), "en", "abc")
    text = " ".join(pdf_text(data).split())
    assert fits
    assert texts_headline(verdict) in text
    for words in REMOVED:
        assert words not in text, words


def texts_headline(verdict):
    from orbitrust import texts

    return texts.verdict_entry(verdict)["headline"]
