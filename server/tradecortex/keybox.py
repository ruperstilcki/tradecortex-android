"""Encryption of stored LLM API keys (SPEC §6.1). Keys are never returned by the API."""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class KeyBox:
    def __init__(self, secret_key: str) -> None:
        self._fernet = Fernet(secret_key.encode())

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as e:  # TC_SECRET_KEY changed: the key must be entered again
            raise ValueError("stored key cannot be decrypted") from e


def key_hint(key: str) -> str:
    """Last 4 characters only, e.g. '…a3F9'."""
    key = key.strip()
    return "…" + key[-4:] if len(key) >= 8 else "…"
