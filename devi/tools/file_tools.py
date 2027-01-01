"""
DEVI Operator Tool: Safe File Operations
Allows read-only inspection, search, and summary of workspace files and logs.
Enforces strict boundary containment (is_relative_to) and credential/DB deny-list.
"""

from collections import deque
from pathlib import Path
from typing import Any, Dict, List

from devi.config import PROJECT_ROOT

PROTECTED_EXTENSIONS = {
    ".session", ".session-journal", ".session-wal", ".session-shm",
    ".key", ".pem", ".ppk",
    ".sqlite", ".sqlite-wal", ".sqlite-shm", ".sqlite-journal",
    ".sqlite3", ".db", ".db-wal", ".db-shm", ".db-journal",
    ".env",
}
PROTECTED_FILES = {
    ".env", "free_ai_keys.env", "cookies.txt", "dashboard_users.json",
    "oracle_key_latest.key", "history_core.sqlite", "devi_memory.sqlite",
    "mitm_mcp_traffic.db", "session_forwarder.session", "session_string.txt",
}


class FileTools:
    def __init__(self, root_dir: Path = PROJECT_ROOT):
        self.root = Path(root_dir).resolve()

    def _is_protected(self, target: Path) -> bool:
        name_l = target.name.lower()
        if name_l in PROTECTED_FILES or name_l.startswith(".env."):
            return True
        if target.suffix.lower() in PROTECTED_EXTENSIONS:
            return True
        if "kind_doctor_browser_profile" in {p.lower() for p in target.parts}:
            return True
        return False

    def search_files(self, pattern: str, max_results: int = 20) -> List[str]:
        """Searches files matching glob pattern strictly inside root, excluding secrets/hidden dirs."""
        if not pattern or ".." in pattern or Path(pattern).is_absolute():
            return []
        matches = []
        for path in self.root.rglob(pattern):
            try:
                resolved = path.resolve()
                if not resolved.is_relative_to(self.root):
                    continue
            except OSError:
                continue
            if any(part.startswith(".") or part in ("__pycache__", "node_modules") for part in path.parts):
                continue
            if self._is_protected(resolved):
                continue
            matches.append(str(resolved.relative_to(self.root)))
            if len(matches) >= max_results:
                break
        return matches

    def read_text_file(self, relative_path: str, max_lines: int = 100) -> Dict[str, Any]:
        """Safely reads a text file strictly inside root while blocking sensitive assets."""
        try:
            target = (self.root / relative_path).resolve()
        except OSError:
            return {"error": "Access Denied: Invalid path."}

        if not target.is_relative_to(self.root):
            return {"error": "Access Denied: Path traversal outside project boundary."}

        if self._is_protected(target):
            return {"error": f"Security Protection: '{target.name}' is a protected production asset."}

        if not target.is_file():
            return {"error": f"File '{relative_path}' does not exist."}

        try:
            capped_lines = max(1, min(int(max_lines), 500))
            with open(target, "r", encoding="utf-8", errors="replace") as f:
                lines = [f.readline(4096) for _ in range(capped_lines)]
            return {
                "file": relative_path,
                "lines_read": len(lines),
                "content": "".join(lines),
            }
        except Exception as e:
            return {"error": f"Could not read file: {e}"}

    def inspect_logs(self, log_dir_name: str = "logs", tail_lines: int = 30) -> Dict[str, Any]:
        """Reads bounded tail of the latest .log file strictly inside root (OOM-safe)."""
        try:
            log_dir = (self.root / log_dir_name).resolve()
        except OSError:
            return {"error": "Access Denied: Invalid log directory."}

        if not log_dir.is_relative_to(self.root):
            return {"error": "Access Denied: Path traversal outside project boundary."}

        if not log_dir.is_dir():
            return {"status": "No log directory found.", "entries": []}

        log_files = sorted(log_dir.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not log_files:
            return {"status": "No .log files present.", "entries": []}

        latest_log = log_files[0]
        capped_tail = max(1, min(int(tail_lines), 200))
        try:
            tail_buf: deque[str] = deque(maxlen=capped_tail)
            total = 0
            with open(latest_log, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    tail_buf.append(line[:2048])
                    total += 1
            return {
                "file": latest_log.name,
                "total_lines": total,
                "tail": "".join(tail_buf),
            }
        except Exception as e:
            return {"error": f"Error reading log: {e}"}
