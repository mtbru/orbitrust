"""
The result page's evidence chart, drawn into the certificate PDF.

The same picture as web/src/components/EvidenceChart.tsx: the building's
change score per radar pass against the band of its comparison places,
the window between the two passes that bound the change with its dates
on the time axis, the stated date, the labels placed clear of marks and
lines, and the key under the axis. Measures are the page's px; one px is
PX mm here, so its 11.5 px text prints at 7.5 pt. Nothing interactive.
"""

import math
from datetime import datetime, timedelta, timezone

PT = 25.4 / 72
FONT_PT = 7.5
PX = FONT_PT * PT / 11.5  # mm per page px

HEIGHT = 480  # the chart's box in px; the width is the certificate's text width
LEFT = 46
RIGHT = 16
TOP = 30
AXIS_FROM_BOTTOM = 44
ZERO_ABOVE_AXIS = 10
SCALE_BELOW_TOP = 12
SCORE_NUMBERS_X = 38
SCORE_STEPS = 4
PAD_DAYS = 3
DRAWN_DAYS = 45
MARK_R = 4.5
MARK_R_DENSE = 3.5
DENSE_FROM = 24
WINDOW_BAR = 4
STATED_TOP = 22
TICK_EDGE = 14
WINDOW_LABEL_CLEAR = 62
WINDOW_LABEL_INSET = 36
KEY_BELOW_AXIS = 36
KEY_GAP = 20
LABEL_CLEAR = 3
STATED_ROOM = 80
SCORE_LABEL_GAP = 16
HALO = 4
BAND_WORDS = "99 % confidence band"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

INK = (0x17, 0x21, 0x2B)
MUTED = (0x57, 0x62, 0x6E)
WHITE = (255, 255, 255)
GRID = (0xE1, 0xE5, 0xE9)
BAND = (0xDF, 0xE3, 0xE8)
ACCENT = (0x1D, 0x4E, 0x6E)
WINDOW = (230, 236, 239)  # rgb(29 78 110 / 0.11) on white


def look_of(item):
    """disc (lasting change), ring (none), unclear, tick (unusable)."""
    if item.state in ("thin", "invalid"):
        return "tick"
    if item.lasting:
        return "disc"
    if item.state == "clean":
        return "ring"
    return "unclear"


def has_score(item):
    return item.score is not None and look_of(item) != "tick"


def score_top(most):
    """0 to a round top in SCORE_STEPS steps that covers `most`."""
    if not most > 0:
        return 1
    raw = most / SCORE_STEPS
    power = 10 ** math.floor(math.log10(raw))
    steps = [m * power for m in (1, 2, 2.5, 4, 5, 10)]
    step = next((s for s in steps if s >= raw - 1e-9), 10 * power)
    return step * SCORE_STEPS


def number(value):
    """A grid number as the page prints it: two decimals at most."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def day_name(moment):
    return f"{moment.day} {MONTHS[moment.month - 1]}"


def window_days(start, end):
    """The window's UTC days: "24 – 29 May", "28 May – 2 Jun"."""
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day} – {day_name(end)}"
    return f"{day_name(start)} – {day_name(end)}"


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def crosses(box, points):
    """Does the polyline run through the box (sampled every 2 px)?"""
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if max(x0, x1) < box[0] or min(x0, x1) > box[2]:
            continue
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / 2))
        for k in range(steps + 1):
            px = x0 + (x1 - x0) * k / steps
            py = y0 + (y1 - y0) * k / steps
            if box[0] <= px <= box[2] and box[1] <= py <= box[3]:
                return True
    return False


def edge_at(points, start, end, pick):
    """Highest (pick=min) or lowest (max) y of a polyline in a span."""

    def at(px):
        if px <= points[0][0]:
            return points[0][1]
        for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
            if px <= x1:
                return y1 if x1 == x0 else y0 + (y1 - y0) * (px - x0) / (x1 - x0)
        return points[-1][1]

    inner = [py for px, py in points if start < px < end]
    return pick([at(start), at(end), *inner])


def utc(moment):
    return moment.astimezone(timezone.utc)


