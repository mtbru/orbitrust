"""
A download service that refuses the token costs the quality notes,
never the claim.

An OAuth client token works for the Process API, but the download
service answers 401 "Token audience not allowed" (DAT-ZIP-609) to it.
The pass then carries the note "interference report not read", which
is not a flag. Without a user login no request is sent at all; a
failed download is not tried again for quality.FAILURE_KEEP_S.
"""

import json
from types import SimpleNamespace

import httpx
import pytest

from orbitrust import quality, rasters


def refusing(request):
    return httpx.Response(401, text='{"detail": "Token audience not allowed"}')


def test_refused_report_gives_a_note_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setattr(quality, "product_id", lambda name, client: "some-id")
    monkeypatch.setattr(rasters, "download_token", lambda client: "user-token")
    acquisition = SimpleNamespace(slices={}, direction="ascending")

    with httpx.Client(transport=httpx.MockTransport(refusing)) as client:
        notes = quality.pass_quality(acquisition, ["S1A_IW_GRDH_X.SAFE"], 36.3, 50.0, client)

    assert notes == ["interference report not read"]
    assert not any(map(quality.is_flag, notes))
    failed = json.loads((tmp_path / "rfi" / "S1A_IW_GRDH_X.SAFE.json").read_text())
    assert "401" in failed["error"] and "failed_at" in failed


def no_network(request):
    raise AssertionError(f"unexpected request {request.url}")


def test_without_user_login_no_request_is_sent(tmp_path, monkeypatch):
    login = tmp_path / "login"
    login.write_text("CDSE_CLIENT_ID=abc\nCDSE_CLIENT_SECRET=xyz\n")
    monkeypatch.setenv("ORBITRUST_CDSE_ENV", str(login))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    acquisition = SimpleNamespace(slices={}, direction="ascending")

    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        notes = quality.pass_quality(acquisition, ["A.SAFE", "B.SAFE"], 36.3, 50.0, client)

    assert notes == ["interference report not read"]
    assert not (tmp_path / "cache" / "rfi").exists()


def test_failure_is_kept_then_tried_again(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path))
    monkeypatch.setattr(quality, "product_id", lambda name, client: "some-id")
    monkeypatch.setattr(rasters, "download_token", lambda client: "user-token")
    calls = []

    def counting(request):
        calls.append(request.url)
        return refusing(request)

    clock = [1_000_000.0]
    monkeypatch.setattr(quality.time, "time", lambda: clock[0])
    with httpx.Client(transport=httpx.MockTransport(counting)) as client:
        for _ in range(2):
            with pytest.raises((RuntimeError, httpx.HTTPError)):
                quality.report("P.SAFE", client)
        assert len(calls) == 1
        clock[0] += quality.FAILURE_KEEP_S + 1
        with pytest.raises((RuntimeError, httpx.HTTPError)):
            quality.report("P.SAFE", client)
        assert len(calls) == 2


def test_without_login_file_no_request_is_sent(tmp_path, monkeypatch):
    monkeypatch.setenv("ORBITRUST_CDSE_ENV", str(tmp_path / "missing"))
    monkeypatch.setenv("ORBITRUST_CACHE", str(tmp_path / "cache"))
    acquisition = SimpleNamespace(slices={}, direction="ascending")

    with httpx.Client(transport=httpx.MockTransport(no_network)) as client:
        notes = quality.pass_quality(acquisition, ["A.SAFE"], 36.3, 50.0, client)

    assert notes == ["interference report not read"]
