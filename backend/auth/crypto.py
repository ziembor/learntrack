"""Small, pure crypto helpers for sign-in (ADR-16). No I/O."""

import base64
import binascii
import hashlib
import json
import os
import secrets
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12
FORMAT_V1 = b"\x01"  # leading version byte, so the format (or key id) can change later


class EncryptionKeyError(ValueError):
    """SESSION_ENCRYPTION_KEY is missing or malformed."""


def new_token() -> str:
    """A 256-bit random, URL-safe value for session ids, state and nonces."""
    return secrets.token_urlsafe(32)


def digest(value: str) -> bytes:
    """What the database stores instead of a bearer value (session id, state)."""
    return hashlib.sha256(value.encode()).digest()


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, S256 code_challenge) per RFC 7636."""
    verifier = secrets.token_urlsafe(64)[:96]
    return verifier, pkce_challenge(verifier)


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()


class TokenCipher:
    """AES-256-GCM with a fresh 96-bit nonce per message. `aad` binds a ciphertext to its row."""

    def __init__(self, key_b64: str | None) -> None:
        if not key_b64:
            raise EncryptionKeyError("SESSION_ENCRYPTION_KEY is not set (32 random bytes, base64).")
        try:
            key = base64.b64decode(key_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise EncryptionKeyError("SESSION_ENCRYPTION_KEY is not valid base64.") from exc
        if len(key) != 32:
            raise EncryptionKeyError(f"SESSION_ENCRYPTION_KEY must decode to 32 bytes, not {len(key)}.")
        self._aead = AESGCM(key)

    def seal(self, data: dict[str, Any], aad: bytes) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return FORMAT_V1 + nonce + self._aead.encrypt(nonce, json.dumps(data).encode(), aad)

    def open(self, blob: bytes, aad: bytes) -> dict[str, Any]:
        if blob[:1] != FORMAT_V1:
            raise ValueError("Unknown token format.")
        nonce, ct = blob[1:1 + NONCE_BYTES], blob[1 + NONCE_BYTES:]
        try:
            return json.loads(self._aead.decrypt(nonce, ct, aad))
        except InvalidTag as exc:
            raise ValueError("Token ciphertext failed authentication.") from exc