class EvidenceChart:
    """One chart on a certificate sheet, its top at y."""

    def __init__(self, sheet, y, left_mm=None, width_mm=None):
        from orbitrust import certificate_pdf as page

        self.pdf = sheet.pdf
        self.result = sheet.facts.result
        self.left_mm = page.SIDE if left_mm is None else left_mm
        self.top_mm = y
        self.w = (page.WIDTH if width_mm is None else width_mm) / PX
        self.h = HEIGHT

    # drawing in page px

    def at(self, x, y):
        return self.left_mm + x * PX, self.top_mm + y * PX

    def line(self, x0, y0, x1, y1, colour, width):
        self.pdf.set_draw_color(*colour)
        self.pdf.set_line_width(width * PX)
        self.pdf.line(*self.at(x0, y0), *self.at(x1, y1))

    def rect(self, x, y, w, h, colour):
        self.pdf.set_fill_color(*colour)
        self.pdf.rect(*self.at(x, y), w * PX, h * PX, style="F")

    def polygon(self, points, colour):
        self.pdf.set_fill_color(*colour)
        self.pdf.polygon([self.at(x, y) for x, y in points], style="F")

    def polyline(self, points, colour, width):
        pdf = self.pdf
        pdf.set_draw_color(*colour)
        pdf.set_line_width(width * PX)
        pdf.polyline([self.at(px, py) for px, py in points], style="D")

    def circle(self, x, y, r, fill, stroke=None, width=1.5):
        pdf = self.pdf
        cx, cy = self.at(x, y)
        radius = r * PX
        pdf.set_fill_color(*fill)
        if stroke is None:
            pdf.ellipse(cx - radius, cy - radius, 2 * radius, 2 * radius, style="F")
            return
        pdf.set_draw_color(*stroke)
        pdf.set_line_width(width * PX)
        pdf.ellipse(cx - radius, cy - radius, 2 * radius, 2 * radius, style="DF")

    def font(self, bold):
        self.pdf.set_font("sans", "B" if bold else "", FONT_PT)

    def width_of(self, text, bold=False):
        self.font(bold)
        return self.pdf.get_string_width(text) / PX

    def write(self, x, y, text, colour=INK, bold=False, anchor="start", halo=False):
        """Text with its baseline at y; anchor start, middle or end."""
        pdf = self.pdf
        width = self.width_of(text, bold)
        left = x - {"start": 0, "middle": width / 2, "end": width}[anchor]
        mx, my = self.at(left, y)
        if halo:
            # white copies around the text: the page's 4 px halo
            pdf.set_text_color(*WHITE)
            reach = HALO / 2 * PX
            for k in range(16):
                angle = math.pi * k / 8
                pdf.text(mx + reach * math.cos(angle), my + reach * math.sin(angle), text)
        pdf.set_text_color(*colour)
        pdf.text(mx, my, text)

    def mark(self, look, x, y, r):
        if look == "disc":
            self.circle(x, y, r, INK, WHITE)
            return
        self.circle(x, y, r, WHITE, INK)
        if look == "unclear":
            half = [(x + r * math.cos(a), y - r * math.sin(a)) for a in half_turn()]
            self.polygon(half, INK)

    # the chart

    def draw(self):
        """Draw the chart; return its height in mm."""
        result = self.result
        W, H = self.w, self.h
        axis_y = H - AXIS_FROM_BOTTOM
        stated = datetime.combine(result.claimed.claimed_date, datetime.min.time(), timezone.utc)
        cut = stated - timedelta(days=DRAWN_DAYS)
        passes = sorted(result.passes, key=lambda item: item.time_utc)
        drawn = [item for item in passes if utc(item.time_utc) >= cut]
        if not result.passes:
            return 0.0

        claimed_from = utc(result.claimed.from_utc)
        claimed_to = utc(result.claimed.to_utc)
        times = [utc(item.time_utc) for item in drawn]
        t0 = min([*times, claimed_from]) - timedelta(days=PAD_DAYS)
        t1 = max([*times, claimed_to]) + timedelta(days=PAD_DAYS)
        span = (t1 - t0).total_seconds()

        def x(moment):
            return LEFT + (utc(moment) - t0).total_seconds() / span * (W - LEFT - RIGHT)

        values = [0.0]
        for item in drawn:
            values.append(item.score or 0.0)
            values.append(item.neighbours.p99 if item.neighbours else 0.0)
        top = score_top(max(values))
        zero_y = axis_y - ZERO_ABOVE_AXIS

        def y(value):
            return zero_y - value / top * (zero_y - TOP - SCALE_BELOW_TOP)

        r = MARK_R_DENSE if len(drawn) > DENSE_FROM else MARK_R
        window = result.brackets.all_track if result.brackets else None
        wa = x(window.from_utc) if window else 0
        wb = x(window.to_utc) if window else 0

        # the window: a band to the axis, a bar on its top edge
        if window:
            self.rect(wa, TOP, wb - wa, axis_y - TOP, WINDOW)
            self.rect(wa, TOP - WINDOW_BAR, wb - wa, WINDOW_BAR, ACCENT)

        # grid and score axis; a low chart numbers every other line
        every_other = y(0) - y(top / SCORE_STEPS) < SCORE_LABEL_GAP
        for step in range(SCORE_STEPS + 1):
            value = top / SCORE_STEPS * step
            self.line(LEFT, y(value), W - RIGHT, y(value), GRID, 1)
            if not every_other or step % 2 == 0:
                self.write(SCORE_NUMBERS_X, y(value) + 4, number(value), MUTED, anchor="end")
        self.write(0, TOP - 16, "change score", MUTED)

        # the comparison places: their middle (p50) to their p99
        banded = [item for item in drawn if item.neighbours]
        upper = [(x(item.time_utc), y(item.neighbours.p99)) for item in banded]
        lower = [(x(item.time_utc), y(item.neighbours.p50)) for item in banded]
        if banded:
            self.polygon(upper + lower[::-1], BAND)

        # time axis: ticks at 1st and 15th, named unless by the window
        window_mid = None
        if window:
            window_mid = min(
                max((wa + wb) / 2, LEFT + WINDOW_LABEL_INSET), W - RIGHT - WINDOW_LABEL_INSET
            )
        self.line(LEFT, axis_y, W - RIGHT, axis_y, INK, 1)
        day = t0.replace(hour=0, minute=0, second=0, microsecond=0)
        while day <= t1:
            if day >= t0 and day.day in (1, 15):
                tx = x(day)
                if LEFT + TICK_EDGE <= tx <= W - RIGHT - TICK_EDGE:
                    self.line(tx, axis_y, tx, axis_y + 4, INK, 1)
                    if window_mid is None or abs(tx - window_mid) >= WINDOW_LABEL_CLEAR:
                        self.write(tx, axis_y + 16, day_name(day), MUTED, anchor="middle")
            day += timedelta(days=1)
        if window:
            self.line(wa, axis_y, wa, axis_y + 5, ACCENT, 2)
            self.line(wb, axis_y, wb, axis_y + 5, ACCENT, 2)
            text = window_days(utc(window.from_utc), utc(window.to_utc))
            self.write(window_mid, axis_y + 16, text, INK, bold=True, anchor="middle")

        # the stated date: a line mid-span, a triangle on top
        sx = x(claimed_from + (claimed_to - claimed_from) / 2)
        self.line(sx, STATED_TOP, sx, axis_y, INK, 1.5)
        self.polygon(
            [(sx - 5, STATED_TOP - 4), (sx + 5, STATED_TOP - 4), (sx, STATED_TOP + 3)], INK
        )

        # the building's line, and the boxes the labels keep clear of
        scored = [item for item in drawn if has_score(item)]
        curve = [(x(item.time_utc), y(item.score)) for item in scored]
        pad = r + LABEL_CLEAR
        marks = [(mx - pad, my - pad, mx + pad, my + pad) for mx, my in curve]
        stated_line = [(sx, STATED_TOP), (sx, axis_y)]
        placed = []

        def box_of(spot, width):
            sx_, sy_, anchor = spot
            left = sx_ if anchor == "start" else sx_ - width
            return (
                left - LABEL_CLEAR,
                sy_ - 9 - LABEL_CLEAR,
                left + width + LABEL_CLEAR,
                sy_ + 3 + LABEL_CLEAR,
            )

        def place(spots, width):
            def free(spot):
                box = box_of(spot, width)
                return (
                    box[0] >= 0
                    and box[2] <= W
                    and not any(overlaps(box, m) for m in marks)
                    and not any(overlaps(box, m) for m in placed)
                    and not crosses(box, curve)
                    and not crosses(box, stated_line)
                )

            spot = next((spot for spot in spots if free(spot)), spots[0])
            placed.append(box_of(spot, width))
            return spot

        labels = []
        inside = window is not None and wa <= sx <= wb
        left_at = (wa if inside else sx) - 9
        right_at = (wb if inside else sx) + 9
        spots = [(left_at, TOP - 9, "end"), (right_at, TOP - 9, "start")]
        if left_at - LEFT < STATED_ROOM:
            spots.reverse()
        spot = place(spots, self.width_of("stated date", bold=True))
        labels.append((spot, "stated date", INK, True, False))

        if scored:
            last = [py for _, py in curve[-3:]]
            first = [py for _, py in curve[:3]]
            spot = place(
                [
                    (W - RIGHT, min(last) - 14, "end"),
                    (W - RIGHT, max(last) + 18, "end"),
                    (curve[0][0], min(first) - 14, "start"),
                ],
                self.width_of("this building", bold=True),
            )
            labels.append((spot, "this building", INK, True, True))

        if banded:
            width = self.width_of(BAND_WORDS)
            x0 = upper[0][0] + 2
            x1 = upper[-1][0] - 2
            spot = place(
                [
                    (x0, edge_at(upper, x0, x0 + width, min) - 6, "start"),
                    (x1, edge_at(upper, x1 - width, x1, min) - 6, "end"),
                ],
                width,
            )
            labels.append((spot, BAND_WORDS, MUTED, False, True))

        if len(curve) > 1:
            self.polyline(curve, INK, 1.75)
        for item, (mx, my) in zip(scored, curve, strict=True):
            self.mark(look_of(item), mx, my, r)
        for (lx, ly, anchor), text, colour, bold, halo in labels:
            self.write(lx, ly, text, colour, bold=bold, anchor=anchor, halo=halo)

        # the key under the axis: only the kinds drawn
        key_y = axis_y + KEY_BELOW_AXIS
        kinds = {look_of(item) for item in scored}
        kx = LEFT
        for look, words in [
            ("ring", "no change"),
            ("disc", "lasting change"),
            ("unclear", "unclear"),
        ]:
            if look not in kinds:
                continue
            self.mark(look, kx + 5, key_y - 4, 4 if look == "disc" else 3.6)
            self.write(kx + 15, key_y, words, MUTED)
            kx += 15 + self.width_of(words) + KEY_GAP
        return H * PX


def half_turn(steps=24):
    """Angles of a circle's left half, top to bottom."""
    return [math.pi / 2 + math.pi * k / steps for k in range(steps + 1)]
