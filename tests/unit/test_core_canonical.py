from datetime import datetime

import pytest

from pvcfo.core.canonical import (
    canonical_json,
    sha256_json,
    sign_token,
    stable_uuid,
    verify_token,
)
from pvcfo.core.errors import PVCError


def test_canonical_json_is_order_independent():
    a = canonical_json({"b": 1, "a": [2, 3], "c": {"z": True, "y": None}})
    b = canonical_json({"c": {"y": None, "z": True}, "a": [2, 3], "b": 1})
    assert a == b
    assert a == '{"a":[2,3],"b":1,"c":{"y":null,"z":true}}'


def test_canonical_json_rejects_nan():
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_digest_stable():
    assert sha256_json({"b": 1, "a": 2}) == sha256_json({"a": 2, "b": 1})
    assert len(sha256_json({"a": 1})) == 64


def test_signed_tokens_roundtrip_and_tamper():
    now = datetime(2026, 12, 22, 12, 0, 0)
    token = sign_token({"sub": "x", "exp": 0}, "secret", 60, now=now)
    claims = verify_token(token, "secret", now=now)
    assert claims["sub"] == "x"
    # tampering with the payload invalidates the signature
    encoded, signature = token.rsplit(".", 1)
    tampered = encoded[:-2] + ("AA" if encoded[-2:] != "AA" else "BB") + "." + signature
    with pytest.raises(PVCError):
        verify_token(tampered, "secret", now=now)
    with pytest.raises(PVCError):
        verify_token(token, "other-secret", now=now)
    # expiry is enforced
    with pytest.raises(PVCError):
        verify_token(token, "secret", now=datetime(2026, 12, 22, 12, 2, 0))
    assert verify_token(token, "secret", now=datetime(2026, 12, 22, 12, 2, 0), allow_expired=True)["sub"] == "x"


def test_stable_uuid_is_deterministic():
    assert stable_uuid("a", "b") == stable_uuid("a", "b")
    assert stable_uuid("a", "b") != stable_uuid("a", "c")
