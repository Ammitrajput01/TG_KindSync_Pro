# CLAUDE CODE — SUPREME AGENTIC CONFIGURATION

## 1. Token Optimization & Context Efficiency (CRITICAL)
- Minimize token usage by keeping responses dense, actionable, and concise.
- Never output full files when only a small diff is needed.
- Use ripgrep / AST graph queries instead of bulk file reads.
- Always check local AST graphs before scanning broad directories.

## 2. Autonomous Free AI Model Hub Orchestration
- You have access to the local PC Universal Free AI Hub (`free_ai_hub`):
  - **Active Free Engines**: Groq (`openai/gpt-oss-120b`), OpenRouter (`:free`), Google Gemini (`gemini-2.5-flash`), NVIDIA NIM (`qwen/qwen4-35b-a3b`).
  - **Fast Boilerplate / Drafting**: `$env:PYTHONPATH = '.agents'; .venv\Scripts\python.exe -m free_ai_hub.cli query --category fast ...`
  - **Complex Decisions**: `$env:PYTHONPATH = '.agents'; .venv\Scripts\python.exe -m free_ai_hub.cli council ...`

## 3. Core Runtime & Acceleration Architecture
- **Forwarder (`tg_kindsync_pro.py` + `fast_transfer.py`)**: 40-socket MTProto striping with `_call_with_reconnect` per-chunk socket auto-reconnect, `cryptg 0.6.0`, `uvloop 0.23.0` (Linux ARM64), `libnative_fast.so` (`native_fast.c` C-ABI), and `get_hardware_profile()`.
- **Operator Bot (`devi/operator/telegram_bot.py`)**: Separated `/fwstatus`, `/botstatus`, `/ytstatus`, `/allstatus`; YouTube Lookahead N+1 Prefetch + Live `%` + SQLite Playlist Checkpoint + `1080p`/Max Auto (`bgutil` `127.0.0.1:4416` + optional `aria2c`); Safe `24h` Stale Cache Sweeper (`sweep_stale_cache`).
- **Kind Doctor HQ (`-1003942399840`)**: Per-Chat `🗑️ [<Chat>] Deleted` Topics (`devi/operator/deleted_radar.py`) + `⚡ AI & Antigravity Quota Radar` + Web Dashboard (`:8080`, `/api/kinddoc/telemetry`).

## 4. Strict Safety & Push Policy
- NEVER automatically push commits (`git push`) or deploy to Oracle Cloud VPS without explicit user instructions.
- All code edits must be verified locally first (`pytest tests/` and `tests/run_all_tests.py`).

## 5. Permanent Master Admin Telegram Accounts
- Primary 1: `@Kinddoctor4u` (ID: `1553619403`)
- Primary 2: `@Ammitrajput1` (ID: `759038032`)

## 6. Standard Backup Naming Rule
- Pattern: `[prefix]_[Day]_[Date]-[Month]-[Year]_[Time-12hAM-PM].[ext]`
- Display: `[Day], [Date] [Month] [Year] | [HH]:[MM] [AM/PM]`

## 7. Language & Tone
- Always communicate with the user in warm, natural Roman Hinglish.
