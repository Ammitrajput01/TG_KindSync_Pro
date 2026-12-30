# TG KindSync Pro & Kind Doctor Bot — Master Deep Engineering Audit & Optimization Blueprint

**Audit Date:** Wednesday, 30 December 2026 | 07:35 PM IST
**Target Environment:** Oracle Cloud ARM64 (`aarch64`, 1 vCPU, 5.8 GiB RAM, 45 GB Disk, Ubuntu 24.04, Kernel `7.0.0-1013-oracle`) + Local Windows Dev Repo

---

## Executive Summary of Live Server State

| Metric / Service | Observed State | Risk / Waste |
| :--- | :--- | :--- |
| **CPU / RAM / Swap** | 1 vCPU, `1.2 GiB / 5.8 GiB` RAM, **`0B` Swap** | Zero OOM buffer during `ffmpeg` / 1.9 GB split uploads |
| **`tg-dashboard.service`** | **`activating (auto-restart)` crash-loop** | Port `8080` conflict with `tg-sentinel.service` (`PID 702352`) |
| **`sentinel_observer.py`** | **2 duplicate processes** (`PID 702350` + `924232`) | ~82 MB wasted RAM + duplicate polling |
| **`logs/` & `db_backups/`** | `logs/` = `73 MB`, `db_backups/` = `130 MB`, WAL = `9.2 MB` | Unbounded disk growth over time |
| **Network Congestion** | Default Cubic | Sub-optimal throughput on high-latency cloud links (needs `BBR`) |

---

## P0 — Critical Bugs & Security Vulnerabilities (Fix First)

### 1. Runtime Crashes & Data/History Bugs
1. **`BoundedLRUCache.pop()` Missing (`tg_kindsync_pro.py:1679` vs `L1424-1436`)**
   - `StateManager.daemon_writer` calls `self.ram_cache.pop(k, None)` on retry failure, but `BoundedLRUCache` does not implement `pop()`, raising `AttributeError` and crashing the writer task.
2. **Broken DuckDB / SQLite Column Name (`polyglot_accelerator.py:100-141`)**
   - `DuckDBVectorScanner.check_duplicate_ids()` queries `source_msg_id` against `forwarded`, whereas `StateManager.start()` (`tg_kindsync_pro.py:1462`) defines column `msg_id`. Both DuckDB and SQLite fallback silently fail and return `set()`.
3. **`aiohttp.ClientSession` Leak (`devi/operator/deep_cloner.py:838-856`)**
   - `publish_topic_summary_and_index()` creates a new `aiohttp.ClientSession` per call and never closes it, leaking sockets/connectors on every completed topic.
4. **DLQ & Topic-Creation Silent Failures (`tg_kindsync_pro.py:5265-5313`, `deep_cloner.py:695-736, 1381-1545`)**
   - `scanner_dlq` deduplicates only by `(chat, msg)` (dropping `target_chat`/`target_topic`) and never archives completed DLQ entries from `dead_letter.jsonl`.
   - `DeepClonerEngine.clone_topic_stream()` silently drops messages after 3 `FloodWaitError`s without writing to DLQ.
   - `get_or_create_target_topic()` falls back to `return 1` (General topic) if topic creation fails 3 times, risking misrouting topic files into General.
5. **Udemy `504` False-Positive Enrollment (`devi/operator/udemy_enroller.py:669-670`)**
   - HTTP `504` gateway timeouts in `submit_checkout_items()` are recorded as `"enrolled"` without verifying ownership via Udemy API, permanently skipping un-enrolled courses.
6. **Duplicate Bot Polling Risk (`devi/operator/telegram_bot.py:2461, 15057`) & Session Clone Race (`sentinel_observer.py:104-114`)**
   - `DeviTelegramBot` lacks a PID/`flock` lock (`409 Conflict` risk if started twice).
   - `sentinel_observer.py` copies `session_forwarder.session` to `observer_session.session`, risking `AuthKeyDuplicatedError`.

### 2. Security Vulnerabilities (`web_dashboard.py` & `telegram_bot.py`)
1. **Unauthenticated Telemetry on `0.0.0.0:8080` (`web_dashboard.py:910, 2006-2010`)**
   - `/api/status`, `/api/system/telemetry`, `/api/polyglot/status`, `/api/kinddoc/telemetry` bypass `_auth_middleware`, exposing host OS, RAM/CPU/disk, LAN IP, active file names, and DB counts publicly.
2. **RBAC Bypass in Raw Socket Fallback (`web_dashboard.py:3084-3089`)**
   - `_handle_raw_client()` checks Bearer token validity but ignores `role`, allowing `viewer` tokens to invoke admin endpoints (`/api/auth/create_user`, `/api/auth/delete_user`, `/api/clear_dlq`, `/api/backup`).
   - Also `_handle_raw_client()` (`L3033`) reads only `4096` bytes, truncating larger JSON POST payloads.
3. **Hardcoded Fallback Secrets & Default Admin (`web_dashboard.py:158-162, 432-435`, `telegram_bot.py:95-102`)**
   - Default `"Amit" / "Amit@123"` seeded in `DashboardAuthManager._init_db()`, plus hardcoded `API_ID` / `API_HASH` fallbacks.
4. **Unbounded SSH Subprocesses (`telegram_bot.py:14364, 14441, 14498`)**
   - `/vps`, `/live`, `/vpsflush` invoke `ssh -o StrictHostKeyChecking=no` without a timeout on `communicate()`.

---

## P1 — Oracle VPS (1-vCPU ARM64) & Event-Loop Performance Upgrades

### 1. Server-Level Fixes (`Ubuntu 24.04 aarch64`)
1. **Eliminate Service Conflicts**:
   - Disable `tg-dashboard.service` (or separate `tg-sentinel` and `tg-dashboard` cleanly) and kill duplicate `sentinel_observer.py` (`~82 MB` RAM saved + stops 24×7 systemd crash-loop).
