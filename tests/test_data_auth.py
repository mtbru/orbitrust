import base64
import json

import pytest

from orbitrust.data import auth


def _jwt(payload: dict) -> str:
    def b64(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    return f"{b64({'alg': 'none'})}.{b64(payload)}.sig"


def test_jwt_expiry_reads_exp_claim():
    assert auth.jwt_expiry(_jwt({"exp": 1764300000, "sub": "x"})) == 1764300000.0


@pytest.mark.network
def test_token_can_be_fetched():
    assert auth.token_expiry() > 0
