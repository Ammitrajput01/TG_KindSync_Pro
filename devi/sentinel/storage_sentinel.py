"""
Autonomous Storage Sentinel (Safe 4-Pillar Cleaner).
- LogGuardian: reports oversized logs & rotates only when explicitly invoked.
- SQLiteZeroBloat: read-only WAL/DB size inspection (never deletes live DBs or sessions!).
- BackupGuardian: safe retention pruning matching *.sqlite only (keeps sidecars paired).
- TempReaper: clears stale *.tmp files older than max_age_sec.
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

logger = logging.getLogger("DEVI.StorageSentinel")
ROOT_DIR = Path(__file__).resolve().parent.parent.parent


def audit_storage(root_dir: Path = ROOT_DIR) -> dict[str, Any]:
    """Read-only storage health snapshot across logs, db_backups, and temp files."""
    logs_dir = root_dir / "logs"
    backups_dir = root_dir / "db_backups"
    log_bytes = sum(f.stat().st_size for f in logs_dir.glob("*") if f.is_file()) if logs_dir.exists() else 0
    backup_files = sorted(
        (f for f in backups_dir.glob("*.sqlite") if f.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ) if backups_dir.exists() else []
    db_file = root_dir / "history_core.sqlite"
    db_mb = round(db_file.stat().st_size / (1024 * 1024), 2) if db_file.exists() else 0.0
    wal_file = root_dir / "history_core.sqlite-wal"
    wal_mb = round(wal_file.stat().st_size / (1024 * 1024), 2) if wal_file.exists() else 0.0
    return {
        "logs_mb": round(log_bytes / (1024 * 1024), 2),
        "history_db_mb": db_mb,
        "history_wal_mb": wal_mb,
        "backup_count": len(backup_files),
        "backup_mb": round(sum(f.stat().st_size for f in backup_files) / (1024 * 1024), 2),
    }


def prune_safe_artifacts(
    root_dir: Path = ROOT_DIR,
    keep_backups: int = 7,
    temp_max_age_sec: int = 3600,
) -> dict[str, Any]:
    """Prunes old *.sqlite backup snapshots (paired with sidecars) and stale *.tmp files safely."""
    removed_backups = 0
    removed_temps = 0
    now = time.time()

    backups_dir = root_dir / "db_backups"
    if backups_dir.exists():
        # Match *.sqlite only — NEVER orphan -wal/-shm sidecars of retained snapshots!
        snaps = sorted(
            (f for f in backups_dir.glob("*.sqlite") if f.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old_snap in snaps[max(1, keep_backups):]:
            with suppress(OSError):
                old_snap.unlink(missing_ok=True)
                for ext in ("-wal", "-shm", "-journal"):
                    Path(f"{old_snap}{ext}").unlink(missing_ok=True)
                removed_backups += 1

    logs_dir = root_dir / "logs"
    if logs_dir.exists():
        for tmp_f in logs_dir.glob("*.tmp"):
            with suppress(OSError):
                if tmp_f.is_file() and now - tmp_f.stat().st_mtime > temp_max_age_sec:
                    tmp_f.unlink()
                    removed_temps += 1

    return {
        "removed_backups": removed_backups,
        "removed_temps": removed_temps,
        "after": audit_storage(root_dir),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(audit_storage(), indent=2))