2. **Memory & OOM Protection (`zram` + `2 GB` Swapfile)**:
   - Install `systemd-zram-generator` (`zstd`, 50% RAM compressed swap, priority `100`) + `2 GB` disk swap fallback (`vm.swappiness=150` with zram or `10` with disk-only).
3. **Network Throughput (`TCP BBR`)**:
   - Enable `net.core.default_qdisc=fq` and `net.ipv4.tcp_congestion_control=bbr` in `/etc/sysctl.d/99-bbr.conf` for faster Telegram MTProto upload/download recovery.
4. **Disk Hygiene (`logrotate` + `db_backups` Cap)**:
   - Configure `logrotate` for `~/TG_KindSync_Pro/logs/*.log` (daily, keep 5 compressed, max 10 MB) and keep latest 5 snapshots in `db_backups/`.

### 2. Asyncio & 1-vCPU Bottleneck Fixes
1. **`uvloop` Drop-In Event Loop**:
   - Enable `uvloop.install()` on Linux in `tg_kindsync_pro.py`, `devi/operator/telegram_bot.py`, and `web_dashboard.py` (2×–4× lower event-loop/socket overhead alongside `cryptg`).
2. **Remove Event-Loop Blocking Calls**:
   - `tg_kindsync_pro.py`: remove `time.sleep(0.02)` (`L4857`), move `VACUUM` (`L5527`) and `os.system("chmod ...")` (`L2459`) off the loop, and offload `engine_control.json` / telemetry JSON writes.
   - `devi/operator/telegram_bot.py`: replace sync `sqlite3.connect` calls (`L716, 729, 751, 769, 8507`) with `asyncio.to_thread` or `aiosqlite`; stream large uploads instead of `df.read()` (`L8243`).
   - `devi/operator/deep_cloner.py`: route `get_or_create_target_topic` and `publish_topic_summary_and_index` DB queries through `asyncio.to_thread` / `sqlite_session` and add index on `telegram_group_topics(chat_id, LOWER(TRIM(topic_title)))`.
   - `devi/operator/deleted_radar.py`: reuse one shared `aiohttp.ClientSession`, remove `CREATE TABLE` from every `record_message()` (`L46-75`), and prune by timestamp interval instead of `msg_id % 50`.
   - `web_dashboard.py`: move sync SQLite/file handlers (`L2189, 2236, 2268, 2584, 2643, 2656`) to `asyncio.to_thread`, and delete temporary backup snapshots after `FileResponse`.
3. **1-vCPU `yt-dlp` / `ffmpeg` Guard (`devi/operator/media_downloader.py`)**:
   - Cap `ffmpeg` with `-threads 1` and run `yt-dlp` / `aria2c` under `nice -n 10` (with `--concurrent-fragments 2` instead of `8`, and buffered 1 MB async file writes instead of 16,000 `to_thread` calls/GB).
   - Remove runtime `pip install --upgrade yt-dlp` (`L103-137`) from the live bot process.
4. **Stop Over-Aggressive `gc.collect()`**:
   - Replace per-item `gc.collect()` (`tg_kindsync_pro.py:4653`, `deep_cloner.py:1515`) with periodic thresholded sweeps (e.g., every 100 heavy transfers >50 MB) so `libjemalloc2` can work without stop-the-world pauses.

---

## P2 — Feature & Architecture Upgrades

1. **Deduplicate & Modularize Monoliths**:
   - Delete root `polyglot_accelerator.py` duplicate (keep `devi/operator/polyglot_accelerator.py` as single source of truth).
   - Share caption sanitizer, strip-rule compiler, and `extract_topic_id_from_updates` between `tg_kindsync_pro.py` and `devi/operator/deep_cloner.py`.
   - Split `telegram_bot.py` (`13,972` lines) into `devi/operator/handlers/` (`youtube`, `cloner`, `udemy`, `medical`, `admin_hq`, `moderation`) and `tg_kindsync_pro.py` (`9,817` lines) into `core/state.py`, `core/pipeline.py`, `core/headers.py`.
2. **YouTube Pipeline (`media_downloader.py` & `telegram_bot.py`)**:
   - Fast-fail on permanent errors (private/deleted/copyright) instead of retrying all 3–4 strategies.
   - Pre-filter formats with `-S "res:1080,vcodec:h264,acodec:aac"` and `<2000M` check before downloading.
   - Add `yt-dlp-ejs` + Deno check for 2026 PO Token / JS challenge resilience.
3. **Udemy Auto-Enroller (`udemy_enroller.py`)**:
   - Cache `slug -> course_id` in SQLite to avoid redundant API lookups.
   - Add `Coursevania` `wp-admin/admin-ajax.php` POST scraper and Udemy free-catalog API discovery (`/api-2.0/courses/?price=price-free`), plus pre-filtering by `language`/`rating` if configured.
   - Replace sync `urllib.request.urlopen` alerts with async HTTP and reduce 1,500 sequential TLS handshakes via `seen_inner` smart course-URL filtering.

---

## P3 — Polyglot & Future Native Acceleration

- **Immediate (Low-Risk Python/Cython)**: `uvloop` + `orjson` + `cryptg` + `libjemalloc2` already cover 95% of MTProto and JSON/event-loop bottlenecks with zero compiler maintenance.
- **Future Native CLIs (Rust / Blood `v1.0+`)**: Once `anomalyco/blood` reaches `v1.0` (audited crypto/ownership), heavy offline tasks (massive log/index parsing like `bjq`/`bgrep`, SQLite deduplication, media hash verification) can run as standalone zero-GC native binaries without touching Python's GIL.

