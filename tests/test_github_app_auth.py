"""
Tests the App-level JWT signing in isolation, against a throwaway RSA
keypair generated at test time. This verifies the RS256 signing and claim
structure are correct without needing a real, registered GitHub App —
GitHub itself would still reject this JWT (it doesn't know this keypair),
which is expected and fine; that part can only be verified against a real
App registration, and belongs in a staging-environment smoke test instead
of the unit suite.
"""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt

from app.integrations.github_app_auth import build_app_jwt


def _generate_test_keypair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return private_pem, public_pem


def test_build_app_jwt_has_correct_claims():
    private_pem, public_pem = _generate_test_keypair()

    token = build_app_jwt(app_id="123456", private_key_pem=private_pem)
    decoded = jwt.decode(token, public_pem, algorithms=["RS256"])

    assert decoded["iss"] == "123456"
    assert decoded["exp"] > decoded["iat"]
    # GitHub rejects JWTs with exp more than 10 minutes out.
    assert decoded["exp"] - decoded["iat"] <= 600


def test_build_app_jwt_rejects_wrong_key():
    private_pem, _ = _generate_test_keypair()
    _, wrong_public_pem = _generate_test_keypair()

    token = build_app_jwt(app_id="123456", private_key_pem=private_pem)

    import pytest
    from jose.exceptions import JWTError

    with pytest.raises(JWTError):
        jwt.decode(token, wrong_public_pem, algorithms=["RS256"])
