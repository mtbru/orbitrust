"""The result page's chart on the certificate: its words and rules."""

from datetime import datetime, timezone
from types import SimpleNamespace

from orbitrust import certificate_chart as chart
from orbitrust import certificate_pdf
from orbitrust.contracts import Result
from orbitrust.service.mock import load

from test_certificate_pdf import pdf_text


def example(**changes):
    return Result.model_validate(load("result") | changes)


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


def test_window_days_as_on_the_page():
    assert chart.window_days(utc(2024, 5, 24, 15), utc(2024, 5, 29, 15)) == "24 – 29 May"
    assert chart.window_days(utc(2024, 5, 28), utc(2024, 6, 2)) == "28 May – 2 Jun"


def test_score_scale_and_numbers():
    assert chart.score_top(12.3) == 16
    assert chart.score_top(0) == 1
    assert [chart.number(v) for v in (0, 2.5, 4.0, 0.25)] == ["0", "2.5", "4", "0.25"]


def test_marks_by_what_the_pass_showed():
    def look(state, lasting=False):
        return chart.look_of(SimpleNamespace(state=state, lasting=lasting))

    assert look("changed", lasting=True) == "disc"
    assert look("clean") == "ring"
    assert look("unclear") == "unclear"
    assert look("changed") == "unclear"
    assert look("thin") == "tick" and look("invalid") == "tick"


def test_the_chart_prints_the_pages_labels():
    data, _, fits = certificate_pdf.layout(example(), "en", "abc")
    text = " ".join(pdf_text(data).split())
    assert fits
    for words in ["change score", "stated date", "this building", "24 – 29 May"]:
        assert words in text, words
    assert "99 % confidence band" in text
    for gone in ["Orbit 43", "window: 5 days", "window in which"]:
        assert gone not in text, gone
