"""
Every example file validates against its contract model.
"""

import json
from pathlib import Path

import pytest

from orbitrust import texts
from orbitrust.config import parameters
from orbitrust.service.common import method_info
from orbitrust.contracts import Claim, MODELS, VerifyRequest

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
SCHEMAS = Path(__file__).resolve().parents[1] / "contracts" / "schemas"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(MODELS))
def test_example_validates(name):
    MODELS[name].model_validate(example(name))


@pytest.mark.parametrize("name", sorted(MODELS))
def test_schema_is_current(name):
    stored = json.loads((SCHEMAS / f"{name}.schema.json").read_text(encoding="utf-8"))
    assert stored == MODELS[name].model_json_schema(), "run: python -m orbitrust schemas"


def test_claim_needs_exactly_one_place():
    with pytest.raises(ValueError):
        Claim.model_validate({"claim_id": "x", "claimed_date": "2024-05-25"})

    with pytest.raises(ValueError):
        Claim.model_validate(
            {
                "claim_id": "x",
                "claimed_date": "2024-05-25",
                "pin": {"lat": 49.9, "lon": 36.3},
                "footprint": {"type": "Polygon", "coordinates": []},
            }
        )


def test_verify_request_needs_something_to_check():
    with pytest.raises(ValueError):
        VerifyRequest.model_validate({})

    with pytest.raises(ValueError):
        VerifyRequest.model_validate({"manifest": {"a": 1}})

    VerifyRequest.model_validate({"manifest": {"a": 1}, "signature": "c2ln"})


def test_method_example_matches_code():
    assert example("method") == json.loads(method_info().model_dump_json())


def test_every_verdict_has_a_text():
    verdicts = {entry["verdict"] for entry in texts.VERDICTS}
    assert verdicts == {"supported", "date_differs", "not_detectable", "inconclusive"}


def test_parameters_are_plain_values():
    for value in parameters().values():
        assert isinstance(value, (int, float, str))
