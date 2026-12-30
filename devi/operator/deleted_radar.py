"""Deleted-Message Admin DM & Kind Doctor HQ Radar for Telethon MTProto."""

from __future__ import annotations

import asyncio
import html
import logging
import sqlite3
import time
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path

import aiohttp
from telethon import events

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, connect_sqlite as get_db_conn

logger = logging.getLogger("DEVI.DeletedRadar")

DEFAULT_HQ_CHAT_ID = -1003942399840
DEFAULT_ADMIN_IDS = (1553619403, 759038032)
CACHE_TTL_SECONDS = 24 * 3600


def ensure_radar_tables() -> None:
    """Create SQLite tables for 24h message cache and HQ system topics."""
    with get_db_conn() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS deleted_radar_cache ("
            "chat_id INTEGER NOT NULL, "
            "msg_id INTEGER NOT NULL, "
            "sender_id INTEGER, "
            "sender_name TEXT, "
            "chat_title TEXT, "
            "text TEXT, "
            "media_type TEXT, "
            "created_at REAL NOT NULL, "
            "PRIMARY KEY (chat_id, msg_id))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS telegram_hq_system_topics ("
            "topic_key TEXT PRIMARY KEY, "
            "chat_id INTEGER NOT NULL, "
            "topic_id INTEGER NOT NULL, "
            "topic_title TEXT, "
            "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
        )


_LAST_RADAR_PRUNE_TS: float = 0.0


def record_message(
    chat_id: int,
    msg_id: int,
    sender_id: int | None,
    sender_name: str,
    chat_title: str,
    text: str,
    media_type: str = "",
    now_ts: float | None = None,
) -> None:
    """Store incoming message metadata for 24h so deleted messages can be recovered."""
    ts = now_ts if now_ts is not None else time.time()
    ensure_radar_tables()
    with get_db_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO deleted_radar_cache "
            "(chat_id, msg_id, sender_id, sender_name, chat_title, text, media_type, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                int(chat_id),
                int(msg_id),
                int(sender_id) if sender_id is not None else None,
                (sender_name or "Unknown")[:120],
                (chat_title or str(chat_id))[:120],
                (text or "")[:1500],
                (media_type or "")[:40],
                float(ts),
            ),
        )
        # Time-based opportunistic prune of expired (>24h) entries (every 10 min)
        global _LAST_RADAR_PRUNE_TS
        if ts - _LAST_RADAR_PRUNE_TS >= 600:
            _LAST_RADAR_PRUNE_TS = ts
            conn.execute("DELETE FROM deleted_radar_cache WHERE created_at < ?", (ts - CACHE_TTL_SECONDS,))


def pop_deleted_records(chat_id: int | None, msg_ids: Iterable[int]) -> list[dict]:
    """Fetch and remove cached message metadata for deleted message IDs."""
    ids = [int(m) for m in msg_ids if m is not None]
    if not ids:
        return []
    ensure_radar_tables()
    placeholders = ",".join("?" for _ in ids)
    with get_db_conn() as conn:
        if chat_id is not None:
            rows = conn.execute(
                f"SELECT chat_id, msg_id, sender_id, sender_name, chat_title, text, media_type, created_at "
                f"FROM deleted_radar_cache WHERE chat_id = ? AND msg_id IN ({placeholders})",
                [int(chat_id), *ids],
            ).fetchall()
            conn.execute(
                f"DELETE FROM deleted_radar_cache WHERE chat_id = ? AND msg_id IN ({placeholders})",
                [int(chat_id), *ids],
            )
        else:
            rows = conn.execute(
                f"SELECT chat_id, msg_id, sender_id, sender_name, chat_title, text, media_type, created_at "
                f"FROM deleted_radar_cache WHERE msg_id IN ({placeholders})",
                ids,
            ).fetchall()
            conn.execute(
                f"DELETE FROM deleted_radar_cache WHERE msg_id IN ({placeholders})",
                ids,
            )
    return [
        {
            "chat_id": r[0],
            "msg_id": r[1],
            "sender_id": r[2],
            "sender_name": r[3],
            "chat_title": r[4],
            "text": r[5],
            "media_type": r[6],
            "created_at": r[7],
        }
        for r in rows
    ]


async def resolve_hq_topic(
    session: aiohttp.ClientSession,
    bot_token: str,
    hq_chat_id: int,
    topic_key: str,
    topic_title: str,
    icon_color: int = 0xFB6F92,
) -> int | None:
    """Return cached HQ forum topic ID or create it once via Bot API."""
    if not bot_token or not hq_chat_id:
        return None
    ensure_radar_tables()
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT topic_id FROM telegram_hq_system_topics WHERE topic_key = ? AND chat_id = ?",
            (topic_key, int(hq_chat_id)),
        ).fetchone()
        if row and row[0]:
            return int(row[0])

    url = f"https://api.telegram.org/bot{bot_token}/createForumTopic"
    try:
        async with session.post(
            url,
            json={"chat_id": int(hq_chat_id), "name": topic_title[:64], "icon_color": icon_color},
            timeout=12,
        ) as resp:
            if resp.status == 200:
                data = await resp.json()
                tid = data.get("result", {}).get("message_thread_id")
                if tid:
                    with get_db_conn() as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO telegram_hq_system_topics "
                            "(topic_key, chat_id, topic_id, topic_title, updated_at) "
                            "VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)",
                            (topic_key, int(hq_chat_id), int(tid), topic_title[:64]),
                        )
                    return int(tid)
    except (aiohttp.ClientError, sqlite3.Error, OSError, TimeoutError) as exc:
        logger.debug(f"HQ topic create error ({topic_key}): {exc}")
    return None


