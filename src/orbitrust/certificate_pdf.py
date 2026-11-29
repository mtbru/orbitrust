"""
The OrbiTrust certificate of one result as a one-page A4 PDF.

Vector text in embedded Source Sans 3 and Source Serif 4 (Latin and
Cyrillic), the logo as vector paths, the QR code as vector squares.
The same result gives the same bytes: the creation date is the
record's issue time and nothing random goes in, so the file can be
hashed.

The PDF is a rendering of the result; the signed record is the
manifest (orbitrust.record). The QR code and the record id lead to it.

Block order, sizes and rules follow the layout spec of the
certificate (one A4 page; shrink steps when text runs long).
"""

import io
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime, time

import qrcode
from fpdf import FPDF

from orbitrust import config, texts, verdict
from orbitrust.certificate_chart import EvidenceChart

ASSETS = Path(__file__).resolve().parent / "assets"
FONTS = ASSETS / "fonts"
LOGO = ASSETS / "orbitrust-wordmark-light.svg"

PT = 25.4 / 72
PAGE_W, PAGE_H = 210.0, 297.0
TOP, SIDE, BOTTOM = 14.0, 18.0, 11.0
WIDTH = PAGE_W - 2 * SIDE
GAP = 3.6

INK = (0x17, 0x21, 0x2B)
MUTED = (0x57, 0x62, 0x6E)
RULE = (0xB9, 0xC1, 0xC9)
ACCENT = (0x1D, 0x4E, 0x6E)
WHITE = (255, 255, 255)
TONE = {
    "supported": (0x2C, 0x6A, 0x4D),
    "date_differs": (0x8A, 0x5A, 0x00),
    "not_detectable": MUTED,
    "inconclusive": MUTED,
}
HEADLINE_SIZE = 24

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()

NO_UKRAINIAN = "The Ukrainian text is not written yet; English below."

# Results may name the reference rule that judged the claim and carry
# notes on a decided verdict; both are optional and printed if present.
SAME_PASS = "same_pass"

QR_SIZE = 24.0
PICTURE_GAP = 4.0
# Least space between the last text line and the footer's rule.
FOOT_CLEARANCE = 0.5
# Ragged-right values may run this far into the gutter rather than wrap
# for a fraction of a millimetre.
OVERHANG = 0.5

# Shrink steps, applied in order until the page fits (layout spec); the
# name is always cut at two lines and more than four orbits always share
# one row.
STEPS = [
    {"picture": 40},
    {"picture": 34},
    {"picture": 28},
    {"picture": 22},
    {"picture": 0},
]


def file_name(record_id):
    """The download name of a record's certificate."""
    return f"orbitrust-certificate-{re.sub(r'[^A-Za-z0-9._-]', '_', record_id)}.pdf"


class Clock:
    """Readable dates in UTC and in the claim's local time."""

    def __init__(self, zone_name):
        self.zone = ZoneInfo(zone_name)
        self.place = zone_name.split("/")[-1].replace("_", " ")

    def day(self, moment, year=True):
        text = f"{moment.day} {MONTHS[moment.month - 1]}"
        return f"{text} {moment.year}" if year else text

    def span(self, first, last):
        """'18 Apr to 10 Jun 2024'; both years when they differ."""
        same = first.year == last.year
        return f"{self.day(first, year=not same)} to {self.day(last)}"

    def stamp(self, moment, local=True, weekday=False):
        moment = moment.astimezone(ZoneInfo("UTC"))
        text = f"{self.day(moment)}, {moment:%H:%M} UTC"
        if weekday:
            text = f"{WEEKDAYS[moment.weekday()]} {text}"
        if local:
            text += f" ({moment.astimezone(self.zone):%H:%M} {self.place} time)"
        return text

    def local_midnight(self, day):
        return datetime.combine(day, time(0), self.zone)


def thousands(value, lang):
    text = f"{value:,.0f}"
    return text.replace(",", " ") if lang == "uk" else text


def qr_matrix(url):
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    code.add_data(url)
    code.make()
    return code.get_matrix()


