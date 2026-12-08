"""Encryption of client API keys at rest.

VTF_SECRET_KEY holds the master key (a Fernet key) and lives only in the
server's environment, never in the database. Generate one with:

    python -m api.crypto
"""

from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken


class SecretKeyMissing(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.environ.get("VTF_SECRET_KEY", "").strip()
    if not key:
        raise SecretKeyMissing("VTF_SECRET_KEY is not set: generate one with `python -m api.crypto`")
    try:
        return Fernet(key.encode())
    except ValueError as exc:
        raise SecretKeyMissing("VTF_SECRET_KEY is not a valid key: generate one with `python -m api.crypto`") from exc


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretKeyMissing("A stored key cannot be decrypted: VTF_SECRET_KEY has changed") from exc


def hint(plain: str) -> str:
    """What the console shows of a key: its last four characters."""
    return "…" + plain[-4:] if len(plain) >= 8 else "…"


if __name__ == "__main__":
    print(Fernet.generate_key().decode())
