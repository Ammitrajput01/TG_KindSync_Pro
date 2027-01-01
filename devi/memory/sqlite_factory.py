"""
Shared SQLite WAL connection factory and performance index bootstrapper.
"""

import os
import sqlite3
import threading
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Iterator, Union

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = BASE_DIR / "history_core.sqlite"
_WAL_INITIALIZED: set = set()
_WAL_LOCK = threading.Lock()


def invalidate_wal_cache(db_path: Union[str, Path] = DEFAULT_DB_PATH) -> None:
    """Clears cached WAL initialization state after DB deletion/recreation."""
    resolved = str(Path(db_path).resolve())
    with _WAL_LOCK:
        _WAL_INITIALIZED.discard(resolved)
        to_drop = [k for k in _WAL_INITIALIZED if isinstance(k, tuple) and k[0] == resolved]
        for k in to_drop:
            _WAL_INITIALIZED.discard(k)


def connect_sqlite(
    db_path: Union[str, Path] = DEFAULT_DB_PATH,
    timeout: float = 30.0,
    read_only: bool = False,
) -> sqlite3.Connection:
    """Opens a tuned SQLite connection with WAL (inode-checked), NORMAL sync, ~8MB cache, and caller-scoped busy timeout."""
    p = Path(db_path)
    if read_only:
        conn = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True, timeout=timeout)
    else:
        conn = sqlite3.connect(str(p), timeout=timeout)
        resolved = str(p.resolve())
        try:
            ino = p.stat().st_ino
        except OSError:
            ino = 0
        key = (resolved, ino)
        with _WAL_LOCK:
            needs_wal = key not in _WAL_INITIALIZED
        if needs_wal:
            with suppress(Exception):
                row = conn.execute("PRAGMA journal_mode=WAL;").fetchone()
                if row and str(row[0]).lower() == "wal":
                    with _WAL_LOCK:
                        _WAL_INITIALIZED.add(key)
        with suppress(Exception):
            conn.execute("PRAGMA synchronous=NORMAL;")
        with suppress(Exception):
            conn.execute("PRAGMA wal_autocheckpoint=5000;")
    with suppress(Exception):
        _is_termux = bool(os.environ.get("TERMUX_VERSION") or os.environ.get("PREFIX", "").startswith("/data/data/com.termux"))
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute(f"PRAGMA mmap_size={0 if _is_termux else 67108864};")
        conn.execute("PRAGMA cache_size=-8000;")
        busy_ms = int(max(0.0, float(timeout)) * 1000)
        conn.execute(f"PRAGMA busy_timeout={busy_ms};")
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
        "CREATE INDEX IF NOT EXISTS idx_deferred_flood_retry ON deferred_flood_queue(retry_after);",
        "CREATE INDEX IF NOT EXISTS idx_clone_sessions_updated ON group_clone_sessions(updated_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_deleted_radar_created ON deleted_radar_cache(created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_deleted_radar_msg_id ON deleted_radar_cache(msg_id);",
        "CREATE INDEX IF NOT EXISTS idx_udemy_hist_status_at ON udemy_enrolled_history(status, enrolled_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_game_freebies_notified ON game_freebies_history(notified_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_game_claimed_at ON game_claimed_history(claimed_at DESC);",
    ]
    created = 0
    with sqlite_session(p, timeout=30.0) as conn:
        for ddl in ddl_list:
            with suppress(Exception):
                conn.execute(ddl)
                created += 1
    return created
