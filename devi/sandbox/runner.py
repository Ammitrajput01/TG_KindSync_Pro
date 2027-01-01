"""
DEVI Sandbox Execution Runner
Runs experimental or testing scripts with scrubbed environment, isolated Python (-I),
bounded stdout/stderr capture, UUID temp filenames, and full process-tree cleanup.
"""

import asyncio
import os
import signal
import sys
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict

from devi.config import MAX_EXECUTION_TIMEOUT_SECONDS, SANDBOX_WORKSPACE

MAX_OUTPUT_BYTES = 256 * 1024  # 256 KB cap per stream to prevent OOM floods


def _build_scrubbed_env() -> Dict[str, str]:
    """Passes only minimal OS runtime vars — never leaks .env API keys or Telegram tokens."""
    allow = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")
    return {k: v for k, v in os.environ.items() if k in allow}


async def _read_bounded(stream: asyncio.StreamReader, limit: int = MAX_OUTPUT_BYTES) -> bytes:
    chunks = []
    total = 0
    while True:
        chunk = await stream.read(4096)
        if not chunk:
            break
        if total < limit:
            take = chunk[: limit - total]
            chunks.append(take)
            total += len(take)
    return b"".join(chunks)


def _kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if os.name == "nt":
        with suppress(Exception):
            import subprocess
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=5)
    else:
        with suppress(Exception):
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    with suppress(Exception):
        proc.kill()


class SandboxRunner:
    def __init__(self, workspace_dir: Path = SANDBOX_WORKSPACE):
        self.workspace = workspace_dir
        self.workspace.mkdir(parents=True, exist_ok=True)

    async def execute_code(self, code: str, timeout: int = MAX_EXECUTION_TIMEOUT_SECONDS) -> Dict[str, Any]:
        """Writes code to a UUID temp file inside SANDBOX_WORKSPACE and runs it isolated."""
        capped_timeout = max(1, min(int(timeout), 60))
        temp_file = self.workspace / f"exp_{uuid.uuid4().hex}.py"
        proc = None
        try:
            temp_file.write_text(code, encoding="utf-8")
            start_time = time.perf_counter()

            kwargs: Dict[str, Any] = {
                "stdout": asyncio.subprocess.PIPE,
                "stderr": asyncio.subprocess.PIPE,
                "cwd": str(self.workspace),
                "env": _build_scrubbed_env(),
            }
            if os.name != "nt":
                kwargs["start_new_session"] = True

            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                str(temp_file),
                **kwargs,
            )

            try:
                stdout_bytes, stderr_bytes, _ = await asyncio.wait_for(
                    asyncio.gather(
                        _read_bounded(proc.stdout),
                        _read_bounded(proc.stderr),
                        proc.wait(),
                    ),
                    timeout=capped_timeout,
                )
                elapsed_ms = (time.perf_counter() - start_time) * 1000
                return {
                    "success": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "stdout": stdout_bytes.decode("utf-8", errors="replace"),
                    "stderr": stderr_bytes.decode("utf-8", errors="replace"),
                    "elapsed_ms": elapsed_ms,
                    "timed_out": False,
                }
            except asyncio.TimeoutError:
                _kill_process_tree(proc)
                with suppress(Exception):
                    await asyncio.wait_for(proc.wait(), timeout=3)
                return {
                    "success": False,
                    "returncode": -1,
                    "stdout": "",
                    "stderr": f"Execution timed out after {capped_timeout} seconds.",
                    "elapsed_ms": capped_timeout * 1000,
                    "timed_out": True,
                }
        finally:
            if proc is not None and proc.returncode is None:
                _kill_process_tree(proc)
            if temp_file.exists():
                with suppress(OSError):
                    temp_file.unlink()
