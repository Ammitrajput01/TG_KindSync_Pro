"""
Unified Session Health & Telegram Logout Watchdog.

Tracks authentication health across ALL linked auto-enrollers:
- Udemy (udemy_enroller.py)
- Steam Web (game_radar.py + steam_enroller.py jwt/refresh)
- Epic Games (game_radar.py)
- GOG.com (edu_deals_radar.py)
- IndieGala (edu_deals_radar.py)

Design invariants:
- Never prints or stores secrets/cookies/tokens.
- Immediate Telegram alert on active -> expired transition.
- Cooldown deduplication (default 12h) while remaining expired (zero spam every 4h).
- Immediate "Session Restored" message on expired -> active recovery.
- Transient network/5xx blips NEVER trigger false logout alerts.
- Never-linked accounts ('not_linked') stay silent until linked.
- Routes alerts to Games & Enrollers Hub topic #64 ('games_hub_health') AND admin DMs.
"""

from __future__ import annotations

import html
import json
import logging
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session

logger = logging.getLogger("DEVI.SessionWatchdog")

ADMIN_IDS = (1553619403, 759038032)
DEFAULT_COOLDOWN_SEC = 12 * 3600.0
DEFAULT_GAMES_HUB_ID = -1005639210240
DEFAULT_HEALTH_TOPIC_ID = 64

PLATFORM_META: dict[str, dict[str, str]] = {
    "udemy": {
        "label": "Udemy",
        "url": "https://www.udemy.com/",
        "action": "DM me <code>/udemy_cookie access_token=...; client_id=...</code> bhejo ya Server Firefox me Udemy login karo.",
    },
    "steam": {
        "label": "Steam Web",
        "url": "https://store.steampowered.com/",
        "action": "Server Firefox kholkar Steam login karo (7-month auto-refresh JWT nikal jayega).",
    },
    "epic": {
        "label": "Epic Games",
        "url": "https://store.epicgames.com/",
        "action": "Server Firefox kholkar Epic Games login karo.",
    },
    "gog": {
        "label": "GOG.com",
        "url": "https://www.gog.com/",
        "action": "Server Firefox kholkar GOG login karo.",
    },
    "indiegala": {
        "label": "IndieGala",
        "url": "https://www.indiegala.com/",
        "action": "Server Firefox kholkar IndieGala login karo.",
    },
}