def logo_bytes():
    """The wordmark without its <title>, which fpdf2 warns about."""
    text = LOGO.read_text(encoding="utf-8")
    return re.sub(r"<title>.*?</title>", "", text).encode("utf-8")


def damage_rows(damage):
    """The damage probability as a number alone; no changed area."""
    rows = [row for row in texts.damage_rows(damage) if row[0] == "Damage probability"]
    for row in rows:
        row[1] = (
            "not computed" if damage.probability is None else texts.percent(damage.probability)
        )
    return rows


class Facts:
    """Everything printed, derived from the result; no layout here."""

    def __init__(self, result, lang, key_id):
        self.result = result
        self.lang = lang
        self.key_id = key_id
        parameters = result.method.parameters
        self.clock = Clock(str(parameters.get("claim_timezone", config.CLAIM_TIMEZONE)))
        self.bracket = result.brackets.all_track or result.brackets.same_track
        self.reasons = [verdict.REASON_TEXT.get(reason, reason) for reason in result.reasons]

    def headline(self):
        return texts.verdict_entry(self.result.verdict)["headline"]

    def issued(self):
        return self.clock.stamp(self.result.record.issued_utc, local=False)

    def notes(self):
        lines = list(self.result.warnings)
        if self.lang == "uk":
            lines.append(NO_UKRAINIAN)
        sentences = [line.strip().rstrip(".") for line in lines if line.strip()]
        sentences = [text[0].upper() + text[1:] for text in sentences]
        return ". ".join(sentences) + "." if sentences else ""

    def orbit_at(self, moment):
        for item in self.result.passes:
            if item.time_utc == moment:
                return item.rel_orbit
        return None

    def bracket_pass(self, moment):
        text = self.clock.stamp(moment, weekday=True)
        orbit = self.orbit_at(moment)
        return text if orbit is None else f"{text} · orbit {orbit}"

    def window_lines(self):
        rows = []
        if self.bracket is not None:
            rows.append(("Last pass without change", self.bracket_pass(self.bracket.from_utc)))
            rows.append(("First pass with lasting change", self.bracket_pass(self.bracket.to_utc)))
        return rows

    def stated(self):
        return self.clock.day(self.result.claimed.claimed_date)

    def building_rows(self):
        building = self.result.building
        rows = []
        if self.result.label:
            rows.append(("Name", self.result.label))
        rows.append(("Area", f"{thousands(building.area_m2, self.lang)} m²"))
        rows += [tuple(row) for row in damage_rows(getattr(self.result, "damage", None))]
        return rows

    def evidence_rows(self):
        result = self.result
        clock = self.clock
        used = [item for item in result.passes if item.valid] or result.passes
        rows = []
        if used:
            platforms = ", ".join(sorted({item.platform for item in used}))
            first = min(item.time_utc for item in used)
            last = max(item.time_utc for item in used)
            rows.append(
                (
                    "Passes",
                    f"{len(used)} Sentinel-1 passes ({platforms}), {clock.span(first, last)}",
                )
            )
        reference = getattr(result, "reference", None)
        if reference and str(reference).replace("-", "_") != SAME_PASS:
            rows.append(("Reference", str(reference).replace("_", " ")))
        if result.verdict == "inconclusive" and self.reasons:
            rows.append(("Reasons", "; ".join(self.reasons)))
        notes = getattr(result, "notes", None)
        if notes:
            rows.append(("Notes", "; ".join(str(note) for note in notes)))
        return rows

    def check_rows(self):
        record_ref = self.result.record
        rows = [("Record", self.result.record_id)]
        if record_ref.signed and self.key_id:
            stamp = (
                "timestamp token present"
                if record_ref.timestamped
                else "no timestamp token in this record"
            )
            rows.append(("Signature", f"Ed25519, key {self.key_id}; {stamp}"))
        if record_ref.verify_url:
            rows.append(("Address", record_ref.verify_url))
        return rows

    def credits(self):
        year = self.result.claimed.claimed_date.year
        return ". ".join(line.format(year=year) for line in texts.CREDITS) + "."

    def pictures(self):
        order = ["radar_before", "radar_after", "optical_before", "optical_after"]
        found = {image.kind: image for image in self.result.images}
        return [found[kind] for kind in order if kind in found]


