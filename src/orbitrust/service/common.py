"""
Pieces both backends share: method info, QR codes, exports, pictures.
"""

import io
import csv
import json

import qrcode
import pypdfium2
from PIL import Image, ImageDraw

from orbitrust import __version__, config, texts, verdict
from orbitrust.contracts import MethodInfo, VerdictText


def method_info():
    """Wording and parameters for the front end."""
    return MethodInfo(
        version=__version__,
        parameters=config.parameters(),
        reference=None if config.REFERENCE == "same_pass" else config.REFERENCE,
        verdicts=[VerdictText(**entry) for entry in texts.VERDICTS],
        reasons=verdict.REASON_TEXT,
        limits=texts.LIMITS,
        credits=texts.CREDITS,
    )


def qr_png(url):
    """A PNG with a QR code that opens the given address."""
    out = io.BytesIO()
    qrcode.make(url, box_size=8, border=2).save(out, format="PNG")
    return out.getvalue()


def placeholder_png(width, height, label):
    """A grey PNG with a label, standing in for a real picture."""
    image = Image.new("RGB", (width, height), (200, 200, 200))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, width - 1, height - 1], outline=(120, 120, 120))
    draw.text((10, 10), label, fill=(40, 40, 40))

    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def batch_csv(batch):
    """The batch table as CSV, one row per claim."""
    out = io.StringIO()
    rows = [row.model_dump(mode="json") for row in batch.rows]
    fields = list(rows[0]) if rows else ["claim_id"]
    fields += [key for row in rows for key in row if key not in fields]
    writer = csv.DictWriter(out, fieldnames=list(dict.fromkeys(fields)))
    writer.writeheader()

    for row, data in zip(batch.rows, rows, strict=True):
        joined = {"reasons": "; ".join(row.reasons)}
        if row.notes:
            joined["notes"] = "; ".join(row.notes)
        writer.writerow(data | joined)

    return out.getvalue()


def batch_geojson(batch):
    """The batch table as a GeoJSON FeatureCollection of points."""
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [row.lon, row.lat]},
            "properties": row.model_dump(mode="json", exclude={"lat", "lon"}),
        }
        for row in batch.rows
    ]
    return json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False)


def parse_bbox(text):
    """Read 'west,south,east,north' in degrees."""
    values = [float(part) for part in text.split(",")]
    if len(values) != 4 or values[0] >= values[2] or values[1] >= values[3]:
        raise ValueError("bbox must be west,south,east,north with west < east, south < north")

    return values


CERTIFICATE_PNG_WIDTH = 1240


def first_page_png(pdf, width=CERTIFICATE_PNG_WIDTH):
    """
    Page 1 of a PDF as PNG bytes, width pixels wide (A4 at 150 dpi).

    Rendered with PDFium from the same bytes as the download, so the
    picture cannot differ from the file.
    """
    document = pypdfium2.PdfDocument(pdf)
    try:
        page = document[0]
        image = page.render(scale=width / page.get_size()[0]).to_pil()
    finally:
        document.close()
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
