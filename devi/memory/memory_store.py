"""
DEVI Memory Store & Persistence
Lightweight SQLite Manager for Skills, Lessons, Benchmarks, and Proposals
with per-connection WAL/synchronous/busy_timeout PRAGMAs and safe upserts.
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiosqlite

from devi.config import DATABASE_PATH, DEVI_ROOT

logger = logging.getLogger("DEVI.Memory")

SCHEMA_FILE = DEVI_ROOT / "memory" / "schema.sql"
VALID_SKILL_STATUSES = {
    "DISCOVERED", "RESEARCHED", "TESTED", "VERIFIED", "PROPOSED", "ACTIVE", "DEPRECATED",
}
VALID_DECISIONS = {"APPROVED", "REJECTED"}


class MemoryStore:
    def __init__(self, db_path=DATABASE_PATH):
        self.db_path = Path(db_path)

    @asynccontextmanager
    async def _connect(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA synchronous=NORMAL;")
            await db.execute("PRAGMA busy_timeout=60000;")
            yield db

    async def initialize(self):
        """Creates tables & indexes from schema if not exists."""
        schema_sql = await asyncio.to_thread(SCHEMA_FILE.read_text, encoding="utf-8")
        async with self._connect() as db:
            await db.executescript(schema_sql)
            await db.commit()
            async with db.execute("SELECT COUNT(*) FROM skills") as cursor:
                count = (await cursor.fetchone())[0]
                if count == 0:
                    await self._seed_initial_skills(db)

    async def _seed_initial_skills(self, db):
        initial_skills = [
            ("natural_conversation", "Engage with user in natural multi-turn dialogue", "ACTIVE", "GREEN", "Foundation conversation capability"),
            ("self_eval_benchmarking", "Run internal logic, memory, and reasoning checks", "ACTIVE", "GREEN", "Phase 1 self-evaluation suite"),
            ("sandbox_code_execution", "Execute safe exploratory scripts in isolated sandbox", "ACTIVE", "GREEN", "Subprocess execution with timeout constraints"),
            ("multi_model_routing", "Query multiple AI providers with automatic fallback", "ACTIVE", "GREEN", "Unified HTTP model adapter"),
            ("upgrade_proposal_generator", "Generate formal evolution reports requiring user sign-off", "ACTIVE", "GREEN", "Human-in-the-loop protection"),
        ]
        for name, purpose, status, risk, learned in initial_skills:
            await db.execute(
                """INSERT OR IGNORE INTO skills (name, purpose, status, risk_level, learned_details)
                   VALUES (?, ?, ?, ?, ?)""",
                (name, purpose, status, risk, learned),
            )
        await db.commit()

    async def list_skills(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT id, name, purpose, status, version, risk_level FROM skills"
        params: tuple = ()
        if status:
            query += " WHERE status = ?"
            params = (status,)
        query += " ORDER BY id ASC"
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                return [dict(row) for row in await cursor.fetchall()]

    async def register_skill(
        self,
        name: str,
        purpose: str,
        status: str = "DISCOVERED",
        risk_level: str = "GREEN",
        learned_details: str = "",
        dependencies: str = "",
        test_plan: str = "",
        rollback_plan: str = "",
    ):
        async with self._connect() as db:
            await db.execute(
                """INSERT INTO skills
                   (name, purpose, status, risk_level, learned_details, dependencies, test_plan, rollback_plan, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(name) DO UPDATE SET
                       purpose = excluded.purpose,
                       status = CASE WHEN skills.status = 'ACTIVE' THEN skills.status ELSE excluded.status END,
                       risk_level = excluded.risk_level,
                       learned_details = excluded.learned_details,
                       dependencies = excluded.dependencies,
                       test_plan = excluded.test_plan,
                       rollback_plan = excluded.rollback_plan,
                       updated_at = CURRENT_TIMESTAMP""",
                (name, purpose, status, risk_level, learned_details, dependencies, test_plan, rollback_plan),
            )
            await db.commit()

    async def update_skill_status(self, name: str, status: str) -> bool:
        if status not in VALID_SKILL_STATUSES:
            raise ValueError(f"Invalid skill status: {status}")
        async with self._connect() as db:
            cur = await db.execute(
                "UPDATE skills SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE name = ?",
                (status, name),
            )
            await db.commit()
            return bool(cur.rowcount and cur.rowcount > 0)

    async def record_lesson(self, category: str, description: str, root_cause: str = "", fix_solution: str = "", verified: int = 1):
        async with self._connect() as db:
            await db.execute(
                """INSERT INTO lessons (category, description, root_cause, fix_solution, verified)
                   VALUES (?, ?, ?, ?, ?)""",
                (category, description, root_cause, fix_solution, int(bool(verified))),
            )
            await db.commit()

    async def record_benchmark(self, benchmark_name: str, score: float, max_score: float, execution_time_ms: float, details: Dict[str, Any]):
        async with self._connect() as db:
            await db.execute(
                """INSERT INTO benchmarks (benchmark_name, score, max_score, execution_time_ms, details_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (benchmark_name, score, max_score, execution_time_ms, json.dumps(details)),
            )
            await db.commit()

    async def get_latest_benchmarks(self, limit: int = 5) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 100))
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT benchmark_name, score, max_score, execution_time_ms, run_date FROM benchmarks ORDER BY id DESC LIMIT ?",
                (safe_limit,),
            ) as cursor:
                return [dict(row) for row in await cursor.fetchall()]

    async def create_upgrade_proposal(self, title: str, description: str, benefit: str, risk_level: str, resource_cost: str, rollback_plan: str) -> int:
        async with self._connect() as db:
            cursor = await db.execute(
                """INSERT INTO upgrade_proposals (title, description, benefit, risk_level, resource_cost, rollback_plan, status)
                   VALUES (?, ?, ?, ?, ?, ?, 'PENDING')""",
                (title, description, benefit, risk_level, resource_cost, rollback_plan),
            )
            await db.commit()
            return cursor.lastrowid

    async def get_pending_proposals(self) -> List[Dict[str, Any]]:
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM upgrade_proposals WHERE status = 'PENDING' ORDER BY id ASC"
            ) as cursor:
                return [dict(row) for row in await cursor.fetchall()]

    async def decide_proposal(self, proposal_id: int, decision: str) -> bool:
        dec = str(decision or "").upper().strip()
        if dec not in VALID_DECISIONS:
            raise ValueError(f"Invalid proposal decision: {decision}")
        async with self._connect() as db:
            cur = await db.execute(
                "UPDATE upgrade_proposals SET status = ?, decided_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'PENDING'",
                (dec, int(proposal_id)),
            )
            await db.commit()
            return bool(cur.rowcount and cur.rowcount > 0)

    async def append_conversation(self, session_id: str, role: str, content: str, model_used: str = "DEVI-Brain"):
        async with self._connect() as db:
            await db.execute(
                "INSERT INTO conversation_history (session_id, role, content, model_used) VALUES (?, ?, ?, ?)",
                (session_id, role, content, model_used),
            )
            await db.commit()

    async def get_recent_history(self, session_id: str, limit: int = 10) -> List[Dict[str, str]]:
        safe_limit = max(1, min(int(limit), 200))
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT role, content FROM conversation_history WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, safe_limit),
            ) as cursor:
                history = [dict(row) for row in await cursor.fetchall()]
                return history[::-1]
