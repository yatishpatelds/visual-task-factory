"""Encryption of client API keys at rest.

VTF_SECRET_KEY holds the master key (a Fernet key) and lives only in the
server's environment, never in the database. Generate one with:

    python -m api.crypto

To replace the master key (for example once a year, or if it may have leaked):

    1. Put the old key in VTF_PREVIOUS_SECRET_KEYS (comma-separated if several)
       and a new one in VTF_SECRET_KEY, then restart: stored keys still decrypt.
    2. Run `python -m api.crypto rotate` (in Docker:
       `docker compose exec api python -m api.crypto rotate`): every stored key
       is encrypted again with the new master key.
    3. Remove VTF_PREVIOUS_SECRET_KEYS and restart.
"""

from __future__ import annotations

import os
import sys

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class SecretKeyMissing(RuntimeError):
    pass


def _key(value: str, name: str) -> Fernet:
    try:
        return Fernet(value.encode())
    except ValueError as exc:
        raise SecretKeyMissing(f"{name} is not a valid key: generate one with `python -m api.crypto`") from exc


def _fernet() -> MultiFernet:
    """The current key first (it encrypts), then any previous ones (decrypt only)."""
    current = os.environ.get("VTF_SECRET_KEY", "").strip()
    if not current:
        raise SecretKeyMissing("VTF_SECRET_KEY is not set: generate one with `python -m api.crypto`")
    previous = [k.strip() for k in os.environ.get("VTF_PREVIOUS_SECRET_KEYS", "").split(",") if k.strip()]
    return MultiFernet([_key(current, "VTF_SECRET_KEY")] +
                       [_key(k, "VTF_PREVIOUS_SECRET_KEYS") for k in previous])


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretKeyMissing("A stored key cannot be decrypted: VTF_SECRET_KEY has changed "
                               "(put the old key in VTF_PREVIOUS_SECRET_KEYS)") from exc


def rotate_all() -> tuple[int, int]:
    """Encrypt every stored API key again with the current master key.
    Returns (rotated, unreadable): unreadable keys are left as they are."""
    from sqlalchemy import select

    from api.db import session
    from api.models import Connection

    f = _fernet()
    rotated = unreadable = 0
    with session() as s:
        for conn in s.scalars(select(Connection)):
            try:
                conn.key_encrypted = f.rotate(conn.key_encrypted.encode()).decode()
                rotated += 1
            except InvalidToken:
                unreadable += 1
        s.commit()
    return rotated, unreadable


def hint(plain: str) -> str:
    """What the console shows of a key: its last four characters."""
    return "…" + plain[-4:] if len(plain) >= 8 else "…"


if __name__ == "__main__":
    if sys.argv[1:] == ["rotate"]:
        done, bad = rotate_all()
        print(f"{done} stored keys now use the current VTF_SECRET_KEY")
        if bad:
            sys.exit(f"{bad} stored keys could not be decrypted with any key given; they were left unchanged")
    elif sys.argv[1:]:
        sys.exit("usage: python -m api.crypto [rotate]")
    else:
        print(Fernet.generate_key().decode())
