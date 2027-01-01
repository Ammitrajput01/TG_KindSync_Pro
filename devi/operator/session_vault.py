#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Kind Doctor Universal Telethon Session Vault
Provides lock-free, concurrent MTProto access across multiple background daemons
using in-memory StringSession architecture and Fernet-encrypted multi-tenant storage.
"""

import os
import sys
import asyncio
import shutil
import sqlite3
import logging
from pathlib import Path
from typing import Tuple, Optional, Dict, List, Set
from contextlib import suppress
from dotenv import load_dotenv, set_key

from telethon import TelegramClient
from telethon.sessions import StringSession

from devi.memory.sqlite_factory import sqlite_session
from devi.operator.crypto_utils import (
    _HAS_FERNET,
    ensure_strict_file_permissions,
    get_fernet_cipher as _shared_get_fernet_cipher,
)

logger = logging.getLogger("SessionVault")

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")

try:
    API_ID = int(str(os.getenv("API_ID", "0")).strip().strip("'").strip('"') or "0")
except (ValueError, TypeError):
    API_ID = 0
API_HASH = os.getenv("API_HASH", "").strip().strip("'").strip('"')
if API_HASH and "hash" in API_HASH.lower():
    API_HASH = ""
if not API_ID or not API_HASH:
    logger.warning("[!] API_ID/API_HASH not configured in environment; MTProto vault connects will fail closed.")
BOT_TOKEN = os.getenv("DEVI_TELEGRAM_BOT_TOKEN", "").strip().strip("'").strip('"')

SESSION_STRING_FILE = ROOT_DIR / "data" / "session_string.txt"
DB_PATH = ROOT_DIR / "history_core.sqlite"

# In-memory registry of active user clients and running jobs for graceful cancellation upon disconnect
_active_user_clients: Dict[int, List[TelegramClient]] = {}
_running_user_jobs: Dict[int, List[asyncio.Task]] = {}

# Master Admin Telegram IDs (Strictly Primary 1: 1553619403, Primary 2: 759038032)
MASTER_ADMIN_IDS: Set[int] = {1553619403, 759038032}

# Background Worker Session Pool for non-master multi-tenant tasks
WORKER_SESSION_POOL: List[str] = ["session_account2", "session_account3", "session_bot_scanner", "session_scanner"]

# ---------------------------------------------------------------------------
# Fernet Encryption & Key Management
# ---------------------------------------------------------------------------

def get_fernet_cipher():
    """Retrieves persistent Fernet cipher without ever overwriting an existing invalid key."""
    if not _HAS_FERNET:
        return None
    try:
        return _shared_get_fernet_cipher(create_if_missing=True)
    except RuntimeError as exc:
        logger.error(f"[!] Fernet key error: {exc}")
        return None


def encrypt_session_string(raw_session: str) -> str:
    """Encrypts raw StringSession to Fernet ciphertext token (fails closed if Fernet unavailable)."""
    if not raw_session:
        return ""
    cipher = _shared_get_fernet_cipher(create_if_missing=True)
    return cipher.encrypt(raw_session.strip().encode("utf-8")).decode("utf-8")

def decrypt_session_string(encrypted_token: str) -> Optional[str]:
    """Decrypts Fernet ciphertext token back to raw StringSession."""
    if not encrypted_token:
        return None
    if encrypted_token.startswith("b64:"):
        import base64
        try:
            return base64.b64decode(encrypted_token[4:].encode("utf-8")).decode("utf-8")
        except Exception:
            return None
    if _HAS_FERNET:
        try:
            cipher = get_fernet_cipher()
            if cipher:
                return cipher.decrypt(encrypted_token.strip().encode("utf-8")).decode("utf-8")
        except Exception:
            pass
    # Fallback for legacy unencrypted session strings if any exist
    if len(encrypted_token) > 50 and not encrypted_token.startswith("gAAAAA"):
        return encrypted_token.strip()
    return None

def mask_phone_number(phone: str) -> str:
    """Masks phone number for safe logging (e.g. +91*****3210)."""
    if not phone:
        return "***"
    phone_clean = phone.strip()
    if len(phone_clean) >= 8:
        return f"{phone_clean[:3]}*****{phone_clean[-4:]}"
    return "***"

# ---------------------------------------------------------------------------
# Global Master Session Management
# ---------------------------------------------------------------------------

def get_persisted_session_string() -> Optional[str]:
    """Retrieves cached StringSession from environment or data directory."""
    s_env = os.getenv("TELEGRAM_STRING_SESSION", "").strip()
    if s_env and len(s_env) > 50:
        return s_env
    if SESSION_STRING_FILE.exists():
        try:
            val = SESSION_STRING_FILE.read_text(encoding="utf-8").strip()
            if len(val) > 50:
                return val
        except Exception:
            pass
    return None

def save_persisted_session_string(s_str: str):
    """Saves valid StringSession string to .env and data directory with strict 0600 permissions."""
    if not s_str or len(s_str) < 50:
        return
    SESSION_STRING_FILE.parent.mkdir(parents=True, exist_ok=True)
    with suppress(Exception):
        SESSION_STRING_FILE.write_text(s_str.strip(), encoding="utf-8")
        ensure_strict_file_permissions(SESSION_STRING_FILE)
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        with suppress(Exception):
            set_key(str(env_path), "TELEGRAM_STRING_SESSION", s_str.strip())
            ensure_strict_file_permissions(env_path)
    os.environ["TELEGRAM_STRING_SESSION"] = s_str.strip()


async def export_session_file_to_string(session_file_path: Path, persist_global: bool = False) -> Optional[str]:
    """Extracts base64 StringSession from an existing SQLite .session file using online SQLite backup."""
    if not session_file_path.exists() or session_file_path.stat().st_size == 0 or not API_ID or not API_HASH:
        return None

    stem = session_file_path.stem
    temp_stem = f"temp_vault_export_{stem}_{os.getpid()}_{id(asyncio.current_task())}"
    temp_sess = ROOT_DIR / f"{temp_stem}.session"
    client = None
    try:
        # Use SQLite online backup API to avoid torn reads under WAL concurrency
        src_conn = sqlite3.connect(f"{session_file_path.resolve().as_uri()}?mode=ro", uri=True, timeout=10.0)
        try:
            dst_conn = sqlite3.connect(str(temp_sess), timeout=10.0)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        client = TelegramClient(
            str(ROOT_DIR / temp_stem),
            API_ID,
            API_HASH,
            device_model="Samsung Galaxy S24 Ultra",
            system_version="Android 14",
            app_version="10.14.5",
        )
        await client.connect()
        if await client.is_user_authorized():
            s_str = StringSession.save(client.session)
            if persist_global:
                save_persisted_session_string(s_str)
            return s_str
    except Exception as e:
        logger.warning(f"[!] Session Vault export error: {e}")
    finally:
        if client is not None:
            with suppress(Exception):
                await client.disconnect()
        with suppress(Exception):
            temp_sess.unlink(missing_ok=True)
            for ext in ["-journal", "-wal", "-shm"]:
                (ROOT_DIR / f"{temp_stem}.session{ext}").unlink(missing_ok=True)
    return None

# ---------------------------------------------------------------------------
# Multi-Tenant SQLite Database Storage (Encrypted at Rest)
# ---------------------------------------------------------------------------

def init_linked_sessions_table():
    """Initializes the multi-tenant encrypted session table with full schema migrations."""
    try:
        with sqlite_session(DB_PATH, timeout=30.0) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS telegram_linked_sessions (
                    user_id INTEGER PRIMARY KEY,
                    phone_number TEXT,
                    account_name TEXT,
                    username TEXT,
                    session_string TEXT,
                    is_active INTEGER DEFAULT 1,
                    connected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            with suppress(Exception):
                conn.execute("ALTER TABLE telegram_linked_sessions ADD COLUMN connected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP")
            conn.commit()
    except Exception as e:
        logger.warning(f"[!] Warning initializing telegram_linked_sessions: {e}")

init_linked_sessions_table()

def get_user_linked_session(user_id: int) -> Optional[str]:
    """Retrieves and decrypts active StringSession strictly for a specific Telegram User ID."""
    try:
        with sqlite_session(DB_PATH, timeout=20.0, read_only=True) as conn:
            row = conn.execute(
                "SELECT session_string FROM telegram_linked_sessions WHERE user_id = ? AND is_active = 1",
                (user_id,),
            ).fetchone()
            if row and row[0]:
                return decrypt_session_string(row[0])
    except Exception as e:
        logger.error(f"[!] Error retrieving linked session for user {user_id}: {e}")
    return None

def save_linked_user_session(user_id: int, phone: str, session_str: str, name: str = "", username: str = "") -> bool:
    """Encrypts with Fernet and saves linked user session in SQLite database."""
    if not session_str or len(session_str) < 50:
        return False
    try:
        encrypted_token = encrypt_session_string(session_str)
        with sqlite_session(DB_PATH, timeout=30.0, immediate=True) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO telegram_linked_sessions
                (user_id, phone_number, account_name, username, session_string, is_active, connected_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (user_id, phone.strip(), name.strip(), username.strip(), encrypted_token))
            conn.commit()
            logger.info(f"✅ Securely saved encrypted session for user {user_id} ({mask_phone_number(phone)})")
            return True
    except Exception as e:
        logger.error(f"[!] Error saving encrypted session for {user_id}: {e}")
        return False

def delete_linked_user_session(user_id: int) -> bool:
    """
    Deletes user session from database, disconnects any active clients,
    and cancels running jobs gracefully.
    """
    active_clients = _active_user_clients.pop(user_id, [])
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        running_loop = None
    for c in active_clients:
        if c.is_connected() and running_loop is not None:
            with suppress(Exception):
                running_loop.create_task(c.disconnect())

    running_tasks = _running_user_jobs.pop(user_id, [])
    for task in running_tasks:
        if not task.done():
            task.cancel()

    try:
        with sqlite_session(DB_PATH, timeout=30.0, immediate=True) as conn:
            conn.execute("DELETE FROM telegram_linked_sessions WHERE user_id = ?", (user_id,))
            conn.commit()
            logger.info(f"🗑️ Successfully deleted session and disconnected client for user {user_id}")
            return True
    except Exception as e:
        logger.error(f"[!] Error unlinking session for {user_id}: {e}")
        return False

def register_user_job_task(user_id: int, task: asyncio.Task):
    """Registers a background scan/clone task for graceful lifecycle management."""
    pruned = [t for t in _running_user_jobs.get(user_id, []) if not t.done()]
    pruned.append(task)
    _running_user_jobs[user_id] = pruned

def get_all_active_linked_sessions() -> list:
    """Returns all active linked user sessions (metadata only, session decrypted on demand)."""
    try:
        with sqlite_session(DB_PATH, timeout=20.0, read_only=True) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT user_id, phone_number, account_name, username, connected_at FROM telegram_linked_sessions WHERE is_active = 1"
            ).fetchall()
            return [dict(r) for r in rows]
    except Exception:
        return []

# ---------------------------------------------------------------------------
# Strict Isolation Telethon Client Builder
# ---------------------------------------------------------------------------

async def get_user_client(telegram_user_id: int) -> Optional[TelegramClient]:
    """
    Builds and returns an authorized Telethon client STRICTLY AND ONLY for the specified telegram_user_id.
    
    ISOLATION GUARANTEE:
    - Never falls back to another user's session.
    - Never allows another user or admin to borrow this session.
    - If unauthorized or expired, marks is_active = 0.
    """
    s_user = get_user_linked_session(telegram_user_id)
    if not s_user:
        return None

    try:
        c = TelegramClient(
            StringSession(s_user),
            API_ID,
            API_HASH,
            device_model="Samsung Galaxy S24 Ultra",
            system_version="Android 14",
            app_version="10.9.2",
            lang_code="en",
            system_lang_code="en-US",
        )
        await c.connect()
        if await c.is_user_authorized():
            # Track active client for lifecycle management, pruning disconnected instances
            existing = [cl for cl in _active_user_clients.get(telegram_user_id, []) if cl.is_connected()]
            existing.append(c)
            _active_user_clients[telegram_user_id] = existing
            return c
        await c.disconnect()
        # Mark inactive if revoked in Telegram app
        with sqlite_session(DB_PATH, timeout=20.0, immediate=True) as conn:
            conn.execute("UPDATE telegram_linked_sessions SET is_active = 0 WHERE user_id = ?", (telegram_user_id,))
            conn.commit()
    except Exception as e:
        logger.warning(f"Error connecting isolated user client for {telegram_user_id}: {e}")
    return None

async def get_vault_client_for_target(preferred_user_id: Optional[int] = None) -> Tuple[TelegramClient, str]:
    """
    Resolves an authorized MTProto Client with strict fail-closed tenant isolation.
    - Never escalates anonymous bot (1087968824), negative chat IDs, or None/0 to Master Admin.
    - Worker pool extractions never overwrite the global Master StringSession.
    """
    if not API_ID or not API_HASH:
        raise RuntimeError("API_ID and API_HASH must be configured in environment before connecting MTProto.")
    uid_int = int(preferred_user_id) if preferred_user_id is not None else None
    is_master = bool(uid_int is not None and uid_int > 0 and uid_int in MASTER_ADMIN_IDS)

    # 1. Check preferred user's isolated session
    if uid_int is not None and uid_int > 0:
        user_c = await get_user_client(uid_int)
        if user_c:
            return user_c, "user"

    # 2. For non-master / anonymous / unspecified callers, allocate from Worker Pool (persist_global=False!)
    if not is_master:
        for w_stem in WORKER_SESSION_POOL:
            w_path = ROOT_DIR / f"{w_stem}.session"
            if w_path.exists() and w_path.stat().st_size > 0:
                extracted = await export_session_file_to_string(w_path, persist_global=False)
                if extracted:
                    w_client = None
                    try:
                        w_client = TelegramClient(
                            StringSession(extracted), API_ID, API_HASH,
                            device_model="Samsung Galaxy S24 Ultra", system_version="Android 14", app_version="10.14.5",
                        )
                        await w_client.connect()
                        if await w_client.is_user_authorized():
                            return w_client, "worker"
                        await w_client.disconnect()
                    except Exception:
                        if w_client is not None:
                            with suppress(Exception):
                                await w_client.disconnect()
        if not BOT_TOKEN:
            raise RuntimeError("DEVI_TELEGRAM_BOT_TOKEN is missing; cannot fall back to Bot client.")
        bot_client = TelegramClient(StringSession(), API_ID, API_HASH)
        await bot_client.start(bot_token=BOT_TOKEN)
        return bot_client, "bot"

    # 3. For verified Master Admin ONLY: Check global System Master StringSession
    s_str = get_persisted_session_string()
    if s_str:
        client = None
        try:
            client = TelegramClient(
                StringSession(s_str), API_ID, API_HASH,
                device_model="Samsung Galaxy S24 Ultra", system_version="Android 14", app_version="10.14.5",
            )
            await client.connect()
            if await client.is_user_authorized():
                return client, "user"
            await client.disconnect()
        except Exception as e:
            if client is not None:
                with suppress(Exception):
                    await client.disconnect()
            logger.warning(f"[!] Master StringSession connect warning: {e}")

    # 4. For verified Master Admin: Extract from candidate system session files on disk
    candidate_sessions = [
        "session_account_9403",
        "session_forwarder",
        "session_scanner",
        "session_account_9081",
        "session_user",
    ]
    for sess_stem in candidate_sessions:
        f_path = ROOT_DIR / f"{sess_stem}.session"
        if f_path.exists() and f_path.stat().st_size > 0:
            extracted_str = await export_session_file_to_string(f_path, persist_global=True)
            if extracted_str:
                client = None
                try:
                    client = TelegramClient(
                        StringSession(extracted_str), API_ID, API_HASH,
                        device_model="Samsung Galaxy S24 Ultra", system_version="Android 14", app_version="10.14.5",
                    )
                    await client.connect()
                    if await client.is_user_authorized():
                        return client, "user"
                    await client.disconnect()
                except Exception:
                    if client is not None:
                        with suppress(Exception):
                            await client.disconnect()

    # 5. Final Fallback to Bot Token Client
    if not BOT_TOKEN:
        raise RuntimeError("No authorized session and DEVI_TELEGRAM_BOT_TOKEN is missing.")
    bot_client = TelegramClient(StringSession(), API_ID, API_HASH)
    await bot_client.start(bot_token=BOT_TOKEN)
    return bot_client, "bot"


async def get_vault_client(preferred_type: str = "user") -> Tuple[TelegramClient, str]:
    """Default vault client resolver; honors preferred_type='bot' explicitly."""
    if preferred_type == "bot":
        if not API_ID or not API_HASH or not BOT_TOKEN:
            raise RuntimeError("API_ID/API_HASH/BOT_TOKEN required for bot vault client.")
        bot_client = TelegramClient(StringSession(), API_ID, API_HASH)
        await bot_client.start(bot_token=BOT_TOKEN)
        return bot_client, "bot"
    return await get_vault_client_for_target(preferred_user_id=next(iter(MASTER_ADMIN_IDS)))
