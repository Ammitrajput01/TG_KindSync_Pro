"""
Shared fail-closed Fernet encryption helper for Kind Doctor credentials & sessions.

Guarantees:
- Reuses a single persistent FERNET_KEY / ENCRYPTION_KEY from environment/.env.
- Never silently overwrites/rotates an existing non-empty key (prevents permanent data loss).
- Never silently stores raw plaintext when cryptography is unavailable (fails closed).
- Still allows reading legacy plaintext values during migration while re-encrypting on write.
"""

from __future__ import annotations

import logging
import os
from contextlib import suppress
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv, set_key

logger = logging.getLogger("DEVI.CryptoUtils")
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

try:
    from cryptography.fernet import Fernet, InvalidToken
    _HAS_FERNET = True
except ImportError:
    Fernet = None  # type: ignore[assignment]
    InvalidToken = Exception  # type: ignore[assignment]
    _HAS_FERNET = False


def get_fernet_cipher(create_if_missing: bool = True):
    """Returns a Fernet cipher backed by FERNET_KEY/ENCRYPTION_KEY in .env."""
    if not _HAS_FERNET:
        raise RuntimeError(
            "cryptography package is required for credential encryption; refusing plaintext fallback."
        )
    raw_key = os.getenv("FERNET_KEY") or os.getenv("ENCRYPTION_KEY") or ""
    key = raw_key.strip()
    if not key:
        if not create_if_missing:
            raise RuntimeError("FERNET_KEY is not configured.")
        key = Fernet.generate_key().decode("utf-8")
        env_path = ROOT_DIR / ".env"
        if env_path.exists():
            with suppress(Exception):
                set_key(str(env_path), "FERNET_KEY", key)
                if os.name != "nt":
                    os.chmod(env_path, 0o600)
        os.environ["FERNET_KEY"] = key
    elif len(key) < 32:
        raise RuntimeError(
            "Configured FERNET_KEY/ENCRYPTION_KEY is invalid (<32 chars); refusing to overwrite existing key."
        )
    return Fernet(key.encode("utf-8"))


def is_fernet_token(value: str) -> bool:
    return bool(value and value.startswith("gAAAAA"))


def encrypt_secret(plaintext: str) -> str:
    """Encrypts plaintext using Fernet. Fails closed if cryptography/key is unavailable."""
    if not plaintext:
        return ""
    cipher = get_fernet_cipher(create_if_missing=True)
    return cipher.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(stored: str, allow_legacy_plaintext: bool = True) -> str:
    """Decrypts Fernet ciphertext; raises on corrupt ciphertext, optionally returns legacy plaintext."""
    if not stored:
        return ""
    if is_fernet_token(stored):
        cipher = get_fernet_cipher(create_if_missing=False)
        try:
            return cipher.decrypt(stored.strip().encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise RuntimeError("Failed to decrypt stored credential (wrong FERNET_KEY or corrupt row).") from exc
    if allow_legacy_plaintext:
        return stored
    raise RuntimeError("Unencrypted credential encountered while legacy plaintext is disallowed.")


def ensure_strict_file_permissions(path: Path) -> None:
    """Restricts sensitive files to owner read/write (0600) on POSIX."""
    if os.name != "nt" and path.exists():
        with suppress(OSError):
            os.chmod(path, 0o600)

