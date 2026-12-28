"""ES256 DPoP 证明（RFC 9449）与 OAuth PKCE 辅助。"""

from __future__ import annotations

import os
import json
import time
import base64
import hashlib
from urllib.parse import urlsplit, urlunsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    load_pem_private_key,
)
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def random_token(size: int) -> str:
    """生成 base64url 无填充的随机串，用于 PKCE verifier 和 OAuth state。"""
    return b64url(os.urandom(size))


def pkce_challenge(verifier: str) -> str:
    return b64url(hashlib.sha256(verifier.encode("ascii")).digest())


def _compact_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class DPoPSigner:
    """持有与 refresh token 绑定的 P-256 私钥，生成 DPoP JWT。"""

    def __init__(self, private_key: ec.EllipticCurvePrivateKey) -> None:
        self._key = private_key

    @classmethod
    def generate(cls) -> DPoPSigner:
        return cls(ec.generate_private_key(ec.SECP256R1()))

    @classmethod
    def from_pem(cls, pem: str) -> DPoPSigner:
        key = load_pem_private_key(pem.encode("utf-8"), password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
            raise ValueError("DPoP 私钥必须是 P-256 EC 私钥")
        return cls(key)

    def to_pem(self) -> str:
        return self._key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode("ascii")

    def proof(self, method: str, url: str, nonce: str = "") -> str:
        """按 RFC 9449 生成一次性的 ES256 DPoP 证明。"""
        parts = urlsplit(url)
        htu = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        numbers = self._key.public_key().public_numbers()
        size = 32
        header = {
            "typ": "dpop+jwt",
            "alg": "ES256",
            "jwk": {
                "kty": "EC",
                "crv": "P-256",
                "x": b64url(numbers.x.to_bytes(size, "big")),
                "y": b64url(numbers.y.to_bytes(size, "big")),
            },
        }
        claims: dict[str, object] = {
            "htm": method.upper(),
            "htu": htu,
            "jti": random_token(16),
            "iat": int(time.time()),
        }
        if nonce:
            claims["nonce"] = nonce
        signing_input = f"{b64url(_compact_json(header))}.{b64url(_compact_json(claims))}"
        digest = hashlib.sha256(signing_input.encode("ascii")).digest()
        der = self._key.sign(digest, ec.ECDSA(utils.Prehashed(hashes.SHA256())))
        r, s = decode_dss_signature(der)
        signature = r.to_bytes(size, "big") + s.to_bytes(size, "big")
        return f"{signing_input}.{b64url(signature)}"
