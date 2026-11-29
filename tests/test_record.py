"""
Signing and checking records: a changed digit must fail the check.
"""

import json

from orbitrust import record


def keys(tmp_path, monkeypatch):
    private = tmp_path / "issuer.key"
    public = tmp_path / "issuer.pub"
    record.keygen(private, public)
    monkeypatch.setenv("ORBITRUST_SIGNING_KEY", str(private))
    return record.public_key(public)


def manifest():
    return {
        "record_id": "r-test",
        "verdict": "supported",
        "passes": [{"time_utc": "2024-05-29T15:29:34+00:00", "rank": 0.997, "score": 4.2}],
        "brackets": {"all_track": {"hours": 120.1}},
    }


def test_signed_manifest_verifies(tmp_path, monkeypatch):
    key = keys(tmp_path, monkeypatch)
    signed = manifest()
    report = record.verify(signed, record.sign(signed), key=key)
    assert report.ok
    assert report.checks[0].ok is True


def test_one_changed_digit_fails(tmp_path, monkeypatch):
    key = keys(tmp_path, monkeypatch)
    signed = manifest()
    signature = record.sign(signed)

    tampered = json.loads(json.dumps(signed))
    tampered["passes"][0]["rank"] = 0.998
    report = record.verify(tampered, signature, key=key)
    assert not report.ok
    assert report.checks[0].ok is False


def test_key_order_and_spacing_do_not_matter(tmp_path, monkeypatch):
    key = keys(tmp_path, monkeypatch)
    signed = manifest()
    signature = record.sign(signed)
    reordered = json.loads(json.dumps(signed, indent=3, sort_keys=False))
    assert record.verify(dict(reversed(list(reordered.items()))), signature, key=key).ok


def test_keygen_never_overwrites(tmp_path, monkeypatch):
    keys(tmp_path, monkeypatch)
    try:
        record.keygen(tmp_path / "issuer.key", tmp_path / "other.pub")
    except FileExistsError:
        return
    raise AssertionError("keygen overwrote a signing key")


def test_record_without_token_has_no_timestamp(tmp_path, monkeypatch):
    key = keys(tmp_path, monkeypatch)
    signed = manifest()
    report = record.verify(signed, record.sign(signed), key=key)
    stamp = [check for check in report.checks if check.name == "timestamp"][0]
    assert stamp.ok is None


def test_service_publishes_and_checks_the_key_it_signs_with(tmp_path, monkeypatch):
    key = keys(tmp_path, monkeypatch)
    signed = manifest()
    assert record.verify(signed, record.sign(signed)).checks[0].ok is True
    assert record.key_info() == record.key_info(tmp_path / "issuer.pub")
    assert record.raw_public(record.public_key()) == record.raw_public(key)


def test_without_a_signing_key_the_repository_key_is_published(monkeypatch):
    monkeypatch.delenv("ORBITRUST_SIGNING_KEY", raising=False)
    assert record.key_info() == record.key_info(record.PUBLIC_KEY)
