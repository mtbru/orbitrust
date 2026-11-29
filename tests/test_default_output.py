"""
With every option of the reference step off, a result and its signed
manifest serialise byte for byte as before the options existed; the
new fields appear only when an option is on.
"""

from pathlib import Path

import numpy as np
import pytest

from orbitrust import config, engine, record
from orbitrust.contracts import MethodRef, Pass, Result, Stability

BEFORE = Path(__file__).resolve().parent / "fixtures" / "before-options"


@pytest.fixture
def before():
    return Result.model_validate_json((BEFORE / "result.json").read_text(encoding="utf-8"))


def test_default_result_serialises_as_before(before):
    expected = (BEFORE / "result.json").read_text(encoding="utf-8")
    assert before.model_dump_json() + "\n" == expected


def test_default_manifest_is_byte_identical(before):
    expected = (BEFORE / "manifest.json").read_bytes()
    assert record.canonical(record.manifest_for(before, {}, {})) + b"\n" == expected


def test_default_parameters_hold_no_option():
    names = set(config.parameters())
    assert not names & {name.lower() for name in config.OPTION_DEFAULTS}
    assert engine.reference_field() is None


def test_options_on_appear(monkeypatch, before):
    monkeypatch.setattr(config, "REFERENCE", "centred_history")
    monkeypatch.setattr(config, "PATCH_DRAWS", 3)
    assert config.parameters()["reference"] == "centred_history"
    assert config.parameters()["patch_draws"] == 3

    method = MethodRef(scorer="departure", parameters={}, reference=engine.reference_field())
    assert method.model_dump()["reference"] == "centred_history"
    passed = Pass.model_validate(before.passes[0].model_dump() | {"level": 0.5})
    assert passed.model_dump()["level"] == 0.5
    stability = Stability(
        draws=3, agree=False, verdicts=["supported", "not_detectable", "supported"]
    )
    result = before.model_copy(update={"stability": stability})
    assert result.model_dump(mode="json")["stability"]["agree"] is False


def test_unset_option_fields_are_left_out(before):
    data = before.model_dump(mode="json")
    assert "stability" not in data
    assert "reference" not in data["method"]
    assert all("level" not in item for item in data["passes"])
    assert np.isfinite(before.passes[0].rank or 0.0)