def get_telegram_bot_token() -> str:
    """Loads Telegram bot token from env or workspace .env fallback (never logs token)."""
    keys = ("DEVI_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "KIND_DOC_BOT_TOKEN")
    for k in keys:
        v = os.getenv(k, "").strip().strip('"').strip("'")
        if v:
            return v
    env_candidates = (
        Path(__file__).resolve().parents[2] / ".env",
        Path.cwd() / ".env",
    )
    for ep in env_candidates:
        if not ep.exists():
            continue
        try:
            env_map: dict[str, str] = {}
            for line in ep.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln = line.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                ek, ev = ln.split("=", 1)
                env_map[ek.strip()] = ev.strip().strip('"').strip("'")
            for k in keys:
                if env_map.get(k):
                    return env_map[k]
        except Exception:
            continue
    return ""


def ensure_session_watchdog_tables(db_path=DEFAULT_DB_PATH) -> None:
    with sqlite_session(db_path, timeout=15.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS session_health_alerts (
                platform TEXT PRIMARY KEY,
                state TEXT DEFAULT 'unknown',
                account_name TEXT DEFAULT '',
                last_reason TEXT DEFAULT '',
                last_alert_at REAL DEFAULT 0,
                updated_at REAL DEFAULT 0
            )
            """
        )
        conn.commit()


def _resolve_health_targets(db_path=DEFAULT_DB_PATH) -> list[tuple[int, int | None]]:
    targets: list[tuple[int, int | None]] = []
    hub_chat = DEFAULT_GAMES_HUB_ID
    hub_topic: int | None = DEFAULT_HEALTH_TOPIC_ID
    try:
        with sqlite_session(db_path, timeout=10.0, read_only=True) as conn:
            row = conn.execute(
                "SELECT chat_id, topic_id FROM telegram_hq_system_topics WHERE topic_key = 'games_hub_health' LIMIT 1"
            ).fetchone()
            if row and row[0] and row[1]:
                hub_chat, hub_topic = int(row[0]), int(row[1])
    except Exception:
        pass
    targets.append((hub_chat, hub_topic))
    for adm in ADMIN_IDS:
        targets.append((int(adm), None))
    return targets


def send_telegram_html_chunks(
    targets: list[tuple[int, int | None]],
    text: str,
    *,
    token: str = "",
    max_chunk: int = 3850,
    timeout: int = 12,
    header_prefix: str = "",
) -> int:
    """
    Sends HTML Telegram messages safely split on newline boundaries so zero items
    or details are ever truncated. Adds (Part i/n) when split across multiple messages.
    Retries once on HTTP 429 retry_after.
    """
    import urllib.error

    tok = token or get_telegram_bot_token()
    if not tok or not text or not targets:
        return 0

    lines = text.split("\n")
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for ln in lines:
        # Hard-guard single ultra-long line
        if len(ln) > max_chunk:
            if cur:
                chunks.append("\n".join(cur))
                cur, cur_len = [], 0
            for start in range(0, len(ln), max_chunk):
                chunks.append(ln[start : start + max_chunk])
            continue
        add_len = len(ln) + (1 if cur else 0)
        if cur and cur_len + add_len > max_chunk:
            chunks.append("\n".join(cur))
            cur = [ln]
            cur_len = len(ln)
        else:
            cur.append(ln)
            cur_len += add_len
    if cur:
        chunks.append("\n".join(cur))

    total_parts = len(chunks)
    sent_messages = 0
    for idx, chunk in enumerate(chunks, 1):
        payload_text = chunk
        if total_parts > 1:
            part_tag = f"<i>(Part {idx}/{total_parts})</i>\n"
            if idx > 1 and header_prefix:
                payload_text = f"{header_prefix} {part_tag}{chunk}"
            else:
                payload_text = f"{part_tag}{chunk}"
        for chat_id, thread_id in targets:
            body: dict[str, Any] = {
                "chat_id": int(chat_id),
                "text": payload_text[:4096],
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
            if thread_id is not None:
                body["message_thread_id"] = int(thread_id)
            raw = json.dumps(body).encode("utf-8")
            for attempt in range(2):
                try:
                    req = urllib.request.Request(
                        f"https://api.telegram.org/bot{tok}/sendMessage",
                        data=raw,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=timeout):
                        sent_messages += 1
                    break
                except urllib.error.HTTPError as he:
                    if he.code == 429 and attempt == 0:
                        try:
                            retry_after = min(int((json.loads(he.read().decode("utf-8", errors="ignore")).get("parameters") or {}).get("retry_after") or 2), 10)
                        except Exception:
                            retry_after = 2
                        time.sleep(retry_after)
                        continue
                    logger.debug(f"Chunked Telegram HTTP note ({chat_id}/{thread_id}): {he.code}")
                    break
                except Exception as exc:
                    logger.debug(f"Chunked Telegram send note ({chat_id}/{thread_id}): {exc}")
                    break
    return sent_messages


def format_watchdog_status_lines(db_path=DEFAULT_DB_PATH) -> list[str]:
    """Returns compact HTML status lines for all tracked platforms (zero secrets)."""
    rows = {r["platform"]: r for r in get_all_session_health(db_path=db_path)}
    lines: list[str] = []
    for key in ("steam", "epic", "gog", "indiegala", "udemy"):
        meta = PLATFORM_META.get(key, {"label": key.title()})
        row = rows.get(key)
        st = row["state"] if row else "not_linked"
        acc = (row.get("account_name") or "—") if row else "Not linked"
        ico = "🟢" if st == "active" else ("🔴" if st == "expired" else "⚪")
        lines.append(f"  • {ico} <b>{html.escape(meta['label'])}</b>: <code>{html.escape(st)}</code> (<code>{html.escape(acc)}</code>)")
    return lines


def _default_send_telegram(targets: list[tuple[int, int | None]], text: str) -> int:
    return send_telegram_html_chunks(targets, text, timeout=12)


def report_session_state(
    platform: str,
    state: str,
    *,
    account_name: str = "",
    reason: str = "",
    db_path=DEFAULT_DB_PATH,
    notify_telegram: bool = True,
    cooldown_sec: float = DEFAULT_COOLDOWN_SEC,
    now_ts: float | None = None,
    sender: Callable[[list[tuple[int, int | None]], str], int] | None = None,
) -> dict[str, Any]:
    """
    Records a platform session state and fires cooldown-deduped Telegram alerts.
    Valid states: 'active', 'expired', 'not_linked', 'transient'.
    """
    key = (platform or "").strip().lower()
    st = (state or "").strip().lower()
    if st not in ("active", "expired", "not_linked", "transient"):
        raise ValueError(f"Unsupported session state: {state!r}")

    ensure_session_watchdog_tables(db_path)
    now = float(time.time() if now_ts is None else now_ts)
    meta = PLATFORM_META.get(
        key,
        {"label": key.title() or "Enroller", "url": "", "action": "Server Firefox me login refresh karo."},
    )
    safe_reason = (reason or "").strip()[:300]
    safe_acc = (account_name or "").strip()[:120]

    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        prev = conn.execute(
            "SELECT state, account_name, last_reason, last_alert_at FROM session_health_alerts WHERE platform = ?",
            (key,),
        ).fetchone()
    prev_state = str(prev[0]) if prev else "unknown"
    prev_acc = str(prev[1]) if prev else ""
    prev_alert_at = float(prev[3] or 0.0) if prev else 0.0

    # Transient blips never overwrite a known auth state and never send false logout alerts.
    if st == "transient":
        return {"platform": key, "state": prev_state, "alerted": False, "alert_type": "none", "transient_ignored": True}

    alert_type = "none"
    message = ""
    if st == "expired":
        if prev_state != "expired" or prev_alert_at <= 0.0 or (now - prev_alert_at) >= float(cooldown_sec):
            alert_type = "expired" if prev_state != "expired" else "expired_reminder"
            title = "SESSION LOGOUT ALERT" if alert_type == "expired" else "SESSION STILL LOGGED OUT"
            acc_disp = safe_acc or prev_acc or "Linked Account"
            url_line = f'🌐 <a href="{html.escape(meta["url"])}">{html.escape(meta["url"])}</a>\n' if meta["url"] else ""
            reason_line = f"📌 <b>Reason:</b> <code>{html.escape(safe_reason)}</code>\n" if safe_reason else ""
            message = (
                f"🚨 <b>{title}: {html.escape(meta['label'])}</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>Account:</b> <code>{html.escape(acc_disp)}</code>\n"
                f"{reason_line}"
                f"{url_line}"
                f"🔧 <b>Fix:</b> {meta['action']}"
            )
    elif st == "active" and prev_state == "expired":
        alert_type = "restored"
        acc_disp = safe_acc or prev_acc or "Linked Account"
        message = (
            f"✅ <b>SESSION RESTORED: {html.escape(meta['label'])}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Account:</b> <code>{html.escape(acc_disp)}</code>\n"
            f"🟢 Auto-enroller dubara active hai!"
        )

    sent_count = 0
    new_alert_at = prev_alert_at
    if message and notify_telegram:
        targets = _resolve_health_targets(db_path=db_path)
        send_fn = sender or _default_send_telegram
        sent_count = int(send_fn(targets, message) or 0)
        if sent_count > 0:
            new_alert_at = now
        elif alert_type in ("expired", "expired_reminder"):
            # Do not burn cooldown if delivery failed completely.
            new_alert_at = prev_alert_at

    final_acc = safe_acc or prev_acc
    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO session_health_alerts (platform, state, account_name, last_reason, last_alert_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform) DO UPDATE SET
                state=excluded.state,
                account_name=excluded.account_name,
                last_reason=excluded.last_reason,
                last_alert_at=excluded.last_alert_at,
                updated_at=excluded.updated_at
            """,
            (key, st, final_acc, safe_reason, new_alert_at, now),
        )
        conn.commit()

    return {
        "platform": key,
        "state": st,
        "prev_state": prev_state,
        "alerted": sent_count > 0,
        "sent_count": sent_count,
        "alert_type": alert_type,
    }


def get_all_session_health(db_path=DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    ensure_session_watchdog_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        rows = conn.execute(
            "SELECT platform, state, account_name, last_reason, last_alert_at, updated_at "
            "FROM session_health_alerts ORDER BY platform"
        ).fetchall()
    return [
        {
            "platform": str(r[0]),
            "state": str(r[1]),
            "account_name": str(r[2] or ""),
            "last_reason": str(r[3] or ""),
            "last_alert_at": float(r[4] or 0.0),
            "updated_at": float(r[5] or 0.0),
        }
        for r in rows
    ]
