"""
GET /api/results/{claim_id}/certificate.png: page 1 of the PDF as a
picture, on the mock and the engine.
"""

import json
import struct

import pytest
from fastapi.testclient import TestClient

from orbitrust.contracts import Result
from orbitrust.service import common
from orbitrust.service.app import create_app
from orbitrust.service.mock import load

URL = "/api/results/demo-0001/certificate.png"


def png_size(data):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])


@pytest.fixture
def client():
    return TestClient(create_app(mock=True))


def test_picture_is_a_png_1240_wide(client):
    reply = client.get(URL)
    assert reply.status_code == 200
    assert reply.headers["content-type"] == "image/png"
    width, height = png_size(reply.content)
    assert width == common.CERTIFICATE_PNG_WIDTH
    assert 1.40 < height / width < 1.42  # A4


def test_same_pdf_same_picture(client):
    pdf = client.get(URL.replace(".png", ".pdf")).content
    assert common.first_page_png(pdf) == common.first_page_png(pdf)
    assert client.get(URL).content == common.first_page_png(pdf)


def test_languages_and_errors(client):
    english = client.get(URL).content
    ukrainian = client.get(URL, params={"lang": "uk"}).content
    assert png_size(ukrainian)[0] == common.CERTIFICATE_PNG_WIDTH
    assert english != ukrainian
    assert client.get(URL, params={"lang": "de"}).status_code == 422
    pdf = client.get("/api/results/nobody/certificate.pdf")
    png = client.get("/api/results/nobody/certificate.png")
    assert png.status_code == pdf.status_code == 404


def test_engine_caches_the_picture_beside_the_result(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    result = Result.model_validate(load("result"))
    claim = tmp_path / "claims" / result.claim_id
    claim.mkdir(parents=True)
    (claim / "result.json").write_text(result.model_dump_json(), encoding="utf-8")
    folder = tmp_path / "records" / result.record_id
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"issuer_key_id": "k1"}), encoding="utf-8")

    engine = TestClient(create_app(mock=False))
    url = f"/api/results/{result.claim_id}/certificate.png"
    first = engine.get(url)
    assert first.status_code == 200
    assert first.headers["content-type"] == "image/png"
    assert png_size(first.content)[0] == common.CERTIFICATE_PNG_WIDTH
    [cached] = claim.glob("certificate-en-*.png")
    assert cached.read_bytes() == first.content
    pdf = engine.get(url.replace(".png", ".pdf")).content
    assert first.content == common.first_page_png(pdf)
    assert engine.get(url).content == first.content

    stale = cached.with_name("certificate-en.png")
    cached.rename(stale)
    assert engine.get(url).content == first.content
    assert not stale.exists()
