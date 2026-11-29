"""
GET /api/results/{claim_id}/certificate.pdf on the mock and the engine.
"""

import re
import json

import pytest
from fastapi.testclient import TestClient

from orbitrust.contracts import Result
from orbitrust.service.app import create_app
from orbitrust.service.mock import load

URL = "/api/results/demo-0001/certificate.pdf"
ISO_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


def example(**changes):
    return Result.model_validate(load("result") | changes)


def pages(data):
    return len(re.findall(rb"/Type /Page\b", data))


@pytest.fixture
def client():
    return TestClient(create_app(mock=True))


def test_endpoint_serves_a_pdf_inline(client):
    reply = client.get(URL)
    assert reply.status_code == 200
    assert reply.headers["content-type"] == "application/pdf"
    assert reply.content.startswith(b"%PDF")
    assert reply.headers["content-disposition"] == (
        'inline; filename="orbitrust-certificate-r-example-0001.pdf"'
    )


def test_download_sends_an_attachment(client):
    reply = client.get(URL, params={"download": 1})
    assert reply.headers["content-disposition"] == (
        'attachment; filename="orbitrust-certificate-r-example-0001.pdf"'
    )


def test_same_result_same_bytes(client):
    assert client.get(URL).content == client.get(URL).content


def test_unknown_claim_answers_like_the_html_certificate(client):
    page = client.get("/api/results/nobody/certificate")
    pdf = client.get("/api/results/nobody/certificate.pdf")
    assert pdf.status_code == page.status_code == 404
    assert pdf.json() == page.json()


def test_both_languages(client):
    english = client.get(URL, params={"lang": "en"}).content
    ukrainian = client.get(URL, params={"lang": "uk"}).content
    assert b"/Lang (en)" in english
    assert b"/Lang (uk)" in ukrainian
    assert pages(english) == pages(ukrainian) == 1
    assert client.get(URL, params={"lang": "de"}).status_code == 422


def test_submitted_claim_gets_a_pdf(client):
    claim = load("claim") | {"claim_id": "test-0042"}
    client.post("/api/claims", json=claim)
    reply = client.get("/api/results/test-0042/certificate.pdf")
    assert reply.content.startswith(b"%PDF")


def test_engine_backend_reads_the_key_id(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_RESULTS", str(tmp_path))
    result = example()
    claim = tmp_path / "claims" / result.claim_id
    claim.mkdir(parents=True)
    (claim / "result.json").write_text(result.model_dump_json(), encoding="utf-8")
    folder = tmp_path / "records" / result.record_id
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"issuer_key_id": "k1"}), encoding="utf-8")

    engine = TestClient(create_app(mock=False))
    reply = engine.get(f"/api/results/{result.claim_id}/certificate.pdf", params={"download": 1})
    assert reply.status_code == 200
    assert reply.content.startswith(b"%PDF")
    assert "orbitrust-certificate-r-example-0001.pdf" in reply.headers["content-disposition"]