def format_deleted_topic_meta(chat_id: int, chat_title: str) -> tuple[str, str]:
    """Build deterministic SQLite key and <=64-char HQ forum topic title per source chat."""
    clean = " ".join(str(chat_title or f"Chat {chat_id}").split()).strip()
    key = f"deleted_radar:{int(chat_id)}"
    title = f"🗑️ [{clean[:38]}] Deleted"[:64]
    return key, title


_RECENT_RELAYED_DELETES: dict[tuple[int, int], float] = {}


def _is_duplicate_relay(chat_id: int, msg_id: int, ttl_sec: float = 10.0) -> bool:
    """Prevent duplicate Telegram alerts when 2+ linked accounts observe the same group delete."""
    now = time.monotonic()
    if len(_RECENT_RELAYED_DELETES) > 500:
        stale = [k for k, ts in _RECENT_RELAYED_DELETES.items() if now - ts > ttl_sec]
        for k in stale:
            _RECENT_RELAYED_DELETES.pop(k, None)
    key = (int(chat_id), int(msg_id))
    prev = _RECENT_RELAYED_DELETES.get(key)
    if prev is not None and (now - prev) < ttl_sec:
        return True
    _RECENT_RELAYED_DELETES[key] = now
    return False


def attach_deleted_radar(
    client,
    bot_token: str,
    hq_chat_id: int = DEFAULT_HQ_CHAT_ID,
    admin_ids: tuple[int, ...] = DEFAULT_ADMIN_IDS,
    account_label: str = "",
) -> None:
    """Attach non-blocking NewMessage cache + MessageDeleted relay to a Telethon client."""
    if not client or not bot_token:
        return
    if getattr(client, "_deleted_radar_attached", False):
        return
    client._deleted_radar_attached = True

    @client.on(events.NewMessage())
    async def _cache_incoming(event):
        try:
            chat_id = event.chat_id
            if not chat_id or int(chat_id) == int(hq_chat_id):
                return
            msg = event.message
            if not msg or getattr(msg, "out", False):
                return
            sender = await event.get_sender()
            chat = await event.get_chat()
            s_id = getattr(sender, "id", None)
            uname = getattr(sender, "username", None)
            fname = getattr(sender, "first_name", "") or ""
            s_name = f"@{uname}" if uname else (fname or str(s_id or "Unknown"))
            c_title = getattr(chat, "title", None) or getattr(chat, "first_name", None) or str(chat_id)
            m_type = "media" if getattr(msg, "media", None) else "text"
            txt = getattr(msg, "raw_text", None) or ""
            if txt or m_type == "media":
                record_message(int(chat_id), int(msg.id), s_id, s_name, c_title, txt, m_type)
        except (sqlite3.Error, OSError, ValueError) as exc:
            logger.debug(f"Deleted radar cache skip: {exc}")

    @client.on(events.MessageDeleted())
    async def _on_deleted(event):
        nonlocal account_label
        try:
            chat_id = getattr(event, "chat_id", None)
            if chat_id and int(chat_id) == int(hq_chat_id):
                return
            records = pop_deleted_records(chat_id, getattr(event, "deleted_ids", []) or [])
            if not records:
                return
            if not account_label:
                with suppress(Exception):
                    _me = await client.get_me()
                    _un = getattr(_me, "username", None)
                    _fn = getattr(_me, "first_name", "") or ""
                    account_label = f"@{_un}" if _un else (_fn or str(getattr(_me, "id", "Primary")))
            async with aiohttp.ClientSession() as session:
                send_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                topic_cache: dict[int, int | None] = {}
                for rec in records:
                    rec_cid = int(rec["chat_id"])
                    if _is_duplicate_relay(rec_cid, int(rec["msg_id"])):
                        continue
                    if rec_cid not in topic_cache:
                        t_key, t_title = format_deleted_topic_meta(rec_cid, rec["chat_title"])
                        topic_cache[rec_cid] = await resolve_hq_topic(
                            session, bot_token, hq_chat_id, t_key, t_title
                        )
                    topic_id = topic_cache[rec_cid]
                    body = html.escape((rec.get("text") or "[Media / No Text]")[:900])
                    acct_row = f"👁️ <b>Account:</b> <code>{html.escape(account_label)}</code>\n" if account_label else ""
                    alert = (
                        f"🗑️ <b>Deleted Message Captured</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"{acct_row}"
                        f"🏛️ <b>Chat:</b> <code>{html.escape(str(rec['chat_title']))}</code> (<code>{rec['chat_id']}</code>)\n"
                        f"👤 <b>Sender:</b> <code>{html.escape(str(rec['sender_name']))}</code> (<code>{rec.get('sender_id')}</code>)\n"
                        f"📦 <b>Type:</b> <code>{rec.get('media_type') or 'text'}</code> | 🆔 <code>{rec['msg_id']}</code>\n"
                        f"💬 <b>Content:</b>\n<pre>{body}</pre>"
                    )
                    if topic_id:
                        with suppress(Exception):
                            await session.post(
                                send_url,
                                json={
                                    "chat_id": int(hq_chat_id),
                                    "message_thread_id": int(topic_id),
                                    "text": alert,
                                    "parse_mode": "HTML",
                                    "disable_web_page_preview": True,
                                },
                                timeout=10,
                            )
                    for adm in admin_ids:
                        with suppress(Exception):
                            await session.post(
                                send_url,
                                json={
                                    "chat_id": int(adm),
                                    "text": alert,
                                    "parse_mode": "HTML",
                                    "disable_web_page_preview": True,
                                },
                                timeout=10,
                            )
        except (aiohttp.ClientError, sqlite3.Error, OSError, TimeoutError, ValueError) as exc:
            logger.debug(f"Deleted radar relay note: {exc}")