class Sheet:
    """One layout attempt on a fresh document."""

    def __init__(self, facts, step, images):
        self.facts = facts
        self.step = step
        self.images = images
        self.label_w = 46.0 if facts.lang == "uk" else 37.0
        pdf = FPDF(unit="mm", format="A4")
        pdf.set_auto_page_break(False)
        pdf.set_margins(SIDE, TOP, SIDE)
        pdf.c_margin = 0
        pdf.add_font("sans", "", str(FONTS / "SourceSans3-Regular.ttf"))
        pdf.add_font("sans", "B", str(FONTS / "SourceSans3-Semibold.ttf"))
        pdf.add_font("serif", "B", str(FONTS / "SourceSerif4-Semibold.ttf"))
        pdf.set_creation_date(facts.result.record.issued_utc)
        pdf.set_title(f"OrbiTrust certificate {facts.result.record_id}")
        pdf.set_author("OrbiTrust")
        pdf.set_creator("OrbiTrust")
        pdf.set_producer("OrbiTrust")
        pdf.set_lang(facts.lang)
        pdf.add_page()
        self.pdf = pdf

    # text helpers

    def font(self, family, style, size, colour=INK):
        self.pdf.set_font(family, style, size)
        self.pdf.set_text_color(*colour)

    def lines(self, text, width):
        return self.pdf.multi_cell(width, 1, text, dry_run=True, output="LINES")

    def text(self, x, y, width, text, size, leading, family="sans", style="", colour=INK):
        """Wrapped text from the top-left; returns its height in mm."""
        self.font(family, style, size, colour)
        height = leading * PT
        self.pdf.set_xy(x, y)
        self.pdf.multi_cell(width, height, text, align="L", new_x="LEFT", new_y="NEXT")
        return self.pdf.get_y() - y

    def rows(self, x, y, label_w, width, rows, gap=0.0, mono=()):
        """Label and value rows; returns the height."""
        top = y
        for label, value in rows:
            label_h = self.text(x, y, label_w, label, 8.5, 12.9, colour=MUTED)
            value_x = x + label_w + 2
            value_w = width - label_w - 2
            if label in mono:
                value_h = self.mono(value_x, y + 0.5, value_w, value)
            else:
                style = "B" if label in ("Record",) else ""
                value_h = self.text(value_x, y, value_w + OVERHANG, value, 9.5, 12.9, style=style)
            y += max(label_h, value_h) + gap
        return y - top

    def mono(self, x, y, width, text):
        """Courier 8/10.4, wrapping anywhere."""
        self.pdf.set_font("Courier", "", 8)
        self.pdf.set_text_color(*INK)
        per_line = max(1, int(width / self.pdf.get_string_width("M")))
        parts = [text[i : i + per_line] for i in range(0, len(text), per_line)] or [""]
        height = 10.4 * PT
        for number, part in enumerate(parts):
            self.pdf.set_xy(x, y + number * height)
            self.pdf.cell(width, height, part)
        return len(parts) * height

    def rule(self, y, colour=RULE, weight=0.25):
        self.pdf.set_draw_color(*colour)
        self.pdf.set_line_width(weight)
        self.pdf.line(SIDE, y, SIDE + WIDTH, y)

    def heading(self, x, y, text):
        self.font("sans", "B", 9)
        self.pdf.set_xy(x, y)
        self.pdf.cell(text=text)
        return 9 * 1.2 * PT + 1.2

    # blocks

    def header(self, y):
        pdf = self.pdf
        pdf.image(io.BytesIO(logo_bytes()), x=SIDE, y=y, h=7)
        self.font("sans", "B", 10)
        title = "Certificate"
        sub = f"Record {self.facts.result.record_id} · issued {self.facts.issued()}"
        line_two = y + 7 - 10.4 * PT
        pdf.set_xy(SIDE, line_two - 13 * PT)
        pdf.cell(WIDTH, 13 * PT, title, align="R")
        self.font("sans", "", 8, MUTED)
        pdf.set_xy(SIDE, line_two)
        pdf.cell(WIDTH, 10.4 * PT, sub, align="R")
        rule_y = y + 7 + 2.6
        self.rule(rule_y, INK, 0.35)
        return rule_y + 0.35 - y

    def note(self, y):
        text = self.facts.notes()
        pad_x, pad_y = 2.0, 0.9
        self.font("sans", "B", 8.5)
        lead = "Note: "
        lead_w = self.pdf.get_string_width(lead)
        height = self.text(
            SIDE + pad_x + lead_w, y + pad_y, WIDTH - 2 * pad_x - lead_w, text, 8.5, 11.6
        )
        self.font("sans", "B", 8.5)
        self.pdf.set_xy(SIDE + pad_x, y + pad_y)
        self.pdf.cell(lead_w, 11.6 * PT, lead)
        box = height + 2 * pad_y
        self.pdf.set_draw_color(*INK)
        self.pdf.set_line_width(0.25)
        self.pdf.rect(SIDE, y, WIDTH, box)
        return box

    def sign(self, x, y, size, kind):
        pdf = self.pdf
        tone = TONE[kind]
        pdf.set_fill_color(*tone)
        pdf.set_draw_color(*tone)
        pdf.set_line_width(0.5)
        if kind == "supported":
            pdf.ellipse(x, y, size, size, style="F")
        elif kind == "date_differs":
            pdf.polygon([(x, y + size), (x + size / 2, y), (x + size, y + size)], style="F")
        elif kind == "not_detectable":
            inset = 0.25
            pdf.ellipse(x + inset, y + inset, size - 2 * inset, size - 2 * inset, style="D")
        else:
            inset = 0.35
            middle = size / 2
            pdf.polygon(
                [
                    (x + middle, y + inset),
                    (x + size - inset, y + middle),
                    (x + middle, y + size - inset),
                    (x + inset, y + middle),
                ],
                style="D",
            )

    def finding(self, y):
        result = self.facts.result
        self.sign(SIDE, y + 2.2, 4, result.verdict)
        self.font("serif", "B", HEADLINE_SIZE, TONE[result.verdict])
        self.pdf.set_xy(SIDE + 6, y)
        self.pdf.cell(h=8, text=self.facts.headline())
        return 8

    def strip(self, y):
        """The result page's chart, the window's passes, the date."""
        facts = self.facts
        bottom = y + EvidenceChart(self, y).draw() + 1.6
        rows = facts.window_lines() + [("Date", facts.stated())]
        for label, value in rows:
            label_h = self.text(SIDE, bottom, self.label_w, label, 8.5, 12.9, colour=MUTED)
            style = "" if label == "Date" else "B"
            value_h = self.text(
                SIDE + self.label_w + 2,
                bottom,
                WIDTH - self.label_w - 2,
                value,
                9.5,
                12.9,
                style=style,
            )
            bottom += max(label_h, value_h)
        return bottom - y

    def columns(self, y):
        column = (WIDTH - 6) / 2
        heights = []
        for number, (title, rows) in enumerate(
            [
                ("Building", self.facts.building_rows()),
                ("Data", self.facts.evidence_rows()),
            ]
        ):
            x = SIDE + number * (column + 6)
            head = self.heading(x, y, title)
            if title == "Building":
                rows = [
                    (label, self.cut(value, column - 24, 9.5) if label == "Name" else value)
                    for label, value in rows
                ]
            heights.append(head + self.rows(x, y + head, 22, column, rows, gap=0.7))
        return max(heights)

    def cut(self, text, width, size, most=2):
        """The text, cut with an ellipsis to at most `most` lines."""
        self.pdf.set_font("sans", "", size)
        lines = self.lines(text, width)
        if len(lines) <= most:
            return text
        kept = " ".join(lines[:most])
        while kept and len(self.lines(kept + "…", width)) > most:
            kept = kept[:-1]
        return kept.rstrip(" ,;") + "…"

    def pictures(self, y):
        size = self.step["picture"]
        pictures = [image for image in self.facts.pictures() if self.images(image.name)]
        if not size or not pictures:
            return None
        caption_h = 0.0
        column = (WIDTH - 3 * PICTURE_GAP) / 4
        for number, image in enumerate(pictures[:4]):
            x = SIDE + number * (column + PICTURE_GAP)
            data = self.images(image.name)
            self.pdf.image(io.BytesIO(data), x=x, y=y, w=size, h=size)
            caption = self.cut(image.title, column, 7.5)
            height = self.text(x, y + size + 1, column, caption, 7.5, 9.4, colour=MUTED)
            caption_h = max(caption_h, height)
        return size + 1 + caption_h

    def check(self, y):
        self.rule(y)
        top = y + 3.2
        matrix = qr_matrix(self.facts.result.record.verify_url or self.facts.result.record_id)
        module = QR_SIZE / len(matrix)
        self.pdf.set_fill_color(0, 0, 0)
        for row, cells in enumerate(matrix):
            column = 0
            while column < len(cells):
                if not cells[column]:
                    column += 1
                    continue
                end = column
                while end < len(cells) and cells[end]:
                    end += 1
                self.pdf.rect(
                    SIDE + column * module,
                    top + row * module,
                    (end - column) * module,
                    module,
                    style="F",
                )
                column = end
        x = SIDE + QR_SIZE + 6
        width = WIDTH - QR_SIZE - 6
        height = self.rows(x, top, 22, width, self.facts.check_rows(), gap=0.5, mono=("Address",))
        return 3.2 + max(QR_SIZE, height)

    def footer(self):
        pdf = self.pdf
        line_h = 7.5 * 1.3 * PT
        credits = self.facts.credits()
        self.font("sans", "", 7.5, MUTED)
        page = "Page 1 of 1"
        page_w = pdf.get_string_width(page)
        lines = self.lines(credits, WIDTH - page_w - 6)
        height = len(lines) * line_h
        top = PAGE_H - BOTTOM - height
        self.rule(top - 1.6)
        self.text(SIDE, top, WIDTH - page_w - 6, credits, 7.5, 7.5 * 1.3, colour=MUTED)
        self.font("sans", "", 7.5, MUTED)
        pdf.set_xy(SIDE, top)
        pdf.cell(WIDTH, line_h, page, align="R")
        return top - 1.6

    # page

    def build(self):
        y = TOP
        y += self.header(y) + GAP
        if self.facts.notes():
            y += self.note(y - 1.2) - 1.2 + GAP
        y += self.finding(y) + GAP
        y += self.strip(y) + GAP
        y += self.columns(y) + GAP
        pictures = self.pictures(y)
        if pictures:
            y += pictures + GAP
        y += self.check(y)
        floor = self.footer()
        if y > floor - FOOT_CLEARANCE:
            raise Overflow("page")
        return bytes(self.pdf.output())


class Overflow(Exception):
    """The content does not fit at this shrink step."""


def layout(result, lang="en", key_id=None, images=None):
    """
    The certificate as PDF bytes, the shrink step used, and whether the
    content fits the page (it is cut at the bottom margin if not).

    key_id is the record's issuer key id (manifest "issuer_key_id"); the
    signature row is left out without it. images(name) returns the PNG
    bytes of a result picture, or None.
    """
    images = images or (lambda name: None)
    cache = {}

    def picture(name):
        if name not in cache:
            cache[name] = images(name)
        return cache[name]

    facts = Facts(result, "uk" if lang == "uk" else "en", key_id)
    for number, step in enumerate(STEPS):
        sheet = Sheet(facts, step, picture)
        try:
            return sheet.build(), number, True
        except Overflow:
            continue
    return bytes(sheet.pdf.output()), len(STEPS) - 1, False


def render(result, lang="en", key_id=None, images=None):
    """The certificate as PDF bytes (see layout)."""
    return layout(result, lang, key_id, images)[0]
