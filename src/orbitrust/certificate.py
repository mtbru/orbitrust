"""
The printable OrbiTrust certificate of one result, as HTML.

Two A4 pages: the verdict, bracket, building and pictures first, then
the passes, the limits and how to check the record.
The front end may restyle it; the wording comes from orbitrust.texts.

Ukrainian wording is not written yet, so lang="uk" shows the English
text with a note.
"""

import html

from orbitrust import record, texts, verdict

STYLE = """
body { font-family: Arial, sans-serif; color: #222; margin: 0; }
.page { width: 190mm; min-height: 270mm; margin: 0 auto; padding: 10mm 0; }
.page + .page { page-break-before: always; }
h1 { font-size: 20px; margin: 0 0 4px; }
.sub { color: #555; font-size: 12px; margin-bottom: 12px; }
.verdict { padding: 10px 12px; border-left: 6px solid #888; background: #f4f4f4; }
.green { border-color: #2e7d32; } .amber { border-color: #f2a541; } .grey { border-color: #888; }
.headline { display: block; font-size: 26px; font-weight: 700; margin-bottom: 4px; }
.green .headline { color: #2c6a4d; } .amber .headline { color: #8a5a00; }
.grey .headline { color: #555; }
table { border-collapse: collapse; width: 100%; font-size: 11px; }
td, th { border-bottom: 1px solid #ddd; padding: 3px 5px; text-align: left; }
.pictures { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
.pictures figure { margin: 0; width: 30%; font-size: 10px; }
.pictures img { width: 100%; }
.credit { font-size: 10px; color: #666; }
"""

COLOURS = {
    "supported": "green",
    "date_differs": "amber",
    "not_detectable": "grey",
    "inconclusive": "grey",
}


def esc(value):
    return html.escape(str(value))


def stamp(moment):
    return f"{moment:%d %b %Y %H:%M} UTC"


def bracket_line(result):
    found = result.brackets.all_track or result.brackets.same_track
    if found is None:
        return "No bracket: no track shows a lasting change."
    return f"Last unchanged pass {stamp(found.from_utc)}; first changed pass {stamp(found.to_utc)}"


def picture_parts(result):
    parts = ['<div class="pictures">']
    for image in result.images:
        if image.kind == "curve":
            continue
        parts.append(
            f'<figure><img src="{esc(image.url)}" alt="{esc(image.title)}">'
            f"<figcaption>{esc(image.title)}</figcaption></figure>"
        )
    parts.append("</div>")
    return parts


REFERENCE_TEXT = {
    "centred_history": (
        "each pass judged by the building's level against the comparable places' normal"
        " period, after removing the pass's median (centred history); the level column"
        " decided the state"
    ),
}


def pass_rows(result):
    rows = []
    with_level = result.method.reference is not None
    for item in result.passes:
        rank = "" if item.rank is None else f"{item.rank:.2f}"
        level = ""
        if with_level:
            level = "<td></td>" if item.level is None else f"<td>{item.level:.4f}</td>"
        rows.append(
            f"<tr><td>{stamp(item.time_utc)}</td><td>{esc(item.platform)}</td>"
            f"<td>{item.rel_orbit} {esc(item.direction)}</td><td>{esc(item.period)}</td>"
            f"<td>{esc(item.state)}{' (lasting)' if item.lasting else ''}</td><td>{rank}</td>"
            f"{level}</tr>"
        )
    return rows


def render(result, lang="en"):
    """The certificate page."""
    reasons = [verdict.REASON_TEXT.get(reason, reason) for reason in result.reasons]
    curve = next((image for image in result.images if image.kind == "curve"), None)
    year = result.claimed.claimed_date.year
    parts = [
        f'<!doctype html><html lang="{esc(lang)}"><head><meta charset="utf-8">',
        f"<title>Certificate {esc(result.record_id)}</title>",
        f"<style>{STYLE}</style></head><body>",
        '<section class="page">',
        "<h1>Certificate</h1>",
        (
            f'<div class="sub">OrbiTrust record {esc(result.record_id)}, issued'
            f" {stamp(result.record.issued_utc)}; claim {esc(result.claim_id)}</div>"
        ),
    ]
    if lang == "uk":
        parts.append('<p class="sub">The Ukrainian text is not written yet; English below.</p>')
    parts += [
        (
            f'<div class="verdict {COLOURS[result.verdict]}"><span class="headline">'
            f"{esc(texts.verdict_entry(result.verdict)['headline'])}</span>"
            f"{esc(texts.verdict_line(result.verdict, reasons))}</div>"
        ),
        f"<p>{esc(bracket_line(result))}</p>",
        (
            f"<p>Claimed date {result.claimed.claimed_date:%d %B %Y}, read as"
            f" {stamp(result.claimed.from_utc)} to {stamp(result.claimed.to_utc)}.</p>"
        ),
        (
            f"<p>Building {esc(result.building.id)}, {result.building.area_m2:,.0f} m²,"
            f" {result.building.cells} cells of 30 m; compared with {result.patches.count}"
            " same-shaped places nearby.</p>"
        ),
        *[
            f"<p>{esc(label)}: {esc(text)}.</p>"
            for label, text in texts.damage_rows(result.damage)
        ],
    ]
    if reasons:
        parts.append(f"<p>Reasons: {esc('; '.join(reasons))}.</p>")
    reference = result.method.reference
    if reference is not None:
        text = REFERENCE_TEXT.get(reference, reference)
        parts.append(f"<p>Reference: {esc(text)}.</p>")
    notes = [verdict.NOTE_TEXT.get(note, note) for note in result.notes or []]
    if notes:
        parts.append(f"<p>Notes: {esc('; '.join(notes))}.</p>")
    if curve is not None:
        parts.append(f'<img src="{esc(curve.url)}" alt="change score per pass" width="100%">')
    parts += picture_parts(result)
    parts += [
        (
            f'<p class="credit">Contains modified Copernicus Sentinel data {year}.'
            " Building outline © OpenStreetMap contributors (ODbL).</p>"
        ),
        "</section>",
        '<section class="page">',
        "<h2>Every radar pass</h2>",
        (
            "<table><tr><th>time</th><th>satellite</th><th>track</th><th>period</th>"
            "<th>state</th><th>rank</th>"
            + ("<th>level</th>" if result.method.reference is not None else "")
            + "</tr>"
        ),
    ]
    parts += pass_rows(result)
    parts += ["</table>", "<h2>What this record says and does not say</h2><ul>"]
    parts += [f"<li>{esc(line)}</li>" for line in result.limits]
    parts += [
        f"<li>{esc(record.WHAT_IT_PROVES)}</li>",
        (
            "<li>It does not prove the cause of the change, its cost, or who owned the"
            " building.</li></ul>"
        ),
        f'<p>Check this record: {esc(result.record.verify_url or "")}</p>',
        f'<img src="/api/results/{esc(result.claim_id)}/qr.png" alt="QR code" width="140">',
        "</section></body></html>",
    ]
    return "".join(parts)