async def start_linked_radar_watchers(
    api_id: int,
    api_hash: str,
    bot_token: str,
    hq_chat_id: int = DEFAULT_HQ_CHAT_ID,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Attach Deleted Radar to all linked Telegram accounts (telegram_linked_sessions + secondary .session files)."""
    if not api_id or not api_hash or not bot_token:
        return
    try:
        from telethon import TelegramClient
        from telethon.sessions import StringSession
    except ImportError:
        return

    clients: list = []
    seen_uids: set[int] = set()

    # 1. Linked StringSessions from SQLite (added via Bot /connect OTP login, Fernet-decrypted)
    try:
        from devi.operator.session_vault import get_all_active_linked_sessions, get_user_linked_session
        for meta in get_all_active_linked_sessions()[:5]:
            uid_row = int(meta.get("user_id") or 0)
            s_dec = get_user_linked_session(uid_row) if uid_row else None
            if not s_dec:
                continue
            try:
                c = TelegramClient(
                    StringSession(s_dec),
                    int(api_id),
                    api_hash,
                    device_model="Samsung Galaxy S24 Ultra",
                    system_version="Android 14",
                    app_version="10.9.2",
                    lang_code="en",
                    system_lang_code="en-US",
                )
                await c.connect()
                if await c.is_user_authorized():
                    me = await c.get_me()
                    uid = int(getattr(me, "id", 0) or 0)
                    if uid and uid not in seen_uids:
                        seen_uids.add(uid)
                        uname = meta.get("username") or getattr(me, "username", "") or ""
                        aname = meta.get("account_name") or getattr(me, "first_name", "") or str(uid)
                        lbl = f"@{uname}" if uname else aname
                        attach_deleted_radar(c, bot_token, hq_chat_id=hq_chat_id, account_label=lbl)
                        clients.append(c)
                        logger.info(f"👁️ Multi-Account Deleted Radar attached to linked account: {lbl}")
                        continue
                await c.disconnect()
            except Exception as exc:
                logger.debug(f"Linked radar watcher skip ({uid_row}): {exc}")
    except Exception:
        pass

    # 2. Secondary local .session files (never touch primary session_forwarder.session)
    base_dir = Path(__file__).resolve().parent.parent.parent
    for s_name in ("session_account_9403", "session_account2", "session_account3"):
        s_file = base_dir / f"{s_name}.session"
        if not s_file.is_file() or s_file.stat().st_size == 0:
            continue
        try:
            c = TelegramClient(
                str(base_dir / s_name),
                int(api_id),
                api_hash,
                device_model="Samsung Galaxy S24 Ultra",
                system_version="Android 14",
                app_version="10.9.2",
                lang_code="en",
                system_lang_code="en-US",
            )
            await c.connect()
            if await c.is_user_authorized():
                me = await c.get_me()
                uid = int(getattr(me, "id", 0) or 0)
                if uid and uid not in seen_uids:
                    seen_uids.add(uid)
                    u_n = getattr(me, "username", None)
                    f_n = getattr(me, "first_name", "") or s_name
                    lbl = f"@{u_n}" if u_n else f_n
                    attach_deleted_radar(c, bot_token, hq_chat_id=hq_chat_id, account_label=lbl)
                    clients.append(c)
                    logger.info(f"👁️ Multi-Account Deleted Radar attached to session: {lbl}")
                    continue
            await c.disconnect()
        except Exception as exc:
            logger.debug(f"Session radar watcher skip ({s_name}): {exc}")

    if clients:
        await asyncio.gather(*(c.run_until_disconnected() for c in clients), return_exceptions=True)
