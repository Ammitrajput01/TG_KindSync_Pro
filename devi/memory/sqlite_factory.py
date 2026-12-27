"""
Shared SQLite WAL connection factory and performance index bootstrapper.
"""

import sqlite3
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Iterator, Union

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = BASE_DIR / "history_core.sqlite"
_WAL_INITIALIZED: set = set()


def connect_sqlite(
    db_path: Union[str, Path] = DEFAULT_DB_PATH,
    timeout: float = 30.0,
    read_only: bool = False,
) -> sqlite3.Connection:
    """Opens a tuned SQLite connection with WAL (initialized once), NORMAL sync, 16MB cache, and 60s busy timeout."""
    p = Path(db_path)
    if read_only:
        conn = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True, timeout=timeout)
    else:
        conn = sqlite3.connect(str(p), timeout=timeout)
        key = str(p.resolve())
        if key not in _WAL_INITIALIZED:
            with suppress(Exception):
                conn.execute("PRAGMA journal_mode=WAL;")
                _WAL_INITIALIZED.add(key)
        with suppress(Exception):
            conn.execute("PRAGMA synchronous=NORMAL;")
        with suppress(Exception):
            conn.execute("PRAGMA wal_autocheckpoint=5000;")
    with suppress(Exception):
        import os
        _is_termux = bool(os.environ.get("TERMUX_VERSION") or os.environ.get("PREFIX", "").startswith("/data/data/com.termux"))
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute(f"PRAGMA mmap_size={0 if _is_termux else 67108864};")
        conn.execute("PRAGMA cache_size=-16000;")
        conn.execute("PRAGMA busy_timeout=60000;")
    return conn


@contextmanager
def sqlite_session(
    db_path: Union[str, Path] = DEFAULT_DB_PATH,
    timeout: float = 30.0,
    read_only: bool = False,
    immediate: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Context manager that opens a tuned SQLite connection and always closes it on exit."""
    conn = connect_sqlite(db_path=db_path, timeout=timeout, read_only=read_only)
    try:
        if immediate and not read_only:
            conn.execute("BEGIN IMMEDIATE;")
        yield conn
        if not read_only and conn.in_transaction:
            conn.commit()
    except Exception:
        if not read_only and conn.in_transaction:
            with suppress(Exception):
                conn.rollback()
        raise
    finally:
        with suppress(Exception):
            conn.close()


def ensure_performance_indexes(db_path: Union[str, Path] = DEFAULT_DB_PATH) -> int:
    """Idempotently creates hot-path indexes for existing tables in history_core.sqlite."""
    p = Path(db_path)
    if not p.exists():
        return 0
    ddl_list = [
        "CREATE INDEX IF NOT EXISTS idx_forwarded_completed_at ON forwarded(completed_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_forwarded_target ON forwarded(target_chat, target_topic, msg_id);",
        "CREATE INDEX IF NOT EXISTS idx_topic_items_chat_id ON telegram_topic_items(chat_id, id DESC);",
        "CREATE INDEX IF NOT EXISTS idx_clone_jobs_status ON telegram_clone_jobs(status, id DESC);",
        "CREATE INDEX IF NOT EXISTS idx_dossier_username_nocase ON telegram_users_dossier(username COLLATE NOCASE);",
        "CREATE INDEX IF NOT EXISTS idx_member_history_chat_join ON member_history(chat_id, joined_at DESC);",
    ]
    created = 0
    with sqlite_session(p, timeout=30.0) as conn:
        for ddl in ddl_list:
            with suppress(Exception):
                conn.execute(ddl)
                created += 1
    return created

