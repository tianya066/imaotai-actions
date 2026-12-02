from imaotai.constants import AES_IV, AES_KEY, SALT
from imaotai.crypto import aes_cbc_encrypt, jwt_expiry, md5_sign


def test_aes_cbc_roundtrip_shape():
    encrypted = aes_cbc_encrypt('{"a":1}', AES_KEY, AES_IV)
    assert isinstance(encrypted, str)
    assert len(encrypted) % 4 == 0


def test_md5_sign_matches_manual_formula():
    import hashlib

    timestamp = 1700000000000
    expected = hashlib.md5(f"{SALT}13800000000123456{timestamp}".encode()).hexdigest()
    assert md5_sign("13800000000", "123456", timestamp=timestamp) == expected


def test_jwt_expiry_decodes_payload():
    import base64
    import json

    payload = base64.urlsafe_b64encode(json.dumps({"exp": 1893456000}).encode()).decode().rstrip("=")
    token = f"header.{payload}.signature"
    assert jwt_expiry(token) == 1893456000


def test_jwt_expiry_invalid_token():
    assert jwt_expiry("not-a-token") is None

