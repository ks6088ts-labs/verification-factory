"""ES256 signing with Key Vault (Azure) or local P-256 keys (dev), and verification against a trust registry.

The verifier never trusts a key that travels with the signed object: it resolves ``kid`` against an
independently configured registry (Terraform-provisioned in Azure). This is the "independent trust point"
required by US-18 / NFR-10.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

from factory.canonical import canonical_json
from factory.contracts import Reason, SignedEnvelope


class Signer(Protocol):
    kid: str

    def sign_digest(self, digest: bytes) -> bytes: ...


def _raw_from_der(der: bytes) -> bytes:
    r, s = decode_dss_signature(der)
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


class LocalSigner:
    """Dev-only signer backed by a PEM file under .local/keys. Never trusted by Azure deployments."""

    def __init__(self, key_path: Path, kid: str | None = None) -> None:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        if not key_path.exists():
            key = ec.generate_private_key(ec.SECP256R1())
            key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        loaded = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        assert isinstance(loaded, ec.EllipticCurvePrivateKey)
        self._key = loaded
        pub = self.public_key_pem().encode()
        self.kid = kid or f"local:{key_path.stem}:{hashlib.sha256(pub).hexdigest()[:16]}"

    def public_key_pem(self) -> str:
        return self._key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()

    def sign_digest(self, digest: bytes) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.utils import Prehashed

        der = self._key.sign(digest, ec.ECDSA(Prehashed(hashes.SHA256())))
        return _raw_from_der(der)


class KeyVaultSigner:
    """Signs with a non-exportable Key Vault EC key using the workload's managed identity."""

    def __init__(self, key_id: str, credential: Any) -> None:
        from azure.keyvault.keys.crypto import CryptographyClient

        self.kid = key_id
        self._client = CryptographyClient(key_id, credential=credential)

    def sign_digest(self, digest: bytes) -> bytes:
        from azure.keyvault.keys.crypto import SignatureAlgorithm

        return self._client.sign(SignatureAlgorithm.es256, digest).signature


def sign_payload(payload: dict[str, Any], signer: Signer) -> SignedEnvelope:
    digest = hashlib.sha256(canonical_json(payload)).digest()
    sig = signer.sign_digest(digest)
    return SignedEnvelope(payload=payload, kid=signer.kid, signature=base64.b64encode(sig).decode())


@dataclass(frozen=True)
class TrustedKey:
    kid: str
    public_key_pem: str
    issuer: str


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    reason: Reason | None = None
    issuer: str | None = None


@lru_cache(maxsize=64)
def resolve_keyvault_public_pem(kid: str) -> str:
    """Fetches the public part of a Key Vault EC key (by versioned id) over private link and returns PEM."""
    from urllib.parse import urlparse

    from azure.keyvault.keys import KeyClient

    from factory.runtime import credential

    u = urlparse(kid)
    parts = [x for x in u.path.split("/") if x]
    if len(parts) < 3 or parts[0] != "keys":
        raise ValueError("kid is not a versioned Key Vault key id")
    key = KeyClient(f"{u.scheme}://{u.netloc}", credential=credential()).get_key(parts[1], parts[2]).key
    assert key.x is not None and key.y is not None
    numbers = ec.EllipticCurvePublicNumbers(int.from_bytes(key.x, "big"), int.from_bytes(key.y, "big"), ec.SECP256R1())
    return numbers.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


class TrustRegistry:
    def __init__(self, keys: list[TrustedKey]) -> None:
        self._keys = {k.kid: k for k in keys}

    def __contains__(self, kid: str) -> bool:
        return kid in self._keys

    def kids(self) -> list[str]:
        return list(self._keys)

    def verify(self, envelope: SignedEnvelope) -> VerifyResult:
        key = self._keys.get(envelope.kid)
        if key is None:
            return VerifyResult(False, Reason.UNTRUSTED_ISSUER)
        try:
            pem = key.public_key_pem or resolve_keyvault_public_pem(key.kid)
        except Exception:
            return VerifyResult(False, Reason.UNTRUSTED_ISSUER)
        loaded = serialization.load_pem_public_key(pem.encode())
        assert isinstance(loaded, ec.EllipticCurvePublicKey)
        try:
            raw = base64.b64decode(envelope.signature)
            if len(raw) != 64:
                return VerifyResult(False, Reason.SIGNATURE_INVALID)
            der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
            loaded.verify(der, canonical_json(envelope.payload), ec.ECDSA(hashes.SHA256()))
        except (InvalidSignature, ValueError):
            return VerifyResult(False, Reason.SIGNATURE_INVALID)
        return VerifyResult(True, issuer=key.issuer)
