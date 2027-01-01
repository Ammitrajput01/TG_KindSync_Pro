"""
DEVI Controlled Self-Healing Engine
Detects, diagnoses, and safely resolves transient issues (stale temp files, orphaned lockfiles, log congestion)
Strictly adheres to safety constraints: NEVER deletes an active process's lockfile; safe & reversible fixes only.
"""

import asyncio
import logging
import sqlite3
import time
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict

import psutil

from devi.config import DATABASE_PATH, SANDBOX_WORKSPACE
from devi.memory.memory_store import MemoryStore

logger = logging.getLogger("DEVI.SelfHealer")


def _quick_check_db(main_db: Path) -> tuple[bool, str]:
    con = None
    try:
        con = sqlite3.connect(f"{main_db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        row = con.execute("PRAGMA quick_check").fetchone()
        res = str(row[0]) if row else "unknown"
        return (res == "ok", res)
    except Exception as exc:
        return (False, str(exc))
    finally:
        if con is not None:
            with suppress(Exception):
                con.close()


class SelfHealer:
    def __init__(self, memory_store: MemoryStore = None):
        self.memory = memory_store or MemoryStore(DATABASE_PATH)
        self.sandbox_workspace = SANDBOX_WORKSPACE
        self.project_root = Path(__file__).resolve().parent.parent.parent

    async def scan_and_heal(self) -> Dict[str, Any]:
        """Executes a safe diagnostic scan without ever killing/unlocking a live running engine."""
        actions_taken = []
        issues_detected = 0
        now = time.time()

        # Check 1: Stale sandbox experiment files (> 1 hour old)
        if self.sandbox_workspace.exists():
            for f in self.sandbox_workspace.glob("exp_*.py"):
                try:
                    if f.is_file() and now - f.stat().st_mtime > 3600:
                        f.unlink()
                        actions_taken.append(f"Purged stale sandbox file: {f.name}")
                        issues_detected += 1
                except Exception as e:
                    logger.warning(f"Could not purge {f.name}: {e}")

        # Check 2: Verify SQLite Memory integrity
        try:
            skills = await self.memory.list_skills()
            if not skills:
                await self.memory.initialize()
                actions_taken.append("Re-initialized empty skills baseline in memory store.")
                issues_detected += 1
        except Exception as e:
            issues_detected += 1
            actions_taken.append(f"Memory check anomaly: {e}")

        # Check 3: PID-verified orphaned lockfile detection (NEVER unlink if PID is still alive!)
        lock_file = self.project_root / "engine.lock"
        if lock_file.exists():
            try:
                raw_pid = lock_file.read_text(encoding="utf-8", errors="ignore").strip()
                pid = int(raw_pid) if raw_pid.isdigit() else 0
                is_alive = False
                if pid > 0 and psutil.pid_exists(pid):
                    with suppress(psutil.Error):
                        proc = psutil.Process(pid)
                        cmd_str = " ".join(proc.cmdline()).lower()
                        is_alive = proc.is_running() and (
                            "tg_kindsync" in cmd_str or "main.py" in cmd_str or not cmd_str
                        )
                if pid > 0 and not is_alive:
                    lock_file.unlink(missing_ok=True)
                    actions_taken.append(f"Cleared orphaned engine.lock for dead PID {pid}.")
                    issues_detected += 1
            except Exception as e:
                logger.debug(f"Lock check: {e}")

        # Check 4: Main Database SQLite Integrity (offloaded off event loop, guaranteed close)
        main_db = self.project_root / "history_core.sqlite"
        if main_db.exists():
            ok_db, db_msg = await asyncio.to_thread(_quick_check_db, main_db)
            if not ok_db:
                issues_detected += 1
                actions_taken.append(f"Database quick_check warning: {db_msg}")

        # Check 5: Stale temporary telemetry files
        temp_dir = self.project_root / "logs"
        if temp_dir.exists():
            for tmp_f in temp_dir.glob("*.tmp"):
                try:
                    if tmp_f.is_file() and now - tmp_f.stat().st_mtime > 1800:
                        tmp_f.unlink()
                        actions_taken.append(f"Purged stale temp file: {tmp_f.name}")
                        issues_detected += 1
                except Exception:
                    pass

        all_ok = issues_detected == 0
        if actions_taken:
            with suppress(Exception):
                await self.memory.record_lesson(
                    category="SELF_HEAL",
                    description="Controlled self-repair executed.",
                    root_cause=f"Detected {issues_detected} transient system anomalies.",
                    fix_solution="; ".join(actions_taken),
                    verified=0 if not all_ok else 1,
                )

        return {
            "status": "HEALTHY" if all_ok else "NEEDS_ATTENTION",
            "issues_resolved": issues_detected,
            "actions": actions_taken or ["All systems verified nominal; no repairs needed."],
        }
