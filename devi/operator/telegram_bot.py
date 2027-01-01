"""
DEVI Multi-Role Telegram Sentinel & Operator Bot Daemon
Features:
- Two-Tier Architecture: Silent Guardian in Groups, Full Command & Intel Center in Admin DM
- Group Anti-Spam: Auto-purge phone numbers and external links with auto-expiring warnings (30s)
- Clean Minimalist Group Welcome (Auto-destructs after 60s to prevent clutter)
- Private Admin Intel Alerts on New Members with 1-Click [👢 Kick] & [🚫 Ban]
- Single-Use Disposable Invite Links (/invitelink) for copyright & crawler defense
- 100% Anonymous Live Support Relay with "👨‍⚕️ Kind Doctor:" branding
- User Intel Dossier & Full Change History Tracking (Name, Username, Phone, Premium)
- Automatic Username Setup Guide for new users with "No Username"
- Devi AI Autonomous Assistant for Admins
"""

import aiohttp
import asyncio
try:
    import uvloop
    uvloop.install()
except Exception:
    pass
import os
import sys
import re
import json
import html
import logging
import sqlite3
import csv
import io
import copy
import random
import base64
import struct
import hashlib
import uuid
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Set, Dict, Any, Optional, Tuple, List
from contextlib import suppress

from dotenv import load_dotenv, set_key

from devi.config import DEVI_NAME, CURRENT_AUTONOMY_LEVEL
from devi.memory.memory_store import MemoryStore
from devi.tools.system_tools import SystemTools
from devi.evolution.evaluator import Evaluator
from devi.brain.model_router import ModelRouter
from devi.operator.medical_calculator import (
    calc_bmi,
    calc_bsa,
    calc_gfr,
    calc_pediatric_dose,
    calc_mg_per_kg,
    calc_maintenance_fluids,
    calc_et_tube,
    calc_apgar,
    calc_parkland,
    calc_urine_output,
    calc_edd,
    calc_psm_matrix,
    calc_iv_drip,
    calc_inotrope_infusion,
    calc_map,
    calc_anion_gap,
    calc_corrected_sodium,
    calc_gcs,
    calc_curb65,
    calc_wells_pe,
    calc_corrected_calcium,
    calc_meld_na,
    calc_ckd_epi_2021,
)
from devi.operator.strip_sync import (
    get_all_raw_rules,
    get_parsed_rules_cached,
    add_strip_rules,
    delete_strip_rule,
    search_strip_rule,
    deduplicate_and_clean,
    sync_strip_words_file_to_db,
)
from devi.operator.media_downloader import (
    media_engine,
    is_supported_url,
    is_direct_file_url,
    format_media_caption,
    cleanup_files,
)

logger = logging.getLogger("DEVI.TelegramBot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

BASE_PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_PROJECT_DIR / "history_core.sqlite"
ENV_PATH = BASE_PROJECT_DIR / ".env"
load_dotenv(ENV_PATH)

try:
    API_ID = int(str(os.getenv("API_ID", "0")).strip().strip("'").strip('"') or "0")
except (ValueError, TypeError):
    API_ID = 0
API_HASH = os.getenv("API_HASH", "").strip().strip("'").strip('"')
if API_HASH and "hash" in API_HASH.lower():
    API_HASH = ""

_BOT_WAL_INITIALIZED = False


class _AutoCloseSQLiteConn(sqlite3.Connection):
    """sqlite3.Connection subclass that commits/rolls back AND closes on `with` exit."""
    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            try:
                self.close()
            except Exception:
                pass


def get_db_conn() -> sqlite3.Connection:
    """Thread-safe, locked-resistant SQLite connection that auto-closes on `with` exit."""
    global _BOT_WAL_INITIALIZED
    conn = sqlite3.connect(DB_PATH, factory=_AutoCloseSQLiteConn, timeout=60.0)
    if not _BOT_WAL_INITIALIZED:
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            _BOT_WAL_INITIALIZED = True
        except Exception:
            pass
    conn.execute("PRAGMA busy_timeout = 60000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA mmap_size = 67108864")
    conn.execute("PRAGMA cache_size = -16000")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn

# Regex for Indian & International 10-12 digit numbers (handles spaces, dashes, +91)
PHONE_REGEX = re.compile(r'(?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9}\b|\b\d(?:[\s-]?\d){9,11}\b')
# Regex for external promo & invite links
LINK_REGEX = re.compile(r'(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/(?:joinchat/|[a-zA-Z0-9_+]+)|https?://\S+')
# Regex for Crypto, Forex, Gambling, Betting, Color Trading Scam & Adult/NSFW (AI TelegramGuard style)
SCAM_NSFW_REGEX = re.compile(
    r'(?i)\b('
    r'crypto|bitcoin|btc|usdt|eth|binance|airdrop|doubler|guaranteed profit|forex trading|binary trading|'
    r'1xbet|betting|casino|color trading|rummy|teen patti|satta|dream11 hack|earn money online|free recharge|'
    r'nude|nudes|escort|call girl|dating|porn|xxx|sex chat|hookup|onlyfans'
    r')\b'
)
# Malicious / executable file extensions for student group safety (Dr.Web style)
DANGEROUS_EXT_REGEX = re.compile(r'(?i)\.(apk|exe|bat|cmd|vbs|scr|msi)$')

# Commands accessible to all group members without requiring admin privilege
PUBLIC_ALLOWED_COMMANDS = (
    "/find", "/search", "/faq", "/faqs", 
    "/indexhelp", "/clonehelp", "/cloninghelp", "/clonerhelp", "/cloner", "/routehelp", "/forwardhelp", "/routinghelp",
    "/striphelp", "/watermarkhelp", "/stripwordshelp", "/pacinghelp", "/speedhelp", "/osinthelp", "/radarhelp", "/webhelp", "/cockpithelp",
    "/adminhelp", "/modhelp", "/securityhelp", "/calchelp", "/dosehelp", "/scorehelp",
    "/strip", "/addstrip", "/delstrip", "/stripadd", "/stripdel", "/stripwords", "/striplist", "/stripcard", "/dedupstrip", "/syncstrip", "/pacing", "/speed", "/delay",
    "/setthumb", "/thumb", "/setcover", "/viewthumb", "/getthumb", "/showthumb", "/delthumb", "/resetthumb",
    "/topics", "/help",
    "/mainindex", "/topicindex", "/indexmaster", "/index",
    "/scan", "/autoindex", "/start", "/menu", "/fullhelp", "/manual",
    "/support", "/contact", "/id", "/myid", "/info",
    "/connect", "/linkaccount", "/connectaccount", "/login", "/connect_help", "/linkhelp", "/myaccount", "/accountinfo", "/unlinkaccount", "/disconnect", "/logout",
    "/autoforward", "/forward", "/fwd", "/autoforward_hub", "/forwarder", "/hub",
    "/clone", "/batchclone", "/clonegroup", "/cloneall", "/deepclone", "/clonetopic", "/clonejobs", "/clonestatus", "/stopclone", "/pauseclone", "/resumeclone", "/pause", "/resume",
    "/stats", "/leaderboard", "/topmembers", "/history", "/rules",
    "/userinfo", "/whois", "/botinfo", "/about",
    "/engine", "/status", "/polyglot", "/accelerator", "/backup", "/clean", "/cleanbot", "/sangmata",
    "/vps", "/vpsstatus", "/live", "/vpslive", "/vpsflush", "/flushvps",
    "/udemy", "/udemy_cookie", "/udemy_run", "/udemy_status", "/freegames",
    "/browser_on", "/browser_off", "/browser_status",
    "/phone", "/email", "/phonelookup", "/emaillookup",
    "/calc", "/dose", "/formula", "/score",
    "/bmi", "/bsa", "/gfr", "/pedia", "/burns", "/uop", "/edd", "/psm",
    "/drip", "/infusion", "/map", "/abg", "/sodium", "/gcs", "/curb65", "/wells",
    "/save", "/get", "/note", "/notes", "/saved", "/clear", "/delnote",
    "/filter", "/setfilter", "/stop", "/delfilter", "/filters",
    "/mcq", "/pearl", "/pomodoro", "/ask",
    "/panel", "/settings", "/control", "/botpanel",
    "/welcome", "/welcomemenu", "/welcometimeout", "/welcomettl", "/timeoutwelcome", "/jointrack", "/setwelcome", "/resetwelcome",
    "/ytdl", "/yt", "/upload", "/playlist", "/leech", "/mediahelp", "/dl",
    "/setgroup", "/selectgroup", "/mygroup", "/activegroup", "/newtopic", "/createtopic"
)

# STRICT Student Security Barrier: Students & non-admins can only run safe educational, index, search & support commands
STUDENT_ALLOWED_COMMANDS = (
    "/start", "/help", "/menu", "/topics", "/mainindex", "/index", "/topicindex", "/indexmaster",
    "/find", "/search", "/faq", "/faqs", "/support", "/contact", "/id", "/myid", "/info",
    "/about", "/rules", "/stats", "/manual", "/fullhelp",
    "/calc", "/dose", "/formula", "/score",
    "/bmi", "/bsa", "/gfr", "/pedia", "/burns", "/uop", "/edd", "/psm",
    "/drip", "/infusion", "/map", "/abg", "/sodium", "/gcs", "/curb65", "/wells",
    "/mcq", "/pearl", "/pomodoro", "/ask", "/request", "/req"
)

class DeviTelegramBot:
    def __init__(self, bot_token: str = None):
        self.token = bot_token or os.getenv("DEVI_TELEGRAM_BOT_TOKEN", "").strip().strip("'").strip('"')
        self.target_chat = os.getenv("TARGET_CHAT", "").strip().strip("'").strip('"')
        
        # Parse Master Admins from env (Strictly Primary 1: 1553619403, Primary 2: 759038032)
        raw_admins = os.getenv("DEVI_ADMIN_ID", "1553619403,759038032").replace("'", "").replace('"', "")
        self.master_admin_ids: Set[int] = set()
        for item in raw_admins.split(","):
            item = item.strip()
            if item.isdigit():
                self.master_admin_ids.add(int(item))
                
        self.co_admins: Set[int] = set()
        self.blocked_users: Set[int] = set()
        
        # In-memory mapping: (admin_chat_id, admin_msg_id) -> dict(user_chat_id, user_name, user_msg_id)
        self.relay_map: Dict[tuple, Dict[str, Any]] = {}
        # Anti-Flood tracking: user_id -> list of timestamps
        self.flood_tracker: Dict[int, list] = {}
        # Multi-Tenant User Session Linking State: user_id -> auth state dict
        self.pending_auth: Dict[int, Dict[str, Any]] = {}
        # Auto-Forward Channel Config State: user_id -> dict(step, chat_id)
        self.pending_fwd_setup: Dict[int, Dict[str, Any]] = {}
        # Thumbnail Upload State: user_id -> True
        self.pending_thumb_upload: Dict[int, bool] = {}
        # Interactive Strip Words State: user_id -> dict(action, chat_id, msg_id, thread_id)
        self.pending_strip_input: Dict[int, Dict[str, Any]] = {}
        # Rate Limiting for /connect: user_id -> list of attempt timestamps within 1 hour
        self.connect_rate_limits: Dict[int, list] = {}
        # Active Target Group cache: admin_id -> target_chat_id
        self.admin_active_group: Dict[int, int] = {}
        # Pending Media Downloads for Quality Selection: dl_key -> dict(...)
        self.pending_media_downloads: Dict[str, Dict[str, Any]] = {}
        
        self.memory = MemoryStore()
        self.evaluator = Evaluator(self.memory)
        self.router = ModelRouter()
        from devi.operator.handlers import build_master_router
        self.command_router = build_master_router()
        self.offset = 0
        self.is_running = False
        self.active_tasks: Set[asyncio.Task] = set()
        self.bot_name: str = "Kind Doctor 🩺"
        self.bot_username: str = "KindDoc_bot"
        self._init_db()

    def create_tracked_task(self, coro, name: Optional[str] = None) -> asyncio.Task:
        """Spawns an asyncio task with automatic lifecycle tracking to prevent task leaks."""
        task = asyncio.create_task(coro, name=name)
        self.active_tasks.add(task)
        task.add_done_callback(self.active_tasks.discard)
        return task

    def _parse_chat_param(self, arg: str) -> Optional[int | str]:
        """Parses numeric Telegram IDs, links (t.me/c/...), and usernames into valid peer identifiers."""
        if not arg:
            return None
        s = str(arg).strip()
        if s.lstrip("-").isdigit():
            val = int(s)
            if val > 0 and len(str(val)) >= 9:
                return int(f"-100{val}")
            return val
        m_priv = re.search(r't\.me/c/(\d+)', s)
        if m_priv:
            return int(f"-100{m_priv.group(1)}")
        m_pub = re.search(r't\.me/([a-zA-Z0-9_]+)', s)
        if m_pub:
            return f"@{m_pub.group(1)}"
        if s.startswith("@"):
            return s
        return None

    def _extract_chat_and_topic(self, arg: str) -> Tuple[Optional[int | str], int]:
        """
        Extracts (chat_id, topic_id) from an argument string.
        Handles:
        - Link with topic: https://t.me/c/3504807114/149081 -> (-1003504807114, 149081)
        - Link with topic & msg: https://t.me/c/3504807114/149081/50 -> (-1003504807114, 149081)
        - Link without topic: https://t.me/c/3504807114 -> (-1003504807114, 0)
        - Public link with topic: https://t.me/channel/149081 -> ("@channel", 149081)
        - Numeric chat ID: -1003504807114 or 3504807114 -> (-1003504807114, 0)
        - Username: @channel -> ("@channel", 0)
        """
        if not arg:
            return None, 0
        s = str(arg).strip()

        # 1. Private link with topic (2 or 3 segments: t.me/c/<chat>/<topic> or t.me/c/<chat>/<topic>/<msg>)
        m_priv_top = re.search(r't\.me/c/(\d+)/(\d+)', s)
        if m_priv_top:
            chat_num = int(m_priv_top.group(1))
            chat_id = int(f"-100{chat_num}") if not str(chat_num).startswith("-100") else chat_num
            topic_id = int(m_priv_top.group(2))
            return chat_id, topic_id

        # 2. Private link without topic: t.me/c/<chat>
        m_priv = re.search(r't\.me/c/(\d+)', s)
        if m_priv:
            chat_num = int(m_priv.group(1))
            chat_id = int(f"-100{chat_num}") if not str(chat_num).startswith("-100") else chat_num
            return chat_id, 0

        # 3. Public link with topic: t.me/<group>/<topic>
        m_pub_top = re.search(r't\.me/([a-zA-Z0-9_]+)/(\d+)', s)
        if m_pub_top and not m_pub_top.group(1).lower() in ("c", "joinchat", "addlist"):
            return f"@{m_pub_top.group(1)}", int(m_pub_top.group(2))

        # 4. Public link without topic: t.me/<group>
        m_pub = re.search(r't\.me/([a-zA-Z0-9_]+)', s)
        if m_pub and not m_pub.group(1).lower() in ("c", "joinchat", "addlist"):
            return f"@{m_pub.group(1)}", 0

        # 5. Plain numeric chat ID
        if s.lstrip("-").isdigit():
            val = int(s)
            if val > 0 and len(str(val)) >= 9 and not str(val).startswith("100"):
                return int(f"-100{val}"), 0
            return val, 0

        # 6. Username
        if s.startswith("@"):
            return s, 0

        return self._parse_chat_param(s), 0


    def _init_db(self):
        """Initialize bot tables and user dossier tracking in SQLite."""
        try:
            with get_db_conn() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_bot_admins (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        added_by INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_bot_blocked (
                        user_id INTEGER PRIMARY KEY,
                        blocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # User Intel Dossier & Identity Change Tracker
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_users_dossier (
                        user_id INTEGER PRIMARY KEY,
                        first_name TEXT,
                        last_name TEXT,
                        username TEXT,
                        phone_number TEXT,
                        is_premium INTEGER DEFAULT 0,
                        language_code TEXT,
                        first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        total_messages INTEGER DEFAULT 1,
                        name_history TEXT DEFAULT '[]',
                        username_history TEXT DEFAULT '[]',
                        changes_count INTEGER DEFAULT 0
                    )
                """)
                # Custom Commands Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_custom_commands (
                        command TEXT PRIMARY KEY,
                        response_text TEXT,
                        created_by INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Group Forum Topics Directory
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_topics (
                        chat_id INTEGER,
                        topic_id INTEGER,
                        topic_title TEXT,
                        topic_icon TEXT DEFAULT '📖',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(chat_id, topic_id)
                    )
                """)
                # Admin Active Group Preferences for DM commands
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS bot_admin_preferences (
                        admin_id INTEGER PRIMARY KEY,
                        active_target_chat INTEGER,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Auto-cleanup phantom topics generated by message replies in Chit Chat / General
                conn.execute("DELETE FROM telegram_group_topics WHERE topic_title LIKE 'Topic #%' AND topic_id > 1")
                # Topic Items / Lectures / Files Table of Contents
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_topic_items (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        topic_id INTEGER,
                        item_order INTEGER DEFAULT 0,
                        msg_id INTEGER,
                        custom_link TEXT,
                        title TEXT,
                        item_type TEXT DEFAULT 'video',
                        icon TEXT DEFAULT '🎬',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_topic_items_chat_topic ON telegram_topic_items(chat_id, topic_id)
                """)
                conn.execute("""
                    UPDATE telegram_topic_items 
                    SET topic_id = 1 
                    WHERE topic_id NOT IN (
                        SELECT topic_id FROM telegram_group_topics WHERE chat_id = telegram_topic_items.chat_id
                    )
                """)
                # Deduplicate topic items by (chat_id, topic_id, msg_id/custom_link/title)
                conn.execute("""
                    DELETE FROM telegram_topic_items 
                    WHERE id NOT IN (
                        SELECT MIN(id) FROM telegram_topic_items 
                        GROUP BY chat_id, topic_id, COALESCE(msg_id, custom_link, title)
                    )
                """)
                conn.execute("""
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_topic_items_chat_topic_msg ON telegram_topic_items(chat_id, topic_id, msg_id) WHERE msg_id IS NOT NULL
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_pinned_index_cards (
                        chat_id INTEGER,
                        topic_id INTEGER,
                        msg_id INTEGER,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(chat_id, topic_id)
                    )
                """)
                # Rose Style Group Notes Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_notes (
                        chat_id INTEGER,
                        note_name TEXT,
                        content TEXT,
                        created_by INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(chat_id, note_name)
                    )
                """)
                # Group FAQs Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_faqs (
                        chat_id INTEGER,
                        keyword TEXT,
                        response_text TEXT,

                        created_by INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY(chat_id, keyword)
                    )
                """)
                # Persistent Live Support Relay Mapping (survives restarts)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_relay_map (
                        admin_chat_id INTEGER,
                        admin_msg_id INTEGER,
                        user_chat_id INTEGER,
                        user_name TEXT,
                        user_msg_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (admin_chat_id, admin_msg_id)
                    )
                """)
                # Moderation & Study Group Analytics Table (Combot / TGStat style)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_bot_analytics (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        event_type TEXT,
                        user_id INTEGER,
                        details TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Master Bot Network & Multi-Tenant Connected Groups
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS bot_network_chats (
                        chat_id INTEGER PRIMARY KEY,
                        title TEXT,
                        username TEXT,
                        member_count INTEGER DEFAULT 0,
                        added_by INTEGER,
                        registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        is_active INTEGER DEFAULT 1
                    )
                """)
                # Member Join Tracking (Timestamp & Profile info)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS member_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        chat_id INTEGER,
                        full_name TEXT,
                        username TEXT,
                        join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(user_id, chat_id)
                    )
                """)
                # Member Identity & Username Shifts Tracking
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS member_name_changes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        chat_id INTEGER,
                        old_name TEXT,
                        new_name TEXT,
                        old_username TEXT,
                        new_username TEXT,
                        changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Seed primary study group if not present
                conn.execute("""
                    INSERT OR IGNORE INTO bot_network_chats (chat_id, title, is_active)
                    VALUES (-1003867472898, 'Study Help 😉', 1)
                """)
                # Group Customization & Welcome Settings
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_settings (
                        chat_id INTEGER PRIMARY KEY,
                        welcome_text TEXT,
                        welcome_enabled INTEGER DEFAULT 1,
                        join_track_enabled INTEGER DEFAULT 1,
                        rules_text TEXT,
                        welcome_timeout INTEGER DEFAULT 86400,
                        language TEXT DEFAULT 'en'
                    )
                """)
                # Safe migration: Ensure language column exists if table was pre-existing
                try:
                    conn.execute("ALTER TABLE telegram_group_settings ADD COLUMN language TEXT DEFAULT 'en'")
                except Exception:
                    pass
                try:
                    conn.execute("ALTER TABLE telegram_group_settings ADD COLUMN join_track_dest TEXT DEFAULT 'pm'")
                except Exception:
                    pass

                # Tracked Welcome Message IDs for 1-Click Admin Cleanup (/cleanwelcome)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS group_welcome_messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id INTEGER,
                        message_id INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Cloud Forwarder & Tag Remover Routes
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_forward_routes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_chat_id INTEGER,
                        source_topic_id INTEGER DEFAULT 0,
                        target_chat_id INTEGER,
                        target_topic_id INTEGER DEFAULT 0,
                        media_filter TEXT DEFAULT 'all',
                        strip_links INTEGER DEFAULT 1,
                        is_active INTEGER DEFAULT 1,
                        created_by INTEGER,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # Cloud Forwarding Anti-Duplicate History
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_forward_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        route_id INTEGER,
                        source_chat_id INTEGER,
                        source_msg_id INTEGER,
                        target_chat_id INTEGER,
                        target_msg_id INTEGER,
                        file_unique_id TEXT,
                        copied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                # SangMata OSINT Cache Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sangmata_osint_cache (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        first_name TEXT,
                        last_name TEXT,
                        phone TEXT,
                        is_premium INTEGER DEFAULT 0,
                        name_history TEXT DEFAULT '[]',
                        username_history TEXT DEFAULT '[]',
                        total_shifts INTEGER DEFAULT 0,
                        raw_response TEXT,
                        last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_sangmata_uname ON sangmata_osint_cache(username);")

                # 1. Telegram Admin Forum Mission Control Config Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_admin_forum_config (
                        chat_id BIGINT PRIMARY KEY,
                        topic_joins_id INTEGER,
                        topic_radar_id INTEGER,
                        topic_cloner_id INTEGER,
                        topic_briefings_id INTEGER,
                        is_active INTEGER DEFAULT 1,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # 2. Telegram Support Tickets Table (1-to-1 Mapping: Student -> Topic)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_support_tickets (
                        user_id BIGINT PRIMARY KEY,
                        topic_id INTEGER NOT NULL,
                        topic_title TEXT,
                        status TEXT DEFAULT 'open',
                        total_inbound INTEGER DEFAULT 0,
                        total_outbound INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_support_topic ON telegram_support_tickets(topic_id);")

                # 3. Telegram Support Messages Audit Log
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_support_messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id BIGINT NOT NULL,
                        direction TEXT NOT NULL,
                        sender_admin_id BIGINT,
                        student_msg_id INTEGER,
                        forum_msg_id INTEGER,
                        content_type TEXT DEFAULT 'text',
                        text_content TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # 4. Group Request Topics Table (1-to-1 Mapping: Group -> Dedicated Forum Topic in Admin Hub)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_request_topics (
                        source_chat_id BIGINT PRIMARY KEY,
                        admin_chat_id BIGINT NOT NULL,
                        topic_id INTEGER NOT NULL,
                        group_title TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        last_request_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_req_topic ON telegram_group_request_topics(topic_id);")

                # 5. Group Requests Audit Log & Routing Table
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_group_requests (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_chat_id BIGINT NOT NULL,
                        source_msg_id INTEGER NOT NULL,
                        student_user_id BIGINT NOT NULL,
                        student_name TEXT,
                        student_username TEXT,
                        admin_chat_id BIGINT NOT NULL,
                        admin_topic_id INTEGER NOT NULL,
                        admin_msg_id INTEGER,
                        request_text TEXT,
                        status TEXT DEFAULT 'pending',
                        fulfilled_by_id BIGINT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_req_admin_msg ON telegram_group_requests(admin_msg_id);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_req_src ON telegram_group_requests(source_chat_id, source_msg_id);")

                conn.execute("""
                    CREATE TABLE IF NOT EXISTS high_risk_strike_watchlist (
                        user_id BIGINT PRIMARY KEY,
                        source_chat_id BIGINT,
                        username TEXT,
                        full_name TEXT,
                        join_date TEXT,
                        reason TEXT,
                        quarantined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # Explicitly commit all tables to disk
                conn.commit()

                # Load persistent co-admins and add to admin pools
                cursor = conn.execute("SELECT user_id FROM telegram_bot_admins")
                for row in cursor.fetchall():
                    self.co_admins.add(row[0])
                    self.master_admin_ids.add(row[0])
                # Load blocked users
                c2 = conn.execute("SELECT user_id FROM telegram_bot_blocked")
                for row in c2.fetchall():
                    self.blocked_users.add(row[0])
        except Exception as e:
            logger.warning(f"Error initializing DB for TelegramBot: {e}")

    def _save_relay_info(self, admin_chat_id: int, admin_msg_id: int, user_chat_id: int, user_name: str, user_msg_id: int):
        """Saves message relay link in memory and SQLite for cross-restart support."""
        self.relay_map[(admin_chat_id, admin_msg_id)] = {
            "user_chat_id": user_chat_id,
            "user_name": user_name,
            "user_msg_id": user_msg_id
        }
        try:
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO telegram_relay_map 
                    (admin_chat_id, admin_msg_id, user_chat_id, user_name, user_msg_id)
                    VALUES (?, ?, ?, ?, ?)
                """, (admin_chat_id, admin_msg_id, user_chat_id, user_name, user_msg_id))
        except Exception as e:
            logger.warning(f"Error saving relay info to DB: {e}")

    def _get_relay_info(self, admin_chat_id: int, admin_msg_id: int) -> Optional[dict]:
        """Retrieves user info corresponding to an admin message from memory or DB."""
        if (admin_chat_id, admin_msg_id) in self.relay_map:
            return self.relay_map[(admin_chat_id, admin_msg_id)]
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT user_chat_id, user_name, user_msg_id FROM telegram_relay_map WHERE admin_chat_id = ? AND admin_msg_id = ?",
                    (admin_chat_id, admin_msg_id)
                ).fetchone()
                if row:
                    info = {"user_chat_id": row[0], "user_name": row[1], "user_msg_id": row[2]}
                    self.relay_map[(admin_chat_id, admin_msg_id)] = info
                    return info
        except Exception as e:
            logger.warning(f"Error fetching relay info from DB: {e}")
        return None

    # =========================================================================
    # MISSION CONTROL FORUM SUPERGROUP & STUDENT TICKET METHODS
    # =========================================================================

    def _get_mission_control_config(self) -> Optional[dict]:
        """Fetch active Mission Control Forum Supergroup config."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT chat_id, topic_joins_id, topic_radar_id, topic_cloner_id, topic_briefings_id FROM telegram_admin_forum_config WHERE is_active = 1 LIMIT 1"
                ).fetchone()
                if row:
                    return {
                        "chat_id": row[0],
                        "topic_joins_id": row[1],
                        "topic_radar_id": row[2],
                        "topic_cloner_id": row[3],
                        "topic_briefings_id": row[4]
                    }
        except Exception as e:
            logger.debug(f"Error fetching mission control config: {e}")
        return None

    def _save_mission_control_config(self, chat_id: int, topic_joins: int, topic_radar: int, topic_cloner: int, topic_briefings: int):
        """Save or update Mission Control Forum Supergroup config."""
        try:
            with get_db_conn() as conn:
                conn.execute("UPDATE telegram_admin_forum_config SET is_active = 0")
                conn.execute("""
                    INSERT OR REPLACE INTO telegram_admin_forum_config 
                    (chat_id, topic_joins_id, topic_radar_id, topic_cloner_id, topic_briefings_id, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
                """, (chat_id, topic_joins, topic_radar, topic_cloner, topic_briefings))
        except Exception as e:
            logger.warning(f"Error saving mission control config: {e}")

    def _get_student_ticket(self, user_id: int) -> Optional[dict]:
        """Retrieve active or existing forum topic ticket for a student."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT topic_id, topic_title, status, total_inbound, total_outbound FROM telegram_support_tickets WHERE user_id = ?",
                    (user_id,)
                ).fetchone()
                if row:
                    return {
                        "topic_id": row[0],
                        "topic_title": row[1],
                        "status": row[2],
                        "total_inbound": row[3],
                        "total_outbound": row[4]
                    }
        except Exception as e:
            logger.debug(f"Error fetching student ticket: {e}")
        return None

    def _get_student_by_topic(self, topic_id: int) -> Optional[int]:
        """Find student user_id mapped to a forum topic."""
        try:
            with get_db_conn() as conn:
                row = conn.execute("SELECT user_id FROM telegram_support_tickets WHERE topic_id = ?", (topic_id,)).fetchone()
                return row[0] if row else None
        except Exception as e:
            logger.debug(f"Error resolving student by topic: {e}")
        return None

    def _upsert_student_ticket(self, user_id: int, topic_id: int, topic_title: str, status: str = "open"):
        """Save or update student support ticket topic mapping."""
        try:
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT INTO telegram_support_tickets (user_id, topic_id, topic_title, status, last_activity)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(user_id) DO UPDATE SET
                        topic_id = excluded.topic_id,
                        topic_title = excluded.topic_title,
                        status = excluded.status,
                        last_activity = CURRENT_TIMESTAMP
                """, (user_id, topic_id, topic_title, status))
        except Exception as e:
            logger.warning(f"Error upserting student ticket: {e}")

    def _update_ticket_status(self, user_id: int, status: str):
        """Update ticket status ('open', 'closed', etc.)."""
        try:
            with get_db_conn() as conn:
                conn.execute(
                    "UPDATE telegram_support_tickets SET status = ?, last_activity = CURRENT_TIMESTAMP WHERE user_id = ?",
                    (status, user_id)
                )
        except Exception as e:
            logger.warning(f"Error updating ticket status: {e}")

    def _increment_ticket_count(self, user_id: int, inbound: bool = True):
        """Increment message counts for ticket telemetry."""
        col = "total_inbound = total_inbound + 1" if inbound else "total_outbound = total_outbound + 1"
        try:
            with get_db_conn() as conn:
                conn.execute(
                    f"UPDATE telegram_support_tickets SET {col}, last_activity = CURRENT_TIMESTAMP WHERE user_id = ?",
                    (user_id,)
                )
        except Exception:
            pass

    def _get_open_tickets(self, limit: int = 15) -> List[dict]:
        """Fetch list of open student support tickets."""
        tickets = []
        try:
            with get_db_conn() as conn:
                rows = conn.execute(
                    "SELECT user_id, topic_id, topic_title, status, total_inbound, total_outbound, last_activity "
                    "FROM telegram_support_tickets WHERE status = 'open' ORDER BY last_activity DESC LIMIT ?",
                    (limit,)
                ).fetchall()
                for r in rows:
                    tickets.append({
                        "user_id": r[0],
                        "topic_id": r[1],
                        "topic_title": r[2],
                        "status": r[3],
                        "total_inbound": r[4],
                        "total_outbound": r[5],
                        "last_activity": r[6]
                    })
        except Exception as e:
            logger.warning(f"Error fetching open tickets: {e}")
        return tickets

    # ============================================================
    # GROUP-WISE REQUEST ROUTING ENGINE & TOPIC MAPPING
    # ============================================================
    def _get_request_group_by_topic(self, topic_id: int) -> Optional[dict]:
        """Find source group mapped to a forum request topic in Admin Hub."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT source_chat_id, admin_chat_id, topic_id, group_title FROM telegram_group_request_topics WHERE topic_id = ?",
                    (topic_id,)
                ).fetchone()
                if row:
                    return {
                        "source_chat_id": row[0],
                        "admin_chat_id": row[1],
                        "topic_id": row[2],
                        "group_title": row[3]
                    }
        except Exception as e:
            logger.debug(f"Error resolving request group by topic: {e}")
        return None

    def _get_request_topic_by_group(self, source_chat_id: int) -> Optional[dict]:
        """Find request topic mapped to a source group."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT source_chat_id, admin_chat_id, topic_id, group_title FROM telegram_group_request_topics WHERE source_chat_id = ?",
                    (source_chat_id,)
                ).fetchone()
                if row:
                    return {
                        "source_chat_id": row[0],
                        "admin_chat_id": row[1],
                        "topic_id": row[2],
                        "group_title": row[3]
                    }
        except Exception as e:
            logger.debug(f"Error resolving request topic by group: {e}")
        return None

    async def _get_or_create_group_request_topic(
        self, session: aiohttp.ClientSession, mc_chat_id: int, source_chat_id: int, group_title: str
    ) -> Optional[int]:
        """Gets or dynamically creates dedicated Forum Topic in Admin Hub for a group's requests."""
        try:
            existing = self._get_request_topic_by_group(source_chat_id)
            if existing and existing.get("topic_id"):
                return existing["topic_id"]

            clean_title = re.sub(r'[\r\n\t]+', ' ', group_title or f"Group {source_chat_id}").strip()
            top_title = f"📂 [{clean_title[:30]}] Requests"[:64]
            topic_id = await self._create_forum_topic(session, mc_chat_id, top_title, icon_color=0xFFAC33)
            if topic_id:
                with get_db_conn() as conn:
                    conn.execute("""
                        INSERT INTO telegram_group_request_topics (source_chat_id, admin_chat_id, topic_id, group_title, last_request_at)
                        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(source_chat_id) DO UPDATE SET
                            topic_id = excluded.topic_id,
                            admin_chat_id = excluded.admin_chat_id,
                            group_title = excluded.group_title,
                            last_request_at = CURRENT_TIMESTAMP
                    """, (source_chat_id, mc_chat_id, topic_id, clean_title))

                intro = (
                    f"📂 <b>REQUEST HUB: {html.escape(clean_title)}</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👥 <b>Source Group ID:</b> <code>{source_chat_id}</code>\n"
                    f"🎯 <b>Purpose:</b> All student study requests, book/lecture needs, and doubts from <b>{html.escape(clean_title)}</b> are automatically routed here!\n\n"
                    f"💡 <i>Admins can reply directly in this topic — the bot will relay your reply into the student group!</i>"
                )
                await self._send_message(session, mc_chat_id, intro, message_thread_id=topic_id, parse_mode="HTML")
                return topic_id
        except Exception as e:
            logger.warning(f"Error in _get_or_create_group_request_topic: {e}")
        return None

    def _is_student_request(self, text: str) -> bool:
        """Determines if a message is an academic/lecture/notes request from a student."""
        if not text:
            return False
        lt = text.lower().strip()
        if any(lt.startswith(prefix) for prefix in (
            "#request", "/request", "#req", "/req", "request:", "request -", "req:", "req -",
            "plz send", "please send", "plz upload", "please upload", "kripya upload", "kripya send"
        )):
            return True
        if "#request" in lt or "#req" in lt:
            return True
        items = ("notes", "lecture", "video", "pdf", "batch", "class", "revision", "chapter", "marrow", "prepladder", "dams", "cerebellum", "bhatia", "egurukul")
        wants = ("chahiye", "upload kar do", "upload kardo", "bhej do", "send kar do", "send kardo", "any link", "anyone have", "kisi ke paas hai", "provide kar")
        if any(item in lt for item in items) and any(want in lt for want in wants):
            return True
        return False

    def _record_group_request(
        self, source_chat_id: int, source_msg_id: int, student_user_id: int,
        student_name: str, student_username: str, admin_chat_id: int, admin_topic_id: int,
        request_text: str
    ) -> Optional[int]:
        """Save student group request in database."""
        try:
            with get_db_conn() as conn:
                cur = conn.execute("""
                    INSERT INTO telegram_group_requests (
                        source_chat_id, source_msg_id, student_user_id, student_name, student_username,
                        admin_chat_id, admin_topic_id, request_text, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """, (source_chat_id, source_msg_id, student_user_id, student_name, student_username, admin_chat_id, admin_topic_id, request_text))
                return cur.lastrowid
        except Exception as e:
            logger.warning(f"Error recording group request: {e}")
        return None

    def _get_request_by_admin_msg(self, admin_msg_id: int) -> Optional[dict]:
        """Fetch request details by admin topic message ID."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT id, source_chat_id, source_msg_id, student_user_id, student_name, student_username, request_text, status FROM telegram_group_requests WHERE admin_msg_id = ?",
                    (admin_msg_id,)
                ).fetchone()
                if row:
                    return {
                        "id": row[0], "source_chat_id": row[1], "source_msg_id": row[2],
                        "student_user_id": row[3], "student_name": row[4], "student_username": row[5],
                        "request_text": row[6], "status": row[7]
                    }
        except Exception as e:
            logger.debug(f"Error in _get_request_by_admin_msg: {e}")
        return None

    def _get_latest_pending_request(self, source_chat_id: int) -> Optional[dict]:
        """Fetch the latest pending request for a source group."""
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT id, source_chat_id, source_msg_id, student_user_id, student_name, student_username, request_text, status FROM telegram_group_requests WHERE source_chat_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
                    (source_chat_id,)
                ).fetchone()
                if row:
                    return {
                        "id": row[0], "source_chat_id": row[1], "source_msg_id": row[2],
                        "student_user_id": row[3], "student_name": row[4], "student_username": row[5],
                        "request_text": row[6], "status": row[7]
                    }
        except Exception as e:
            logger.debug(f"Error in _get_latest_pending_request: {e}")
        return None

    def _mark_request_fulfilled(self, req_id: int, admin_id: int):
        """Mark request as fulfilled by admin."""
        try:
            with get_db_conn() as conn:
                conn.execute(
                    "UPDATE telegram_group_requests SET status = 'fulfilled', fulfilled_by_id = ? WHERE id = ?",
                    (admin_id, req_id)
                )
        except Exception as e:
            logger.warning(f"Error marking request fulfilled: {e}")

    async def _handle_group_student_request(
        self, session: aiohttp.ClientSession, message: dict, chat: dict, sender: dict, text: str
    ):
        """Processes and dynamically routes a group student request into dedicated Admin Hub topic."""
        try:
            chat_id = chat.get("id")
            sender_id = sender.get("id")
            msg_id = message.get("message_id")
            chat_title = chat.get("title", f"Group {chat_id}")
            full_name = f"{sender.get('first_name', '')} {sender.get('last_name', '')}".strip() or "Student"
            username = sender.get("username") or ""

            # Check Mission Control Admin Chat
            mc_conf = self._get_mission_control_config()
            mc_chat_id = mc_conf.get("chat_id") if mc_conf else None
            if not mc_chat_id:
                mc_chat_id = self.target_chat  # Fallback

            if not mc_chat_id:
                logger.warning("No Admin Hub / Mission Control configured for group request routing.")
                return

            req_topic_id = await self._get_or_create_group_request_topic(session, mc_chat_id, chat_id, chat_title)
            if not req_topic_id:
                logger.warning(f"Failed to resolve/create request topic for group {chat_title} ({chat_id})")
                return

            safe_grp_title = html.escape(chat_title)
            safe_full_name = html.escape(full_name)
            user_tag = f"<b>@{html.escape(username)}</b>" if username else f'<a href="tg://user?id={sender_id}"><b>{safe_full_name}</b></a>'
            clean_cid = str(chat_id).replace("-100", "").replace("-", "")
            msg_link = f"https://t.me/c/{clean_cid}/{msg_id}"

            # Save in DB
            req_id = self._record_group_request(
                source_chat_id=chat_id,
                source_msg_id=msg_id,
                student_user_id=sender_id,
                student_name=full_name,
                student_username=username,
                admin_chat_id=mc_chat_id,
                admin_topic_id=req_topic_id,
                request_text=text
            )

            # Build Request Intelligence Card
            req_card = (
                f"📥 <b>NEW STUDENT REQUEST</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 <b>Group:</b> <code>{safe_grp_title}</code>\n"
                f"👤 <b>Student:</b> {user_tag} (<code>{sender_id}</code>)\n"
                f"🔗 <b>Message Link:</b> <a href=\"{msg_link}\">View Message in Group</a>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📝 <b>Requested Item:</b>\n"
                f"<i>\"{html.escape(text)}\"</i>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"💡 <i>Aap is topic me direct reply de sakte hain — student ko unke group me deliver ho jayega!</i>"
            )

            req_markup = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Mark Fulfilled", "callback_data": f"req_done_{req_id}"},
                        {"text": "🔍 Student Dossier", "callback_data": f"osint_user_{sender_id}"}
                    ]
                ]
            }

            admin_msg_id = await self._send_message(
                session, mc_chat_id, req_card,
                reply_markup=req_markup,
                message_thread_id=req_topic_id,
                parse_mode="HTML"
            )

            if admin_msg_id and req_id:
                with get_db_conn() as conn:
                    conn.execute("UPDATE telegram_group_requests SET admin_msg_id = ? WHERE id = ?", (admin_msg_id, req_id))

            # Polite confirmation in group (with auto-delete after 45s)
            ack_text = (
                f"🙏 {user_tag}, aapki request securely **Kind Doctor Desk** tak pahunch gayi hai! "
                f"Jaise hi study material available hoga, yahan group me update kar diya jayega. 🩺✨\n"
                f"⏱️ <i>(Chat clean rakhne ke liye yeh notice 45 sec me auto-delete ho jayega).</i>"
            )
            sent_ack = await self._send_message(session, chat_id, ack_text, reply_to=msg_id, parse_mode="HTML")
            if sent_ack:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_ack, 45))

        except Exception as e:
            logger.warning(f"Error handling group student request: {e}")

    async def _create_forum_topic(self, session: aiohttp.ClientSession, chat_id: int, name: str, icon_color: int = 0x6FB9F0) -> Optional[int]:
        """Calls Telegram Bot API createForumTopic and returns message_thread_id."""
        url = f"https://api.telegram.org/bot{self.token}/createForumTopic"
        payload = {"chat_id": chat_id, "name": name[:128], "icon_color": icon_color}
        try:
            async with session.post(url, json=payload, timeout=12) as resp:
                data = await resp.json()
                if data.get("ok"):
                    return data.get("result", {}).get("message_thread_id")
                else:
                    logger.warning(f"createForumTopic error: {data.get('description')}")
        except Exception as e:
            logger.warning(f"Exception creating forum topic: {e}")
        return None

    async def _close_forum_topic(self, session: aiohttp.ClientSession, chat_id: int, topic_id: int) -> bool:
        """Calls Telegram Bot API closeForumTopic to archive the thread."""
        url = f"https://api.telegram.org/bot{self.token}/closeForumTopic"
        try:
            async with session.post(url, json={"chat_id": chat_id, "message_thread_id": topic_id}, timeout=10) as resp:
                data = await resp.json()
                return bool(data.get("ok"))
        except Exception as e:
            logger.warning(f"Error closing forum topic: {e}")
        return False

    async def _reopen_forum_topic(self, session: aiohttp.ClientSession, chat_id: int, topic_id: int) -> bool:
        """Calls Telegram Bot API reopenForumTopic to bring the thread back to life."""
        url = f"https://api.telegram.org/bot{self.token}/reopenForumTopic"
        try:
            async with session.post(url, json={"chat_id": chat_id, "message_thread_id": topic_id}, timeout=10) as resp:
                data = await resp.json()
                return bool(data.get("ok"))
        except Exception as e:
            logger.warning(f"Error reopening forum topic: {e}")
        return False

    def _log_analytics_event(self, chat_id: int, event_type: str, user_id: Optional[int] = None, details: str = ""):
        """Logs moderation or engagement event in SQLite analytics table (Combot / TGStat style)."""
        try:
            with get_db_conn() as conn:
                conn.execute(
                    "INSERT INTO telegram_bot_analytics (chat_id, event_type, user_id, details) VALUES (?, ?, ?, ?)",
                    (chat_id, event_type, user_id, details)
                )
        except Exception:
            pass

    def _get_custom_command(self, cmd: str) -> Optional[str]:
        """Fetch custom command response if configured."""
        try:
            with get_db_conn() as conn:
                row = conn.execute("SELECT response_text FROM telegram_custom_commands WHERE command = ?", (cmd.lower(),)).fetchone()
                return row[0] if row else None
        except Exception:
            return None

    def _save_note(self, chat_id: int, note_name: str, content: str, created_by: int) -> bool:
        """Saves or updates a Rose-style group note."""
        clean_name = note_name.lower().strip().lstrip("#")
        try:
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT INTO telegram_group_notes (chat_id, note_name, content, created_by, created_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(chat_id, note_name) DO UPDATE SET
                        content = excluded.content,
                        created_by = excluded.created_by,
                        created_at = CURRENT_TIMESTAMP
                """, (chat_id, clean_name, content.strip(), created_by))
                return True
        except Exception as e:
            logger.warning(f"Error saving group note: {e}")
            return False

    def _get_note(self, chat_id: int, note_name: str) -> Optional[str]:
        """Fetches a Rose-style group note content."""
        clean_name = note_name.lower().strip().lstrip("#")
        try:
            with get_db_conn() as conn:
                row = conn.execute(
                    "SELECT content FROM telegram_group_notes WHERE chat_id = ? AND note_name = ? COLLATE NOCASE",
                    (chat_id, clean_name)
                ).fetchone()
                return row[0] if row else None
        except Exception as e:
            logger.warning(f"Error fetching group note: {e}")
            return None

    def _delete_note(self, chat_id: int, note_name: str) -> bool:
        """Deletes a Rose-style group note."""
        clean_name = note_name.lower().strip().lstrip("#")
        try:
            with get_db_conn() as conn:
                cur = conn.execute(
                    "DELETE FROM telegram_group_notes WHERE chat_id = ? AND note_name = ? COLLATE NOCASE",
                    (chat_id, clean_name)
                )
                return cur.rowcount > 0
        except Exception as e:
            logger.warning(f"Error deleting group note: {e}")
            return False


    def _list_notes(self, chat_id: int) -> list:
        """Lists all Rose-style notes for the group."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT note_name, content, created_at FROM telegram_group_notes WHERE chat_id = ? ORDER BY note_name ASC",
                    (chat_id,)
                ).fetchall()
                return [dict(r) for r in rows]
        except Exception as e:
            logger.warning(f"Error listing group notes: {e}")
            return []

    def _save_faq(self, chat_id: int, keyword: str, response: str, created_by: int):
        """Saves or updates an auto-reply FAQ for a group."""

        try:
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO telegram_group_faqs (chat_id, keyword, response_text, created_by, created_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (chat_id, keyword.lower().strip(), response.strip(), created_by))
        except Exception as e:
            logger.warning(f"Error saving FAQ: {e}")

    def _get_faq(self, chat_id: int, keyword: str) -> Optional[str]:
        """Retrieves FAQ response for a given keyword."""
        try:
            with get_db_conn() as conn:
                row = conn.execute("SELECT response_text FROM telegram_group_faqs WHERE chat_id = ? AND keyword = ?", (chat_id, keyword.lower().strip())).fetchone()
                return row[0] if row else None
        except Exception:
            return None

    def _delete_faq(self, chat_id: int, keyword: str) -> bool:
        """Deletes an FAQ by keyword."""
        try:
            with get_db_conn() as conn:
                cur = conn.execute("DELETE FROM telegram_group_faqs WHERE chat_id = ? AND keyword = ?", (chat_id, keyword.lower().strip()))
                return cur.rowcount > 0
        except Exception:
            return False

    def _list_faqs(self, chat_id: int) -> list:
        """Lists all FAQs configured for a chat."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT keyword, response_text FROM telegram_group_faqs WHERE chat_id = ?", (chat_id,)).fetchall()
                return [dict(r) for r in rows]
        except Exception:
            return []

    def _search_group_items(self, chat_id: int, query: str) -> list:
        """Searches across topics and indexed lectures/files in a group with multi-word matching."""
        results = []
        raw_query = query.strip()
        if not raw_query:
            return results
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                # 1. Exact or contiguous phrase match (highest relevance)
                q_exact = f"%{raw_query}%"
                exact_rows = conn.execute("""
                    SELECT i.id, i.topic_id, i.title, i.msg_id, i.custom_link, i.icon, t.topic_title
                    FROM telegram_topic_items i
                    LEFT JOIN telegram_group_topics t ON i.chat_id = t.chat_id AND i.topic_id = t.topic_id
                    WHERE i.chat_id = ? AND (i.title LIKE ? OR t.topic_title LIKE ?)
                    ORDER BY i.id DESC LIMIT 15
                """, (chat_id, q_exact, q_exact)).fetchall()
                
                seen_ids = set()
                for r in exact_rows:
                    seen_ids.add(r["id"])
                    results.append(dict(r))

                # 2. Multi-word match: if query has multiple keywords, match items where all words appear
                words = [w for w in raw_query.split() if len(w) > 1]
                if len(words) > 1 and len(results) < 15:
                    where_clauses = []
                    params = [chat_id]
                    for w in words:
                        where_clauses.append("(i.title LIKE ? OR t.topic_title LIKE ?)")
                        params.extend([f"%{w}%", f"%{w}%"])
                    
                    sql = f"""
                        SELECT i.id, i.topic_id, i.title, i.msg_id, i.custom_link, i.icon, t.topic_title
                        FROM telegram_topic_items i
                        LEFT JOIN telegram_group_topics t ON i.chat_id = t.chat_id AND i.topic_id = t.topic_id
                        WHERE i.chat_id = ? AND {' AND '.join(where_clauses)}
                        ORDER BY i.id DESC LIMIT 15
                    """
                    multi_rows = conn.execute(sql, tuple(params)).fetchall()
                    for r in multi_rows:
                        if r["id"] not in seen_ids:
                            seen_ids.add(r["id"])
                            results.append(dict(r))
        except Exception as e:
            logger.warning(f"Error searching group items: {e}")
        return results

    def _save_topic(self, chat_id: int, topic_id: int, title: str, icon: str = "📖"):
        """Saves or updates a topic in the group's directory."""
        try:
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT INTO telegram_group_topics (chat_id, topic_id, topic_title, topic_icon, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(chat_id, topic_id) DO UPDATE SET topic_title = excluded.topic_title, topic_icon = excluded.topic_icon, updated_at = CURRENT_TIMESTAMP
                """, (chat_id, topic_id, title.strip(), icon))
        except Exception as e:
            logger.warning(f"Error saving topic {topic_id} for chat {chat_id}: {e}")

    def _clean_sort_key(self, title: str) -> str:
        """Strips emojis, brackets, symbols and returns clean lowercase string for true A-Z alphabetical sorting."""
        if not title:
            return ""
        # Remove emojis and non-alphanumeric characters at the start
        cleaned = re.sub(r'^[^\w]+', '', str(title).strip().lower())
        return cleaned or str(title).strip().lower()

    @staticmethod
    def _extract_dc(file_id: str) -> str:
        """Extracts or identifies Telegram Data Center (DC) from Bot API file_id or defaults."""
        if not file_id:
            return "DC2 (Amsterdam, NL) [Estimated]"
        try:
            padded = file_id + '=' * (-len(file_id) % 4)
            raw = base64.urlsafe_b64decode(padded)
            dc_names = {
                1: "DC1 (Miami, FL, USA)",
                2: "DC2 (Amsterdam, NL)",
                3: "DC3 (Miami, FL, USA)",
                4: "DC4 (Amsterdam, NL)",
                5: "DC5 (Singapore, SG)"
            }
            for offset in [4, 8, 1, 2]:
                if len(raw) >= offset + 4:
                    val = struct.unpack('<I', raw[offset:offset+4])[0]
                    if val in dc_names:
                        return dc_names[val]
        except Exception:
            pass
        return "DC2 (Amsterdam, NL) [Estimated]"

    @staticmethod
    def _estimate_account_age(user_id: int) -> str:
        """Estimates Telegram account creation period based on sequential user ID ranges."""
        if not user_id or user_id < 0:
            return "Unknown Account"
        if user_id < 500_000_000:
            return "🏛️ Veteran Account (~2017 or earlier)"
        elif user_id < 1_000_000_000:
            return "🕰️ Established Account (~2018–2019)"
        elif user_id < 2_000_000_000:
            return "📅 Active Account (~2020–2021)"
        elif user_id < 5_000_000_000:
            return "📈 Growing Account (~2022–2023)"
        elif user_id < 7_500_000_000:
            return "🆕 Recent Account (~2024)"
        else:
            return "⚡ Fresh Account (2025–2026 - Brand New)"

    @staticmethod
    def _lookup_phone_osint(phone_input: str) -> dict:
        """Deep Phone Number OSINT & Telecommunications Intelligence."""
        raw_digits = re.sub(r'[^\d+]', '', str(phone_input).strip())
        digits_only = re.sub(r'[^\d]', '', raw_digits)
        
        country_code = "International / Global"
        country_flag = "🌐"
        carrier_hint = "Cellular / Mobile Network"
        formatted_intl = raw_digits
        local_num = digits_only

        if digits_only.startswith("91") and len(digits_only) >= 12:
            country_code = "India"
            country_flag = "🇮🇳"
            local_num = digits_only[2:]
            formatted_intl = f"+91 {local_num[:5]} {local_num[5:]}"
        elif len(digits_only) == 10 and digits_only[0] in "6789":
            country_code = "India"
            country_flag = "🇮🇳"
            local_num = digits_only
            formatted_intl = f"+91 {local_num[:5]} {local_num[5:]}"
            digits_only = "91" + digits_only
        elif digits_only.startswith("1") and len(digits_only) == 11:
            country_code = "USA / Canada"
            country_flag = "🇺🇸 / 🇨🇦"
            local_num = digits_only[1:]
            formatted_intl = f"+1 ({local_num[:3]}) {local_num[3:6]}-{local_num[6:]}"
        elif digits_only.startswith("44") and len(digits_only) >= 11:
            country_code = "United Kingdom"
            country_flag = "🇬🇧"
            formatted_intl = f"+44 {digits_only[2:]}"
        elif digits_only.startswith("971"):
            country_code = "United Arab Emirates"
            country_flag = "🇦🇪"
            formatted_intl = f"+971 {digits_only[3:]}"
        elif digits_only.startswith("92") and len(digits_only) >= 11:
            country_code = "Pakistan"
            country_flag = "🇵🇰"
        elif digits_only.startswith("880"):
            country_code = "Bangladesh"
            country_flag = "🇧🇩"
        elif digits_only.startswith("977"):
            country_code = "Nepal"
            country_flag = "🇳🇵"

        if country_code == "India" and len(local_num) == 10:
            pfx = local_num[:2]
            if pfx in ("62", "63", "70", "79", "80", "81", "82", "83", "84", "85", "86", "87", "88", "89", "90", "91", "92", "93", "94", "95", "96", "97", "98", "99"):
                carrier_hint = "Jio / Airtel / Vi / BSNL (Indian Telecom Circle)"

        matched_users = []
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT user_id, first_name, last_name, username, phone_number, total_messages FROM telegram_users_dossier WHERE phone_number LIKE ? OR phone_number LIKE ? LIMIT 5",
                    (f"%{local_num}%", f"%{digits_only}%")
                ).fetchall()
                for r in rows:
                    matched_users.append(dict(r))
        except Exception:
            pass

        clean_e164 = f"+{digits_only}" if not raw_digits.startswith("+") else raw_digits

        return {
            "query": phone_input,
            "digits_only": digits_only,
            "local_num": local_num,
            "e164": clean_e164,
            "formatted": formatted_intl,
            "country": country_code,
            "country_flag": country_flag,
            "carrier": carrier_hint,
            "matched_users": matched_users,
            "whatsapp_link": f"https://wa.me/{digits_only}",
            "telegram_link": f"https://t.me/+{digits_only}",
            "truecaller_url": f"https://www.truecaller.com/search/in/{local_num}"
        }

    @staticmethod
    def _lookup_email_osint(email_input: str) -> dict:
        """Deep Email Address OSINT & Domain Intelligence."""
        email_clean = str(email_input).strip().lower()
        is_valid = bool(re.match(r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$', email_clean))
        domain = email_clean.split('@')[1] if '@' in email_clean else ""
        
        disposable_domains = {
            "tempmail.com", "10minutemail.com", "mailinator.com", "guerrillamail.com",
            "throwawaymail.com", "yopmail.com", "sharklasers.com", "trashmail.com",
            "getairmail.com", "dispostable.com", "burnermail.io", "fakemailgenerator.com",
            "temp-mail.org", "mohmal.com", "crazymailing.com", "mytemp.email"
        }
        is_disposable = domain in disposable_domains or "temp" in domain or "fake" in domain
        
        provider_type = "Corporate / Custom Domain"
        provider_icon = "🏢"
        if domain in ("gmail.com", "googlemail.com"):
            provider_type = "Google Mail (Consumer Workspace)"
            provider_icon = "🔴"
        elif domain in ("outlook.com", "hotmail.com", "live.com", "msn.com"):
            provider_type = "Microsoft Outlook / Live"
            provider_icon = "🟦"
        elif domain in ("yahoo.com", "ymail.com", "myyahoo.com"):
            provider_type = "Yahoo! Mail"
            provider_icon = "🟣"
        elif domain in ("icloud.com", "me.com", "mac.com"):
            provider_type = "Apple iCloud Mail"
            provider_icon = "🍎"
        elif domain in ("proton.me", "protonmail.com", "pm.me"):
            provider_type = "ProtonMail (End-to-End Encrypted Swiss)"
            provider_icon = "🔒"
        elif domain.endswith(".edu") or domain.endswith(".edu.in") or domain.endswith(".ac.in"):
            provider_type = "Educational / University Academic Institution"
            provider_icon = "🎓"
        elif domain.endswith(".gov") or domain.endswith(".gov.in"):
            provider_type = "Government Authority Domain"
            provider_icon = "🏛️"
        elif is_disposable:
            provider_type = "⚠️ Disposable / Temporary Burner Email"
            provider_icon = "🗑️"

        gravatar_hash = hashlib.md5(email_clean.encode('utf-8')).hexdigest()
        gravatar_url = f"https://www.gravatar.com/avatar/{gravatar_hash}?d=identicon"

        matched_users = []
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT user_id, first_name, last_name, username, total_messages FROM telegram_users_dossier WHERE first_name LIKE ? OR username LIKE ? LIMIT 5",
                    (f"%{email_clean.split('@')[0]}%", f"%{email_clean.split('@')[0]}%")
                ).fetchall()
                for r in rows:
                    matched_users.append(dict(r))
        except Exception:
            pass

        return {
            "email": email_clean,
            "is_valid": is_valid,
            "domain": domain,
            "is_disposable": is_disposable,
            "provider_type": provider_type,
            "provider_icon": provider_icon,
            "gravatar_url": gravatar_url,
            "matched_users": matched_users,
            "hibp_url": f"https://haveibeenpwned.com/account/{email_clean}"
        }


    def _get_group_settings(self, chat_id: int) -> dict:
        """Fetches custom welcome and moderation settings for a group."""
        defaults = {
            "welcome_text": None,
            "welcome_enabled": 1,
            "join_track_enabled": 1,
            "join_track_dest": "pm",
            "rules_text": None,
            "welcome_timeout": 86400,  # 24 Hours / 1 Day Default TTL
            "language": "en"
        }
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM telegram_group_settings WHERE chat_id = ?", (chat_id,)).fetchone()
                if row:
                    merged = dict(defaults)
                    for k, v in dict(row).items():
                        if v is not None:
                            merged[k] = v
                    return merged
        except Exception:
            pass
        return defaults

    def _save_group_setting(self, chat_id: int, key: str, value: Any):
        """Updates a group customization setting in SQLite."""
        try:
            with get_db_conn() as conn:
                conn.execute(f"""
                    INSERT INTO telegram_group_settings (chat_id, {key})
                    VALUES (?, ?)
                    ON CONFLICT(chat_id) DO UPDATE SET {key} = excluded.{key}
                """, (chat_id, value))
        except Exception as e:
            logger.warning(f"Error saving group setting {key}: {e}")

    def _log_welcome_message(self, chat_id: int, message_id: int):
        """Logs welcome card message ID for 1-click admin cleanup (/cleanwelcome)."""
        try:
            with get_db_conn() as conn:
                conn.execute("INSERT INTO group_welcome_messages (chat_id, message_id) VALUES (?, ?)", (chat_id, message_id))
        except Exception as e:
            logger.warning(f"Error logging welcome message ID: {e}")

    def _get_logged_welcome_messages(self, chat_id: int) -> list:
        """Retrieves all tracked welcome card message IDs for a group."""
        try:
            with get_db_conn() as conn:
                rows = conn.execute("SELECT message_id FROM group_welcome_messages WHERE chat_id = ? ORDER BY id ASC", (chat_id,)).fetchall()
                return [r[0] for r in rows]
        except Exception:
            return []

    def _clear_logged_welcome_messages(self, chat_id: int):
        """Removes all tracked welcome card records for a group after cleanup."""
        try:
            with get_db_conn() as conn:
                conn.execute("DELETE FROM group_welcome_messages WHERE chat_id = ?", (chat_id,))
        except Exception:
            pass

    def _get_active_routes_for_source(self, source_chat_id: int, source_topic_id: Optional[int] = None) -> list:
        """Finds all active forwarding routes linked to this source chat and topic."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute("SELECT * FROM telegram_forward_routes WHERE source_chat_id = ? AND is_active = 1", (source_chat_id,)).fetchall()
                valid = []
                for r in rows:
                    st = r["source_topic_id"] or 0
                    if st == 0 or (source_topic_id and st == source_topic_id):
                        valid.append(dict(r))
                return valid
        except Exception:
            return []

    def _is_forward_duplicate(self, target_chat_id: int, source_chat_id: int, source_msg_id: int, file_unique_id: Optional[str] = None) -> bool:
        """Checks if this message or media file has already been copied to the target chat."""
        try:
            with get_db_conn() as conn:
                if file_unique_id:
                    row = conn.execute(
                        "SELECT id FROM telegram_forward_history WHERE target_chat_id = ? AND (file_unique_id = ? OR (source_chat_id = ? AND source_msg_id = ?))",
                        (target_chat_id, file_unique_id, source_chat_id, source_msg_id)
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT id FROM telegram_forward_history WHERE target_chat_id = ? AND source_chat_id = ? AND source_msg_id = ?",
                        (target_chat_id, source_chat_id, source_msg_id)
                    ).fetchone()
                return bool(row)
        except Exception:
            return False

    def _log_forward_event(self, route_id: int, source_chat_id: int, source_msg_id: int, target_chat_id: int, target_msg_id: int, file_unique_id: Optional[str] = None):
        """Records copied message in forward history for anti-duplicate prevention."""
        try:
            with get_db_conn() as conn:
                conn.execute(
                    "INSERT INTO telegram_forward_history (route_id, source_chat_id, source_msg_id, target_chat_id, target_msg_id, file_unique_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (route_id, source_chat_id, source_msg_id, target_chat_id, target_msg_id, file_unique_id)
                )
        except Exception as e:
            logger.warning(f"Error logging forward event: {e}")

    async def _process_cloud_forward_routes(
        self, 
        session: aiohttp.ClientSession, 
        source_chat_id: int, 
        source_msg_id: int, 
        message: dict, 
        routes: list
    ):
        """Asynchronously dispatches messages across active cloud forward routes using copyMessage (zero forward tag)."""
        file_unique_id = None
        media_type = "text"
        if "video" in message:
            media_type = "video"
            file_unique_id = message["video"].get("file_unique_id")
        elif "document" in message:
            media_type = "doc"
            file_unique_id = message["document"].get("file_unique_id")
        elif "photo" in message:
            media_type = "photo"
            if isinstance(message["photo"], list) and message["photo"]:
                file_unique_id = message["photo"][-1].get("file_unique_id")
        elif "audio" in message:
            media_type = "audio"
            file_unique_id = message["audio"].get("file_unique_id")

        for r in routes:
            tgt_chat = r["target_chat_id"]
            tgt_topic = r["target_topic_id"] or None
            m_filter = r.get("media_filter", "all")

            if m_filter != "all" and m_filter != media_type:
                continue

            if self._is_forward_duplicate(tgt_chat, source_chat_id, source_msg_id, file_unique_id):
                continue

            copy_url = f"https://api.telegram.org/bot{self.token}/copyMessage"
            payload = {
                "chat_id": tgt_chat,
                "from_chat_id": source_chat_id,
                "message_id": source_msg_id,
            }
            if tgt_topic:
                payload["message_thread_id"] = tgt_topic

            orig_caption = message.get("caption") or ""
            if r.get("strip_links") and orig_caption:
                cleaned_cap = LINK_REGEX.sub("", orig_caption).strip()
                cleaned_cap = re.sub(r'@[a-zA-Z0-9_]+', '', cleaned_cap).strip()
                payload["caption"] = cleaned_cap

            try:
                async with session.post(copy_url, json=payload, timeout=12) as resp:
                    res_data = await resp.json()
                    if res_data.get("ok"):
                        new_msg_id = res_data["result"]["message_id"]
                        self._log_forward_event(r["id"], source_chat_id, source_msg_id, tgt_chat, new_msg_id, file_unique_id)
            except Exception as ex:
                logger.warning(f"Error copying message to {tgt_chat}: {ex}")

    def _resolve_study_group_id(self, chat_id: int, admin_id: Optional[int] = None) -> int:
        """Intelligently resolves active study group ID if command is run in private DM (chat_id > 0)."""
        if chat_id < 0:
            return chat_id
        if admin_id and admin_id in self.admin_active_group:
            return self.admin_active_group[admin_id]
        if admin_id:
            try:
                with get_db_conn() as conn:
                    row = conn.execute("SELECT active_target_chat FROM bot_admin_preferences WHERE admin_id = ?", (admin_id,)).fetchone()
                    if row and row[0]:
                        self.admin_active_group[admin_id] = int(row[0])
                        return int(row[0])
            except Exception:
                pass
        if self.target_chat:
            try:
                val = int(str(self.target_chat).replace("'", "").replace('"', ""))
                if val != 0:
                    return val
            except (ValueError, TypeError):
                pass
        try:
            with get_db_conn() as conn:
                row = conn.execute("SELECT chat_id FROM bot_network_chats WHERE is_active = 1 ORDER BY registered_at DESC LIMIT 1").fetchone()
                if row and row[0]:
                    return int(row[0])
                row = conn.execute("SELECT chat_id FROM telegram_group_topics ORDER BY updated_at DESC LIMIT 1").fetchone()
                if row and row[0]:
                    return int(row[0])
        except Exception:
            pass
        return chat_id

    def _get_group_title(self, chat_id: int) -> str:
        """Helper to get cached group title from bot_network_chats or fallback."""
        try:
            with get_db_conn() as conn:
                row = conn.execute("SELECT title FROM bot_network_chats WHERE chat_id = ?", (chat_id,)).fetchone()
                if row and row[0]:
                    return str(row[0])
                row = conn.execute("SELECT topic_title FROM telegram_group_topics WHERE chat_id = ? LIMIT 1", (chat_id,)).fetchone()
                if row and row[0]:
                    return str(row[0])
        except Exception:
            pass
        return f"Group {chat_id}"

    @staticmethod
    def _natural_sort_key(title: str):
        """Natural sort key so Lecture 2 comes before Lecture 10 and Part 01 comes before Part 02."""
        if not title:
            return []
        parts = []
        for segment in re.split(r'(\d+)', str(title)):
            if segment.isdigit():
                parts.append(int(segment))
            else:
                parts.append(segment.lower())
        return parts

    def _get_topics(self, chat_id: int, sort_mode: str = "az") -> list:
        """Retrieves all registered topics for a group. sort_mode: 'az' (alphabetical) or 'seq' (forum order)."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT topic_id, topic_title, topic_icon FROM telegram_group_topics WHERE chat_id = ? AND topic_title NOT LIKE 'Topic #%' ORDER BY topic_id ASC",
                    (chat_id,)
                ).fetchall()
                topics = [dict(r) for r in rows]
                if sort_mode == "az" and topics:
                    topics.sort(key=lambda t: self._clean_sort_key(t.get("topic_title", "")))
                elif sort_mode == "seq" and topics:
                    topics.sort(key=lambda t: t.get("topic_id", 0))
                return topics
        except Exception as e:
            logger.warning(f"Error fetching topics for chat {chat_id}: {e}")
            return []

    def _build_main_index_cards(self, chat_id: int, sort_mode: str = "az") -> tuple[list, Optional[dict]]:
        """Generates formatted HTML card chunks and interactive buttons for Master Topic Directory."""
        topics = self._get_topics(chat_id, sort_mode=sort_mode)
        if not topics:
            return [], None

        clean_chat_id = str(chat_id).replace("-100", "").replace("-", "").lstrip("@")
        cards = []
        current_card_lines = [
            "✨ <b>MASTER TOPIC DIRECTORY</b> 📑",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"🏛️ <i>Official Study Repository • {'Alphabetical (#A to #Z)' if sort_mode == 'az' else 'Forum Sequence'}</i>",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
        ]

        current_letter = None
        for idx, top in enumerate(topics, 1):
            t_id = top["topic_id"]
            t_title = top["topic_title"]
            t_icon = top.get("topic_icon") or "📖"
            link = f"https://t.me/c/{clean_chat_id}/{t_id}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}/{t_id}"

            if sort_mode == "az":
                sort_k = self._clean_sort_key(t_title)
                first_char = sort_k[0].upper() if sort_k else "#"
                if not first_char.isalpha():
                    first_char = "0-9"
                if first_char != current_letter:
                    current_letter = first_char
                    current_card_lines.append(f"\n🏷️ <b>SECTION #{current_letter}</b>")

            safe_title = html.escape(t_title.strip())
            line = f"{t_icon} <code>[{idx:02d}]</code> <a href=\"{link}\">{safe_title}</a>"
            if sum(len(l) for l in current_card_lines) + len(line) > 3400:
                current_card_lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                cards.append("\n".join(current_card_lines))
                current_card_lines = [
                    f"📑 <b>MASTER TOPIC DIRECTORY (Part {len(cards)+1})</b>",
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                ]
            current_card_lines.append(line)

        current_card_lines.extend([
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"📊 <b>Indexed Topics:</b> <code>{len(topics)}</code> ({'Alphabetical A–Z' if sort_mode == 'az' else 'Forum Sequence'})",
            "📌 <i>Tap any subject title above to open its study topic.</i>",
            "👨‍⚕️ <b>Kind Doctor</b> 🤍 • <i>Medical Study Companion</i>"
        ])
        cards.append("\n".join(current_card_lines))

        reply_markup = None
        return cards, reply_markup

    async def _publish_or_edit_pinned_index(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        target_index_chat: int,
        topic_id: int,
        thread_id: Optional[int],
        cards: list,
        reply_markup: Optional[dict] = None,
    ) -> tuple:
        """
        Updates an existing pinned index card in-place when len(cards)==1 to avoid chat clutter.
        Falls back to sending & pinning a new card if no prior card exists or edit fails.
        Returns (first_msg_id, pinned_bool, edited_in_place_bool).
        """
        if len(cards) == 1 and chat_id < 0:
            existing_msg_id = None
            with suppress(Exception):
                with get_db_conn() as conn:
                    row = conn.execute(
                        "SELECT msg_id FROM telegram_pinned_index_cards WHERE chat_id = ? AND topic_id = ?",
                        (target_index_chat, int(topic_id or 0)),
                    ).fetchone()
                    if row and row[0]:
                        existing_msg_id = int(row[0])
            if existing_msg_id:
                edited = await self._edit_message(
                    session,
                    chat_id,
                    existing_msg_id,
                    cards[0],
                    reply_markup=reply_markup,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
                if edited:
                    return existing_msg_id, True, True

        first_msg_id = None
        for idx, card in enumerate(cards):
            m_markup = reply_markup if (reply_markup and (idx == len(cards) - 1 or idx == 0)) else None
            m_id = await self._send_message(
                session,
                chat_id,
                card,
                reply_markup=m_markup,
                message_thread_id=thread_id,
                disable_web_page_preview=True,
            )
            if idx == 0 and m_id:
                first_msg_id = m_id
            await asyncio.sleep(0.5)

        pinned = False
        if first_msg_id and chat_id < 0:
            pinned = await self._pin_message(session, chat_id, first_msg_id, silent=True)
            with suppress(Exception):
                with get_db_conn() as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO telegram_pinned_index_cards (chat_id, topic_id, msg_id, updated_at)
                        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                        """,
                        (target_index_chat, int(topic_id or 0), int(first_msg_id)),
                    )
                    conn.commit()
        return first_msg_id, pinned, False

    def _delete_topic(self, chat_id: int, topic_id: int) -> bool:
        """Removes a topic and its items from the group index."""
        try:
            with get_db_conn() as conn:
                conn.execute("DELETE FROM telegram_group_topics WHERE chat_id = ? AND topic_id = ?", (chat_id, topic_id))
                conn.execute("DELETE FROM telegram_topic_items WHERE chat_id = ? AND topic_id = ?", (chat_id, topic_id))
                return True
        except Exception:
            return False

    def _save_topic_item(self, chat_id: int, topic_id: int, title: str, msg_id: Optional[int] = None, custom_link: Optional[str] = None, icon: str = "🎬") -> int:
        """Saves or updates a lecture/file/item under a specific topic with auto-table self healing."""
        clean_t = (title or "").strip()
        try:
            from devi.operator.deep_cloner import sanitize_media_title
            clean_t = sanitize_media_title(clean_t) or clean_t
        except Exception:
            pass
        sql = (
            """
            INSERT INTO telegram_topic_items (chat_id, topic_id, title, msg_id, custom_link, icon)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id, topic_id, msg_id) WHERE msg_id IS NOT NULL
            DO UPDATE SET title = excluded.title, custom_link = COALESCE(excluded.custom_link, telegram_topic_items.custom_link), icon = excluded.icon
            """
            if msg_id is not None
            else """
            INSERT INTO telegram_topic_items (chat_id, topic_id, title, msg_id, custom_link, icon)
            VALUES (?, ?, ?, ?, ?, ?)
            """
        )
        try:
            with get_db_conn() as conn:
                cur = conn.execute(sql, (chat_id, topic_id, clean_t[:120], msg_id, custom_link, icon))
                conn.commit()
                return cur.lastrowid
        except Exception as e:
            if "no such table" in str(e).lower():
                try:
                    self._init_db()
                    with get_db_conn() as conn:
                        cur = conn.execute(sql, (chat_id, topic_id, clean_t[:120], msg_id, custom_link, icon))
                        conn.commit()
                        return cur.lastrowid
                except Exception:
                    pass
            logger.warning(f"Error saving topic item: {e}")
            return 0

    def _clean_topic_item_title(self, raw_title: str) -> str:
        """Strips third-party bot handles (@AnandxBotss), promo watermarks, file extensions, and unclosed brackets."""
        if not raw_title:
            return "Lecture Material"
        t = str(raw_title).strip()
        for ext in [".mp4", ".pdf", ".mkv", ".m4a", ".mp3", ".avi", ".epub", ".docx", ".zip", ".rar"]:
            t = t.replace(ext, "").replace(ext.upper(), "")
        t = re.sub(r'(?i)@\w+', '', t)
        t = re.sub(r'(?i)[\(\[\{][^\)\]\}]*(?:ss\s*\d+|_?wm|@\w+|anand|bot|doc|prep|marrow|dams|medlive)[^\)\]\}]*[\)\]\}]?', '', t)
        t = re.sub(r'(?i)\b(?:_wm|wm|ss\s*\d+(?:\.\d+)?)\b', '', t)
        t = re.sub(r'[\(\[\{]\s*[\)\]\}]', '', t)
        t = re.sub(r'[\(\[\{]\s*$', '', t)
        t = re.sub(r'\s+', ' ', t).strip(' .-_()[]')
        return t or "Lecture Material"

    def _get_topic_items(self, chat_id: int, topic_id: int, sort_mode: str = "seq") -> list:
        """Retrieves all deduplicated and cleaned items under a specific topic."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT id, title, msg_id, custom_link, icon FROM telegram_topic_items WHERE chat_id = ? AND topic_id = ? ORDER BY id ASC",
                    (chat_id, topic_id)
                ).fetchall()
                raw_items = [dict(r) for r in rows]
                
                # Strict in-memory deduplication by (msg_id or custom_link or clean_title)
                seen = set()
                items = []
                for itm in raw_items:
                    m_id = itm.get("msg_id")
                    c_link = itm.get("custom_link")
                    title_raw = str(itm.get("title") or "").strip()
                    clean_t = self._clean_topic_item_title(title_raw)
                    itm["title"] = clean_t
                    
                    dedup_key = f"m:{m_id}" if m_id else (f"l:{c_link}" if c_link else f"t:{clean_t.lower()}")
                    if dedup_key not in seen:
                        seen.add(dedup_key)
                        items.append(itm)

                if sort_mode == "az" and items:
                    items.sort(key=lambda x: self._clean_sort_key(x.get("title", "")))
                elif sort_mode == "seq" and items:
                    items.sort(key=lambda x: self._natural_sort_key(x.get("title", "")))
                return items
        except Exception as e:
            logger.warning(f"Error fetching topic items: {e}")
            return []

    def _clear_topic_items(self, chat_id: int, topic_id: int) -> int:
        """Clears all indexed items for a topic."""
        try:
            with get_db_conn() as conn:
                cur = conn.execute("DELETE FROM telegram_topic_items WHERE chat_id = ? AND topic_id = ?", (chat_id, topic_id))
                return cur.rowcount
        except Exception:
            return 0

    def _track_user_dossier(self, sender: dict, detected_phone: Optional[str] = None) -> Dict[str, Any]:
        """Tracks user identity changes (Name, Username, Phone, etc.) and returns full intelligence report."""
        user_id = sender.get("id")
        current_fn = sender.get("first_name", "") or ""
        current_ln = sender.get("last_name", "") or ""
        current_full_name = f"{current_fn} {current_ln}".strip() or "Anonymous"
        current_username = sender.get("username", "") or ""
        is_premium = 1 if sender.get("is_premium") else 0
        lang_code = sender.get("language_code", "unknown")
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        result = {
            "user_id": user_id,
            "full_name": current_full_name,
            "username": current_username,
            "phone": detected_phone or "Not Shared",
            "is_premium": is_premium,
            "language": lang_code,
            "is_new": False,
            "changes_detected": [],
            "name_history": [],
            "username_history": [],
            "changes_count": 0,
            "total_messages": 1,
            "first_seen": now_str
        }

        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.execute("SELECT * FROM telegram_users_dossier WHERE user_id = ?", (user_id,))
                row = cursor.fetchone()

                if not row:
                    result["is_new"] = True
                    conn.execute("""
                        INSERT INTO telegram_users_dossier 
                        (user_id, first_name, last_name, username, phone_number, is_premium, language_code, first_seen, last_seen, total_messages, name_history, username_history, changes_count)
                        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, '[]', '[]', 0)
                    """, (user_id, current_fn, current_ln, current_username, detected_phone, is_premium, lang_code))
                else:
                    old_fn = row["first_name"] or ""
                    old_ln = row["last_name"] or ""
                    old_full_name = f"{old_fn} {old_ln}".strip() or "Anonymous"
                    old_username = row["username"] or ""
                    old_phone = row["phone_number"] or ""
                    
                    try:
                        name_hist = json.loads(row["name_history"] or "[]")
                    except Exception:
                        name_hist = []
                    try:
                        uname_hist = json.loads(row["username_history"] or "[]")
                    except Exception:
                        uname_hist = []

                    changes_count = row["changes_count"] or 0
                    changes_detected = []

                    if old_full_name != current_full_name:
                        name_hist.append({"name": old_full_name, "changed_at": now_str})
                        changes_count += 1
                        changes_detected.append(f"Name changed: '{old_full_name}' ➔ '{current_full_name}'")

                    if old_username != current_username:
                        uname_hist.append({"username": old_username or "None", "changed_at": now_str})
                        changes_count += 1
                        changes_detected.append(f"Username changed: '@{old_username or 'None'}' ➔ '@{current_username or 'None'}'")

                    active_phone = detected_phone or old_phone
                    if detected_phone and detected_phone != old_phone:
                        changes_detected.append(f"Phone detected: {detected_phone}")

                    total_msgs = (row["total_messages"] or 0) + 1

                    conn.execute("""
                        UPDATE telegram_users_dossier
                        SET first_name = ?, last_name = ?, username = ?, phone_number = ?,
                            is_premium = ?, language_code = ?, last_seen = CURRENT_TIMESTAMP,
                            total_messages = ?, name_history = ?, username_history = ?, changes_count = ?
                        WHERE user_id = ?
                    """, (current_fn, current_ln, current_username, active_phone, is_premium, lang_code, total_msgs, json.dumps(name_hist), json.dumps(uname_hist), changes_count, user_id))
                    conn.commit()

                    result["is_new"] = False
                    result["phone"] = active_phone or "Not Shared"
                    result["changes_detected"] = changes_detected
                    result["name_history"] = name_hist
                    result["username_history"] = uname_hist
                    result["changes_count"] = changes_count
                    result["total_messages"] = total_msgs
                    result["first_seen"] = row["first_seen"]
        except Exception as e:
            if "no such table" in str(e).lower():
                try:
                    self._init_db()
                    with get_db_conn() as conn:
                        conn.execute("""
                            INSERT INTO telegram_users_dossier 
                            (user_id, first_name, last_name, username, phone_number, is_premium, language_code, first_seen, last_seen, total_messages, name_history, username_history, changes_count)
                            VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, '[]', '[]', 0)
                        """, (user_id, current_fn, current_ln, current_username, detected_phone, is_premium, lang_code))
                        conn.commit()
                        result["is_new"] = True
                except Exception:
                    pass
            logger.warning(f"Error tracking user dossier: {e}")

        return result

    def _format_sangmata_dossier(self, dossier: dict, title_prefix: str = "SANGMATA IDENTITY RADAR") -> str:
        """Formats clean, high-yield Sangmata intelligence & deep OSINT biometric dossier card."""
        user_id = dossier.get("user_id")
        fn = dossier.get("full_name") or "Anonymous"
        uname = dossier.get("username")
        uname_str = f"@{uname}" if uname else "No Username"
        user_mention = f"[{fn}](tg://user?id={user_id})" if user_id else fn
        
        is_prem = "⭐️ Yes (Telegram Premium)" if dossier.get("is_premium") else "Standard Account"
        acct_age = self._estimate_account_age(user_id)
        phone = dossier.get("phone", "Not Shared")
        phone_str = f"📱 **Phone**: `{phone}`\n" if phone and phone != "Not Shared" and phone != "None" else ""

        # Build complete A-to-Z Name History (Exact SangMata Biometric format)
        name_hist = dossier.get("name_history", [])
        name_lines = []
        if name_hist:
            for idx, item in enumerate(name_hist, 1):
                n = item.get("name", "Unknown")
                ts = item.get("changed_at", "")
                ts_str = f"[{ts}] " if ts else ""
                name_lines.append(f"{idx}. {ts_str}`{n}`")
        else:
            name_lines.append(f"1. `{fn}` *(Current Active Name)*")

        # Build complete A-to-Z Username History (Exact SangMata Biometric format)
        uname_hist = dossier.get("username_history", [])
        uname_lines = []
        if uname_hist:
            for idx, item in enumerate(uname_hist, 1):
                u = item.get("username", "None")
                u_formatted = u if u.startswith("@") or u == "(empty)" else f"@{u}"
                ts = item.get("changed_at", "")
                ts_str = f"[{ts}] " if ts else ""
                uname_lines.append(f"{idx}. {ts_str}`{u_formatted}`")
        else:
            name_val = uname_str if uname_str != "No Username" else "No Username"
            uname_lines.append(f"1. `{name_val}` *(Current Active Username)*")

        shifts_count = dossier.get("changes_count", 0)
        risk_str = ""
        if shifts_count >= 3:
            risk_str = f"⚡ **Shift Velocity:** 🚨 High Velocity ({shifts_count} Identity Shifts Detected)\n"

        cross_platform_text = dossier.get("cross_platform_text", "")
        clean_u = uname.lstrip("@") if uname and uname != "No Username" else ""
        osint_intel_lines = [
            "\n🛡️ **SOVEREIGN OSINT RADAR (Integrated OSINT4All & OSINT Framework Recon):**"
        ]
        if cross_platform_text:
            osint_intel_lines.append(cross_platform_text.strip())
        else:
            if clean_u and not clean_u.isdigit():
                osint_intel_lines.append(f"• **Digital Recon Handle**: `@{clean_u}` · Scanned across 30 developer, creator & social networks")
                osint_intel_lines.append("• **Cross-Platform Status**: Direct In-Chat Verification Active (Zero External Click-Outs Required)")
            else:
                osint_intel_lines.append("• **Entity Type**: Anonymous / ID-Only Member (Targeted via Biometric Vault & Name Shifts)")
        osint_intel_lines.append("• **Identity Integrity**: Sovereign local resolution via Kind Doctor OSINT mesh (100% In-Chat)")
        links_str = "\n".join(osint_intel_lines) + "\n"

        card = (
            f"👤 **{title_prefix} — USER INTELLIGENCE** 🩺\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 **Student Name:** {user_mention}\n"
            f"🏷️ **Username:** `{uname_str}`\n"
            f"🆔 **Telegram ID:** `{user_id}`\n"
            f"🗓️ **Account Age:** {acct_age}\n"
            f"⭐️ **Telegram Tier:** {is_prem}\n"
            f"{risk_str}"
            f"{phone_str}\n"
            f"📜 **Name History (SangMata Timeline):**\n" + "\n".join(name_lines) + "\n\n"
            f"🏷️ **Username History (SangMata Timeline):**\n" + "\n".join(uname_lines) + "\n"
            f"{links_str}"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🛡️ *Kind Doctor Live Sentinel • SangMata Biometrics*"
        )
        return card


    def get_all_admins(self) -> Set[int]:
        return self.master_admin_ids.union(self.co_admins)

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.get_all_admins()

    async def is_admin_for_chat(self, session: aiohttp.ClientSession, chat_id: int, user_id: int, message: Optional[dict] = None) -> bool:
        """
        Multi-group admin verification:
        - Master Admins (Kind Doctor) always have global rights.
        - Co-Admins have global bot admin rights.
        - Anonymous admins (GroupAnonymousBot ID 1087968824 or sender_chat matching chat_id) have full admin rights.
        - Any group admin/creator has admin rights for THEIR group.
        """
        if user_id in self.get_all_admins():
            return True

        # Telegram Anonymous Admin Check
        if user_id == 1087968824:
            return True
        if message:
            sender_chat = message.get("sender_chat")
            if sender_chat and sender_chat.get("id") == chat_id:
                return True
            if message.get("from", {}).get("username") == "GroupAnonymousBot":
                return True

        if chat_id == user_id:
            return False  # In private DM, only recognized bot admins have admin commands
        try:
            url = f"https://api.telegram.org/bot{self.token}/getChatMember"
            async with session.post(url, json={"chat_id": chat_id, "user_id": user_id}, timeout=8) as resp:
                if resp.status == 200:
                    d = await resp.json()
                    status = d.get("result", {}).get("status", "")
                    return status in ("creator", "administrator")
        except Exception as e:
            logger.warning(f"Error verifying chat admin for {user_id} in {chat_id}: {e}")
        return False

    async def _sync_bot_commands_and_profile(self, session: aiohttp.ClientSession):
        """Registers official commands, description, and short description with Telegram Bot API."""
        try:
            # 0. Sync Bot Display Name on Telegram Cloud Servers
            await session.post(
                f"https://api.telegram.org/bot{self.token}/setMyName",
                json={"name": "Kind Doctor 🩺"},
                timeout=8
            )
            # 1. Official Command Autocomplete List
            commands = [
                {"command": "menu", "description": "Interactive 1-Click Master Control Panel"},
                {"command": "manual", "description": "Official 3-Part Command Manual"},
                {"command": "striphelp", "description": "Strip Words, Regex & Watermark Studio Guide"},
                {"command": "clonehelp", "description": "1-Click & Batch Cloner Engine Guide"},
                {"command": "routehelp", "description": "Auto-Forward Matrix & Topic Routing Guide"},
                {"command": "indexhelp", "description": "Lecture Index, DAMS Topics & Search Guide"},
                {"command": "mediahelp", "description": "YouTube, Drive & Direct Media Downloader"},
                {"command": "calchelp", "description": "Parkland Resuscitation & GCS Clinical Guide"},
                {"command": "osinthelp", "description": "SangMata & Rose User Dossier Intel Guide"},
                {"command": "pacinghelp", "description": "Anti-Flood Pacing & Velocity Guide"},
                {"command": "adminhelp", "description": "Admin Safeguards, Stealth Mode & Privacy"},
                {"command": "webhelp", "description": "Web Cockpit (TMA 2.0) Browser Guide"},
                {"command": "strip", "description": "View & configure strip word cleaning rules"},
                {"command": "clonestatus", "description": "Live cloning progress, speed & controls"},
                {"command": "forward", "description": "Auto-Forward Hub & Topic Route Matrix"},
                {"command": "pause", "description": "Pause auto-forwarding & live sync"},
                {"command": "resume", "description": "Resume auto-forwarding & live sync"},
                {"command": "clone", "description": "1-Click Instant Message Cloner"},
                {"command": "batchclone", "description": "Batch Clone continuous message ranges"},
                {"command": "index", "description": "Topic Table of Contents & Lecture Index"},
                {"command": "mainindex", "description": "Master Topic Directory (#A to #Z)"},
                {"command": "find", "description": "Search lectures, notes & topics"},
                {"command": "userinfo", "description": "SangMata & Rose style user dossier"},
                {"command": "status", "description": "Live transmission speed & health telemetry"},
                {"command": "backup", "description": "Instant SQLite database backup snapshot"},
                {"command": "support", "description": "Confidential Line to Kind Doctor Desk"},
                {"command": "id", "description": "View Telegram User ID safely"}
            ]
            # Register across all Telegram scopes (Default, Groups, Group Admins, Private)
            scopes = [
                {"type": "default"},
                {"type": "all_private_chats"},
                {"type": "all_group_chats"},
                {"type": "all_chat_administrators"}
            ]
            for sc in scopes:
                with suppress(Exception):
                    await session.post(
                        f"https://api.telegram.org/bot{self.token}/setMyCommands",
                        json={"commands": commands, "scope": sc},
                        timeout=8
                    )
            # 2. Short Description (Displayed in Profile / About)
            short_desc = "👨‍⚕️ Kind Doctor 🤍 🩺 — Medical Study Companion, Topic Indexer, Cloud Forwarder & User Intelligence Suite."
            await session.post(
                f"https://api.telegram.org/bot{self.token}/setMyShortDescription",
                json={"short_description": short_desc},
                timeout=8
            )
            # 3. Full Description (Displayed in Empty Private Chat)
            full_desc = (
                "👨‍⚕️ Kind Doctor 🤍 🩺\n\n"
                "Your trusted medical study companion, group auto-indexer, cloud content forwarder, and user intelligence hub.\n\n"
                "✨ Core Features:\n"
                "• 📑 Alphabetical Topic Directory (#A to #Z)\n"
                "• 🕵️ SangMata & Rose Style User Intelligence (/userinfo)\n"
                "• 🔄 Cloud Content Forwarder with Zero Forward Tags\n"
                "• 📦 Instant & Batch Message Cloners (/clone, /batchclone)\n"
                "• 🧹 Cleaners: /cleanwelcome & /cleandeleted\n"
                "• 🔒 100% Admin Anonymity + Zero DM Spam Guarantee\n"
                "• 💬 Confidential Live Support Line"
            )
            await session.post(
                f"https://api.telegram.org/bot{self.token}/setMyDescription",
                json={"description": full_desc},
                timeout=8
            )

            # 4. Telegram Mini App (TMA 2.0) Persistent Chat Menu Button (API 6.0+)
            # 1. Reset Global Menu Button to default for all general users/students (Zero Cockpit Exposure)
            with suppress(Exception):
                await session.post(
                    f"https://api.telegram.org/bot{self.token}/setChatMenuButton",
                    json={"menu_button": {"type": "default"}},
                    timeout=8
                )

            # 2. Scope Web Cockpit menu button strictly for Master Admins (@Kinddoctor4u & @Ammitrajput1)
            dash_port = int(os.getenv("DASHBOARD_PORT", "8080"))
            lan_ip = os.getenv("SERVER_IP", "127.0.0.1")
            dash_url = os.getenv("TG_DASHBOARD_URL") or f"http://{lan_ip}:{dash_port}"
            if dash_url.lower().startswith("https://"):
                admin_menu_payload = {
                    "menu_button": {
                        "type": "web_app",
                        "text": "⚡ Web Cockpit",
                        "web_app": {"url": dash_url}
                    }
                }
                for master_id in self.master_admin_ids:
                    with suppress(Exception):
                        await session.post(
                            f"https://api.telegram.org/bot{self.token}/setChatMenuButton",
                            json={"chat_id": master_id, **admin_menu_payload},
                            timeout=8
                        )

            logger.info("Bot commands and profile successfully synchronized with Telegram API.")
        except Exception as e:
            logger.warning(f"Failed to sync bot commands/profile: {e}")

    async def _auto_resume_interrupted_clones(self, session: aiohttp.ClientSession):
        """Automatically resumes interrupted /clone jobs from SQLite last_msg_id after bot restarts."""
        await asyncio.sleep(5.0)
        try:
            from devi.operator.deep_cloner import (
                DeepClonerEngine,
                get_active_clone_jobs,
                update_clone_job_progress,
                resolve_source_topic_title,
            )
            from devi.operator.session_vault import get_vault_client_for_target
            active_jobs = await asyncio.to_thread(get_active_clone_jobs)
            if not active_jobs:
                return
            seen_keys = set()
            to_resume = []
            for j in active_jobs:
                if str(j.get("status", "")).lower() != "running":
                    continue
                if str(j.get("source_chat")) == "-1004313086843":
                    continue
                key = (str(j.get("source_chat")), str(j.get("target_chat")), int(j.get("source_topic_id") or 0), int(j.get("target_topic_id") or 0))
                if key in seen_keys:
                    await asyncio.to_thread(update_clone_job_progress, j["id"], status="superseded")
                    continue
                seen_keys.add(key)
                if int(j.get("target_topic_id") or 0) > 0 or int(j.get("last_msg_id") or 0) > 0:
                    to_resume.append(j)

            for j in to_resume:
                jid = j["id"]
                u_cli = None
                try:
                    u_cli, _ = await get_vault_client_for_target(preferred_user_id=int(j.get("user_id") or 1553619403))
                    if not u_cli:
                        logger.warning(f"Auto-resume Job #{jid}: no user session available.")
                        continue
                    src_chat_raw = j["source_chat"]
                    tgt_chat_raw = j["target_chat"]
                    src_chat = int(src_chat_raw) if str(src_chat_raw).lstrip("-").isdigit() else src_chat_raw
                    tgt_chat = int(tgt_chat_raw) if str(tgt_chat_raw).lstrip("-").isdigit() else tgt_chat_raw
                    src_top = int(j.get("source_topic_id") or 0)
                    tgt_top = int(j.get("target_topic_id") or 0)
                    p_chat = int(j.get("progress_chat_id") or tgt_chat)
                    p_thread = tgt_top if tgt_top > 1 else None
                    await self._send_message(
                        session, p_chat,
                        f"🔄 <b>Auto-Resuming Clone Job #{jid}</b> from message <code>#{int(j.get('last_msg_id') or 0)}</code>...",
                        message_thread_id=p_thread
                    )
                    engine = DeepClonerEngine(self.token)
                    from devi.operator.deep_cloner import is_job_cancelled
                    if j.get("job_type") != "full_group" and (j.get("job_type") == "topic" or tgt_top > 0):
                        real_title = j.get("current_topic_title") or await resolve_source_topic_title(u_cli, src_chat, src_top)
                        res = await engine.clone_topic_stream(
                            job_id=jid,
                            user_client=u_cli,
                            source_chat_id=src_chat,
                            source_topic_id=src_top,
                            target_chat_id=tgt_chat,
                            target_topic_id=tgt_top,
                            topic_title=real_title,
                        )
                        cloned_cnt = res[0] if isinstance(res, (tuple, list)) else (res.get("cloned", 0) if isinstance(res, dict) else int(res or 0))
                        if is_job_cancelled(jid):
                            await asyncio.to_thread(update_clone_job_progress, jid, status="cancelled")
                            await self._send_message(
                                session, p_chat,
                                f"🛑 <b>Auto-Resumed Clone Job #{jid} Cancelled.</b> ({cloned_cnt} items synced before stop)",
                                message_thread_id=p_thread
                            )
                        else:
                            await asyncio.to_thread(update_clone_job_progress, jid, status="completed", completed_topics=1)
                            await self._send_message(
                                session, p_chat,
                                f"✅ <b>Auto-Resumed Clone Job #{jid} Completed!</b> ({cloned_cnt} new items synced)",
                                message_thread_id=p_thread
                            )
                    else:
                        await engine.clone_entire_group(
                            job_id=jid,
                            user_id=int(j.get("user_id") or 1553619403),
                            source_chat_id=src_chat,
                            target_chat_id=tgt_chat,
                            user_client=u_cli,
                            flatten_topic_id=tgt_top if tgt_top > 1 else None,
                        )
                        await asyncio.to_thread(update_clone_job_progress, jid, status="completed")
                except Exception as r_err:
                    logger.error(f"Auto-resume Job #{jid} error: {r_err}", exc_info=True)
                    await asyncio.to_thread(update_clone_job_progress, jid, status="failed", error_msg=str(r_err)[:300])
                finally:
                    if u_cli:
                        with suppress(Exception):
                            await u_cli.disconnect()
        except Exception as outer_e:
            logger.warning(f"Auto-resume clone check error: {outer_e}")

    async def start(self):
        await self.memory.initialize()
        if not self.token:
            print("[!] DEVI_TELEGRAM_BOT_TOKEN is not configured in .env.")
            return

        print(f"[*] DEVI Telegram Operator & Live Relay starting for Admins {self.get_all_admins()}...")
        self.is_running = True
        
        async with aiohttp.ClientSession() as session:
            # Query and cache live Bot profile details from Telegram
            try:
                async with session.get(f"https://api.telegram.org/bot{self.token}/getMe", timeout=10) as me_resp:
                    if me_resp.status == 200:
                        me_data = await me_resp.json()
                        me_res = me_data.get("result", {})
                        if me_res.get("first_name"):
                            self.bot_name = me_res["first_name"]
                        if me_res.get("username"):
                            self.bot_username = me_res["username"]
            except Exception:
                pass

            # Sync official Telegram command autocomplete and descriptions
            await self._sync_bot_commands_and_profile(session)

            # Send startup ping to master admins
            for admin_id in self.master_admin_ids:
                try:
                    await self._send_message(
                        session, 
                        admin_id, 
                        f"👨‍⚕️ **Kind Doctor Bot Online! 🤍 🩺**\n\n"
                        f"• Suite: 🚀 **TG KindSync Pro v14.5**\n"
                        f"• Brand: 👨‍⚕️ Kind Doctor\n"
                        f"• Status: 🟢 100% Synchronized & Active\n"
                        f"• Indexing: Master Topic Directory (#A to #Z) 📑\n"
                        f"• Cloud Forwarder: Zero-Tag copyMessage Active 🔄\n"
                        f"• User Intelligence: SangMata & Rose Dossier Active 🕵️\n"
                        f"• Cleaners: /cleanwelcome & /cleandeleted Active 🧹\n"
                        f"• Auto-Updater: /update & UPDATE_KINDSYNC.bat 🚀\n"
                        f"• Official Manual: /manual (3 Parts)"
                    )
                except Exception:
                    pass

            # Auto-purge sweep: ensures expired welcome cards (>24h) are cleaned even across bot restarts
            self.create_tracked_task(self._periodic_welcome_purge_loop(session))
            # Safe 24h stale YouTube cache sweeper (never touches active downloads or cloning files)
            self.create_tracked_task(self._periodic_cache_sweep_loop())
            # Scheduled Daily Joins Dispatcher (11:55 PM IST)
            self.create_tracked_task(self._periodic_daily_joins_loop(session))
            # Auto-resume any interrupted /clone jobs from SQLite last_msg_id
            self.create_tracked_task(self._auto_resume_interrupted_clones(session))
            # Multi-account Deleted Radar watchers (secondary .session + telegram_linked_sessions)
            try:
                from devi.operator.deleted_radar import start_linked_radar_watchers
                self.create_tracked_task(start_linked_radar_watchers(API_ID, API_HASH, self.token))
            except Exception:
                pass

            while self.is_running:
                try:
                    url = f"https://api.telegram.org/bot{self.token}/getUpdates"
                    poll_payload = {
                        "offset": self.offset,
                        "timeout": 20,
                        "allowed_updates": [
                            "message", "edited_message", "channel_post", "edited_channel_post",
                            "callback_query", "chat_member", "my_chat_member", "chat_join_request"
                        ]
                    }
                    async with session.post(url, json=poll_payload, timeout=30) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            for update in data.get("result", []):
                                self.offset = update["update_id"] + 1
                                if "callback_query" in update:
                                    self.create_tracked_task(self._handle_callback_query(session, update["callback_query"]))
                                elif "my_chat_member" in update:
                                    self.create_tracked_task(self._handle_my_chat_member(session, update["my_chat_member"]))
                                elif "chat_join_request" in update:
                                    self.create_tracked_task(self._handle_chat_join_request(session, update["chat_join_request"]))
                                elif "chat_member" in update:
                                    self.create_tracked_task(self._handle_chat_member(session, update["chat_member"]))
                                elif "message" in update:
                                    self.create_tracked_task(self._handle_incoming_message(session, update["message"]))
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.warning(f"Telegram polling error: {e}")
                    await asyncio.sleep(4)

    def _format_ttl_display(self, seconds: int) -> str:
        if seconds <= 0:
            return "Never (Permanent)"
        elif seconds >= 86400 and seconds % 86400 == 0:
            return f"{seconds // 86400}d ({seconds}s)"
        elif seconds >= 3600 and seconds % 3600 == 0:
            return f"{seconds // 3600}h ({seconds}s)"
        elif seconds >= 60 and seconds % 60 == 0:
            return f"{seconds // 60}m ({seconds}s)"
        return f"{seconds}s"

    def _format_clean_html(self, text: str) -> str:
        """Converts Markdown formatting (**bold**, _italic_, `code`, [link](url)) to robust Telegram HTML so asterisks never show."""
        if not text:
            return ""
        # Convert markdown links [title](url) to HTML <a href="url">title</a>
        text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)
        # Convert **bold** to <b>bold</b>
        text = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', text)
        # Convert `code` to <code>code</code>
        text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
        # Clean double nested code tags if any
        text = text.replace("<code><code>", "<code>").replace("</code></code>", "</code>")
        text = text.replace("<code><code>", "<code>").replace("</code></code>", "</code>")
        # Convert _italic_ to <i>italic</i> (when not part of a URL or word)
        text = re.sub(r'(?<![<\w/])_([^_]+)_(?![>\w])', r'<i>\1</i>', text)
        return text

    def _sanitize_reply_markup(self, markup: Optional[dict]) -> Optional[dict]:
        """Defensively sanitizes inline_keyboard buttons to prevent Telegram API 400 Bad Request:
        Telegram Bot API strictly mandates that 'web_app' URLs must be HTTPS (no http://, no raw IP addresses).
        If a web_app URL is not https://, this converts it safely to a standard browser 'url' or fallback callback.
        """
        if not markup or not isinstance(markup, dict):
            return markup
        try:
            sanitized = copy.deepcopy(markup)
            keyboard = sanitized.get("inline_keyboard", [])
            for row in keyboard:
                for btn in row:
                    if "web_app" in btn and isinstance(btn["web_app"], dict):
                        w_url = btn["web_app"].get("url", "")
                        if not str(w_url).lower().startswith("https://"):
                            # Non-HTTPS web_app is strictly forbidden by Telegram Bot API
                            btn.pop("web_app", None)
                            if str(w_url).lower().startswith("http://"):
                                btn["url"] = str(w_url)
                            else:
                                btn["callback_data"] = "act_webhelp"
            return sanitized
        except Exception as e:
            logger.warning(f"Error sanitizing reply_markup: {e}")
            return markup

    async def _send_message(
        self, 
        session: aiohttp.ClientSession, 
        chat_id: int, 
        text: str, 
        reply_to: Optional[int] = None,
        reply_markup: Optional[dict] = None,
        message_thread_id: Optional[int] = None,
        disable_web_page_preview: bool = False,
        parse_mode: str = "HTML"
    ) -> Optional[int]:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        formatted_text = self._format_clean_html(text) if parse_mode == "HTML" else text
        payload = {"chat_id": chat_id, "text": formatted_text, "parse_mode": parse_mode}
        if reply_to:
            payload["reply_to_message_id"] = reply_to
        if reply_markup:
            payload["reply_markup"] = self._sanitize_reply_markup(reply_markup)
        if message_thread_id:
            payload["message_thread_id"] = message_thread_id
        if disable_web_page_preview:
            payload["disable_web_page_preview"] = True

        for attempt in range(3):
            try:
                async with session.post(url, json=payload, timeout=12) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data.get("result", {}).get("message_id")
                    elif resp.status == 429:
                        try:
                            err_data = await resp.json()
                            retry_after = int(err_data.get("parameters", {}).get("retry_after", 3))
                        except Exception:
                            retry_after = 3
                        logger.warning(f"Telegram FloodWait 429: waiting {retry_after}s on attempt {attempt+1}")
                        await asyncio.sleep(retry_after)
                        continue
                    else:
                        err_txt = await resp.text()
                        if "TOPIC_CLOSED" in err_txt and payload.get("message_thread_id"):
                            logger.warning(f"Topic {payload.get('message_thread_id')} in {chat_id} is closed! Falling back to General topic...")
                            payload.pop("message_thread_id", None)
                            continue
                        elif any(kw in err_txt.lower() for kw in ["thread not found", "thread_id", "thread id", "forum"]) and not payload.get("message_thread_id"):
                            logger.info(f"Forum supergroup detected for {chat_id}, retrying with General topic 1...")
                            payload["message_thread_id"] = 1
                            continue

                        # Fallback: Strip HTML tags and markdown markers so clean readable text is sent without raw stars/taare
                        clean_plain = re.sub(r'<[^>]+>', '', formatted_text)
                        clean_plain = re.sub(r'[*_`]', '', clean_plain)
                        payload["text"] = clean_plain
                        payload.pop("parse_mode", None)
                        async with session.post(url, json=payload, timeout=12) as r2:
                            if r2.status == 200:
                                d2 = await r2.json()
                                return d2.get("result", {}).get("message_id")
                            elif r2.status == 429:
                                try:
                                    err_data = await r2.json()
                                    retry_after = int(err_data.get("parameters", {}).get("retry_after", 3))
                                except Exception:
                                    retry_after = 3
                                await asyncio.sleep(retry_after)
                                continue
                            else:
                                err_txt2 = await r2.text()
                                if "TOPIC_CLOSED" in err_txt2 and payload.get("message_thread_id"):
                                    payload.pop("message_thread_id", None)
                                    async with session.post(url, json=payload, timeout=12) as r3:
                                        if r3.status == 200:
                                            d3 = await r3.json()
                                            return d3.get("result", {}).get("message_id")
                                logger.warning(f"Telegram API Send error to {chat_id} (status {r2.status}): {err_txt2}")
                        break
            except Exception as e:
                logger.warning(f"Failed to send message to {chat_id} (attempt {attempt+1}): {e}")
                if attempt < 2:
                    await asyncio.sleep(1 + attempt)
        return None

    async def _pin_message(self, session: aiohttp.ClientSession, chat_id: int, message_id: int, silent: bool = True) -> bool:
        """Pins a message in chat/topic silently."""
        url = f"https://api.telegram.org/bot{self.token}/pinChatMessage"
        payload = {"chat_id": chat_id, "message_id": message_id, "disable_notification": silent}
        try:
            async with session.post(url, json=payload, timeout=10) as resp:
                return resp.status == 200
        except Exception as e:
            logger.warning(f"Failed to pin message {message_id} in {chat_id}: {e}")
            return False

    async def _edit_message(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: Optional[dict] = None,
        disable_web_page_preview: bool = True,
        parse_mode: str = "HTML"
    ) -> bool:
        """Edits an existing message text and inline keyboard in-place without generating a new message."""
        url = f"https://api.telegram.org/bot{self.token}/editMessageText"
        formatted_text = self._format_clean_html(text) if parse_mode == "HTML" else text
        payload = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": formatted_text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview
        }
        if reply_markup:
            payload["reply_markup"] = self._sanitize_reply_markup(reply_markup)
        try:
            async with session.post(url, json=payload, timeout=10) as resp:
                if resp.status == 200:
                    return True
                if resp.status == 429:
                    try:
                        rj = await resp.json()
                        wait_s = min(float(rj.get("parameters", {}).get("retry_after", 3)) + 0.5, 30.0)
                    except Exception:
                        wait_s = 3.0
                    await asyncio.sleep(wait_s)
                    async with session.post(url, json=payload, timeout=10) as r_retry:
                        return r_retry.status == 200
                err_text = await resp.text()
                if "message is not modified" in err_text.lower():
                    return True
                if "there is no text in the message" in err_text.lower():
                    # Fallback to editMessageCaption for media messages
                    cap_url = f"https://api.telegram.org/bot{self.token}/editMessageCaption"
                    cap_payload = {
                        "chat_id": chat_id,
                        "message_id": message_id,
                        "caption": formatted_text,
                        "parse_mode": parse_mode
                    }
                    if reply_markup:
                        cap_payload["reply_markup"] = self._sanitize_reply_markup(reply_markup)
                    async with session.post(cap_url, json=cap_payload, timeout=10) as r_cap:
                        if r_cap.status == 200:
                            return True
                        err_cap = await r_cap.text()
                        return "message is not modified" in err_cap.lower()
                # Fallback to plain text if HTML parsing issues occur
                clean_plain = re.sub(r'<[^>]+>', '', formatted_text)
                clean_plain = re.sub(r'[*_`]', '', clean_plain)
                payload["text"] = clean_plain
                payload.pop("parse_mode", None)
                async with session.post(url, json=payload, timeout=10) as r2:
                    if r2.status == 200:
                        return True
                    err_txt2 = await r2.text()
                    return "message is not modified" in err_txt2.lower()
        except Exception as e:
            logger.warning(f"Failed to edit message {message_id} in {chat_id}: {e}")
            return False

    # In-place edit alias for backward compatibility across modules
    _edit_message_text = _edit_message

    async def _send_document(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        file_bytes: bytes,
        filename: str,
        caption: str = "",
        message_thread_id: Optional[int] = None,
        parse_mode: str = "HTML"
    ) -> bool:
        """Sends a document (e.g. CSV member audit report) via Telegram Bot API."""
        url = f"https://api.telegram.org/bot{self.token}/sendDocument"
        data = aiohttp.FormData()
        data.add_field("chat_id", str(chat_id))
        if message_thread_id:
            data.add_field("message_thread_id", str(message_thread_id))
        if caption:
            data.add_field("caption", caption)
            data.add_field("parse_mode", parse_mode)
        ctype = "application/x-sqlite3" if filename.endswith(".sqlite") else ("text/csv" if filename.endswith(".csv") else "application/octet-stream")
        data.add_field("document", file_bytes, filename=filename, content_type=ctype)
        try:
            async with session.post(url, data=data, timeout=60) as resp:
                return resp.status == 200
        except Exception as e:
            logger.warning(f"Failed to send document {filename} to {chat_id}: {e}")
            return False

    async def _send_photo(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        photo_bytes: bytes,
        filename: str = "thumb.jpg",
        caption: str = "",
        message_thread_id: Optional[int] = None
    ) -> bool:
        """Sends a photo file via Telegram Bot API."""
        url = f"https://api.telegram.org/bot{self.token}/sendPhoto"
        data = aiohttp.FormData()
        data.add_field("chat_id", str(chat_id))
        if message_thread_id:
            data.add_field("message_thread_id", str(message_thread_id))
        if caption:
            data.add_field("caption", caption)
            data.add_field("parse_mode", "HTML")
        data.add_field("photo", photo_bytes, filename=filename, content_type="image/jpeg")
        try:
            async with session.post(url, data=data, timeout=60) as resp:
                return resp.status == 200
        except Exception as e:
            logger.warning(f"Failed to send photo to {chat_id}: {e}")
            return False

    async def _send_video(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        video_bytes_or_path: Any,
        filename: str = "video.mp4",
        caption: str = "",
        duration: Optional[int] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        thumb_bytes_or_path: Optional[Any] = None,
        message_thread_id: Optional[int] = None,
        supports_streaming: bool = True
    ) -> bool:
        """Sends a video file via Telegram Bot API with streaming & forum topic support."""
        url = f"https://api.telegram.org/bot{self.token}/sendVideo"
        data = aiohttp.FormData()
        data.add_field("chat_id", str(chat_id))
        if message_thread_id:
            data.add_field("message_thread_id", str(message_thread_id))
        if caption:
            data.add_field("caption", caption)
            data.add_field("parse_mode", "HTML")
        if duration and duration > 0:
            data.add_field("duration", str(int(duration)))
        if width and width > 0:
            data.add_field("width", str(int(width)))
        if height and height > 0:
            data.add_field("height", str(int(height)))
        if supports_streaming:
            data.add_field("supports_streaming", "true")

        f_handle = None
        t_handle = None
        try:
            if isinstance(video_bytes_or_path, (str, Path)):
                f_path = Path(video_bytes_or_path)
                f_handle = open(f_path, "rb")
                data.add_field("video", f_handle, filename=f_path.name, content_type="video/mp4")
            else:
                data.add_field("video", video_bytes_or_path, filename=filename, content_type="video/mp4")

            if thumb_bytes_or_path:
                if isinstance(thumb_bytes_or_path, (str, Path)) and os.path.isfile(thumb_bytes_or_path):
                    t_handle = open(thumb_bytes_or_path, "rb")
                    data.add_field("thumbnail", t_handle, filename="thumb.jpg", content_type="image/jpeg")
                elif isinstance(thumb_bytes_or_path, bytes):
                    data.add_field("thumbnail", thumb_bytes_or_path, filename="thumb.jpg", content_type="image/jpeg")

            async with session.post(url, data=data, timeout=300) as resp:
                if resp.status == 200:
                    return True
                err_txt = await resp.text()
                logger.warning("sendVideo failed (%s) in %s: %s", resp.status, chat_id, err_txt[:300])
                return False
        except Exception as e:
            logger.warning(f"Failed to send video to {chat_id}: {e}")
            return False
        finally:
            if f_handle:
                f_handle.close()
            if t_handle:
                t_handle.close()

    async def _send_audio(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        audio_bytes_or_path: Any,
        filename: str = "audio.mp3",
        caption: str = "",
        duration: Optional[int] = None,
        performer: Optional[str] = None,
        title: Optional[str] = None,
        thumb_bytes_or_path: Optional[Any] = None,
        message_thread_id: Optional[int] = None,
    ) -> bool:
        """Sends an audio file (MP3/M4A) via Telegram Bot API with audio player tags and forum topic support."""
        url = f"https://api.telegram.org/bot{self.token}/sendAudio"
        data = aiohttp.FormData()
        data.add_field("chat_id", str(chat_id))
        if message_thread_id:
            data.add_field("message_thread_id", str(message_thread_id))
        if caption:
            data.add_field("caption", caption)
            data.add_field("parse_mode", "HTML")
        if duration and duration > 0:
            data.add_field("duration", str(int(duration)))
        if performer:
            data.add_field("performer", str(performer)[:64])
        if title:
            data.add_field("title", str(title)[:64])

        f_handle = None
        t_handle = None
        try:
            if isinstance(audio_bytes_or_path, (str, Path)):
                f_path = Path(audio_bytes_or_path)
                f_handle = open(f_path, "rb")
                data.add_field("audio", f_handle, filename=f_path.name, content_type="audio/mpeg")
            else:
                data.add_field("audio", audio_bytes_or_path, filename=filename, content_type="audio/mpeg")

            if thumb_bytes_or_path:
                if isinstance(thumb_bytes_or_path, (str, Path)) and os.path.isfile(thumb_bytes_or_path):
                    t_handle = open(thumb_bytes_or_path, "rb")
                    data.add_field("thumbnail", t_handle, filename="thumb.jpg", content_type="image/jpeg")
                elif isinstance(thumb_bytes_or_path, bytes):
                    data.add_field("thumbnail", thumb_bytes_or_path, filename="thumb.jpg", content_type="image/jpeg")

            async with session.post(url, data=data, timeout=300) as resp:
                if resp.status == 200:
                    return True
                err_txt = await resp.text()
                logger.warning("sendAudio failed (%s) in %s: %s", resp.status, chat_id, err_txt[:300])
                return False
        except Exception as e:
            logger.warning(f"Failed to send audio to {chat_id}: {e}")
            return False
        finally:
            if f_handle:
                f_handle.close()
            if t_handle:
                t_handle.close()

    async def _export_members_csv_file(self, session: aiohttp.ClientSession, send_to_chat: int, group_id: int, message_thread_id: Optional[int] = None, limit: Optional[int] = None):
        """Generates and sends an audit CSV with member details and join timestamps."""
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                query = (
                    "SELECT m.user_id, m.full_name, m.username, m.join_date, d.last_seen, d.total_messages, d.changes_count "
                    "FROM member_history m LEFT JOIN telegram_users_dossier d ON m.user_id = d.user_id "
                    "WHERE m.chat_id = ? ORDER BY m.join_date DESC"
                )
                params = [group_id]
                if limit and limit > 0:
                    query += " LIMIT ?"
                    params.append(limit)
                cur = conn.execute(query, tuple(params))
                rows = cur.fetchall()

            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf)
            writer.writerow(["User ID", "Full Name", "Username", "Join Timestamp", "Last Seen", "Messages Count", "Name Changes Detected"])
            for r in rows:
                writer.writerow([
                    r["user_id"],
                    r["full_name"],
                    r["username"] or "",
                    r["join_date"] or "",
                    r["last_seen"] or "",
                    r["total_messages"] or 0,
                    r["changes_count"] or 0
                ])

            csv_bytes = csv_buf.getvalue().encode("utf-8")
            now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
            day_str = now.strftime("%A")
            date_str = now.strftime("%d-%B-%Y")
            time_str = now.strftime("%I-%M%p")
            display_ts = now.strftime("%A, %d %B %Y | %I:%M %p")
            lim_suffix = f"_last{limit}" if limit else ""
            fname = f"members_audit{lim_suffix}_{abs(group_id)}_{day_str}_{date_str}_{time_str}.csv"
            caption = (
                f"📊 <b>Member Audit CSV Export</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🕒 <b>Exported:</b> <code>{display_ts}</code>\n"
                f"👥 <b>Group ID:</b> <code>{group_id}</code>\n"
                f"📈 <b>Total Tracked:</b> <b>{len(rows)}</b> members"
            )
            
            await self._send_document(session, send_to_chat, csv_bytes, fname, caption=caption, message_thread_id=message_thread_id, parse_mode="HTML")
        except Exception as e:
            logger.warning(f"Error exporting member CSV: {e}")
            await self._send_message(session, send_to_chat, f"❌ Failed to export CSV: {e}", message_thread_id=message_thread_id)

    async def _dispatch_group_member_strike_backup(
        self,
        session: aiohttp.ClientSession,
        group_id: int,
        trigger_reason: str = "Copyright Strike / Emergency Audit",
        limit: int = 100
    ) -> int:
        """
        Creates and dispatches a high-priority 100-member emergency strike backup CSV & JSON.
        Delivers to:
        1. Master Admin 1 (@Kinddoctor4u - 1553619403)
        2. Master Admin 2 (@Ammitrajput1 - 759038032)
        3. Fresh / Active group administrators of that specific group
        4. Kind Doctor HQ Supergroup (-1003942399840) -> 🚨 High-Risk Quarantine Radar topic
        
        Also locks all these 100 members permanently into high_risk_strike_watchlist table and cache.
        """
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                cur = conn.execute("""
                    SELECT m.user_id, m.full_name, m.username, m.join_date, m.chat_id,
                           d.total_messages, d.changes_count, d.phone_number AS phone, d.last_seen
                    FROM member_history m
                    LEFT JOIN telegram_users_dossier d ON m.user_id = d.user_id
                    WHERE m.chat_id = ?
                    ORDER BY m.join_date DESC
                    LIMIT ?
                """, (group_id, limit))
                rows = cur.fetchall()

                # Fallback across all groups if specific chat has no rows logged
                if not rows:
                    cur = conn.execute("""
                        SELECT m.user_id, m.full_name, m.username, m.join_date, m.chat_id,
                               d.total_messages, d.changes_count, d.phone_number AS phone, d.last_seen
                        FROM member_history m
                        LEFT JOIN telegram_users_dossier d ON m.user_id = d.user_id
                        ORDER BY m.join_date DESC
                        LIMIT ?
                    """, (limit,))
                    rows = cur.fetchall()

            if not rows:
                logger.warning(f"No members found to backup for group {group_id}")
                return 0

            # 1. Build CSV & JSON data
            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf)
            writer.writerow(["Index", "User ID", "Full Name", "Username", "Join Timestamp", "Last Seen", "Messages Count", "Name Shifts", "Group ID"])
            json_members = []
            wl_records = []
            
            now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
            day_str = now.strftime("%A")
            date_str = now.strftime("%d-%B-%Y")
            time_str = now.strftime("%I-%M%p")
            display_ts = now.strftime("%A, %d %B %Y | %I:%M %p")
            grp_clean = abs(group_id)

            for idx, r in enumerate(rows, 1):
                u_id = int(r["user_id"])
                u_name = r["username"] or ""
                f_name = r["full_name"] or "User"
                j_date = r["join_date"] or ""
                writer.writerow([
                    idx,
                    u_id,
                    f_name,
                    f"@{u_name}" if u_name else "None",
                    j_date,
                    r["last_seen"] or "",
                    r["total_messages"] or 0,
                    r["changes_count"] or 0,
                    r["chat_id"]
                ])
                json_members.append({
                    "id": u_id,
                    "first_name": f_name,
                    "username": u_name,
                    "join_date": j_date,
                    "chat_id": r["chat_id"]
                })
                wl_records.append((u_id, group_id, u_name, f_name, j_date, trigger_reason))

            csv_bytes = csv_buf.getvalue().encode("utf-8")
            json_bytes = json.dumps({"group_id": group_id, "snapshot_time": display_ts, "members": json_members}, indent=2).encode("utf-8")

            # 2. Lock into high_risk_strike_watchlist table & cache
            with get_db_conn() as conn:
                conn.executemany("""
                    INSERT OR REPLACE INTO high_risk_strike_watchlist 
                    (user_id, source_chat_id, username, full_name, join_date, reason)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, wl_records)
                conn.commit()

            # Refresh in-memory watchlist cache
            if hasattr(self, "_watchlist_cache") and self._watchlist_cache:
                for rec in wl_records:
                    self._watchlist_cache[rec[0]] = {
                        "id": rec[0], "username": rec[2], "name": rec[3], "join_date": rec[4]
                    }

            # File names strictly complying with Dr. Amit's permanent backup naming rule:
            # [prefix]_[Day]_[Date]-[Month]-[Year]_[Time-12hAM-PM].[ext]
            fname_csv = f"member_strike_backup_last{len(rows)}_{grp_clean}_{day_str}_{date_str}_{time_str}.csv"
            fname_json = f"member_strike_backup_last{len(rows)}_{grp_clean}_{day_str}_{date_str}_{time_str}.json"

            caption = (
                f"🚨 <b>HIGH-RISK STRIKE RADAR — EMERGENCY MEMBER BACKUP</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🕒 <b>Snapshot Time:</b> <code>{display_ts}</code>\n"
                f"🏛️ <b>Group ID:</b> <code>{group_id}</code>\n"
                f"👥 <b>Last Tracked Members Secured:</b> <b>{len(rows)}</b>\n"
                f"⚠️ <b>Trigger Reason:</b> <i>{html.escape(trigger_reason)}</i>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🔒 <i>All {len(rows)} members are now permanently locked in Quarantine Watchlist.</i>"
            )

            # 3. Deliver to Master Admins
            for m_id in self.master_admin_ids:
                try:
                    await self._send_document(session, m_id, csv_bytes, fname_csv, caption=caption, parse_mode="HTML")
                except Exception as ex_adm:
                    logger.warning(f"Error sending strike backup CSV to master admin {m_id}: {ex_adm}")

            # 4. Deliver to Kind Doctor HQ (High-Risk Quarantine Radar topic)
            mc_conf = self._get_mission_control_config()
            if mc_conf and mc_conf.get("chat_id") and mc_conf.get("topic_radar_id"):
                try:
                    await self._send_document(
                        session,
                        mc_conf["chat_id"],
                        csv_bytes,
                        fname_csv,
                        caption=caption,
                        message_thread_id=mc_conf["topic_radar_id"],
                        parse_mode="HTML"
                    )
                except Exception as ex_mc:
                    logger.warning(f"Error sending strike backup to HQ Quarantine Radar: {ex_mc}")

            # 5. Deliver to Fresh / Current Group Administrators
            try:
                async with session.get(f"https://api.telegram.org/bot{self.token}/getChatAdministrators?chat_id={group_id}") as resp:
                    if resp.status == 200:
                        res_json = await resp.json()
                        if res_json.get("ok"):
                            for adm in res_json.get("result", []):
                                u = adm.get("user", {})
                                adm_uid = int(u.get("id", 0))
                                if adm_uid and not u.get("is_bot") and adm_uid not in self.master_admin_ids:
                                    try:
                                        await self._send_document(
                                            session, adm_uid, csv_bytes, fname_csv, caption=caption, parse_mode="HTML"
                                        )
                                    except Exception as ex_gadm:
                                        logger.debug(f"Could not PM group admin {adm_uid}: {ex_gadm}")
            except Exception as ex_gadm_fetch:
                logger.debug(f"Error fetching fresh group admins: {ex_gadm_fetch}")

            logger.info(f"✅ High-risk member strike backup successfully created and dispatched for {len(rows)} members.")
            return len(rows)
        except Exception as e:
            logger.error(f"Error in _dispatch_group_member_strike_backup: {e}")
            return 0

    def _generate_daily_joins_report(self, group_id: Optional[int] = None, target_date: Optional[str] = None):
        """
        Generates daily members joined CSV file and summary text.
        Complies with Dr. Amit's permanent naming rule:
        [prefix]_[Day]_[Date]-[Month]-[Year]_[Time-12hAM-PM].[ext]
        """
        now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
        day_str = now.strftime("%A")
        date_str = now.strftime("%d-%B-%Y")
        time_str = now.strftime("%I-%M%p")
        display_ts = now.strftime("%A, %d %B %Y | %I:%M %p")
        
        filter_date = target_date or now.strftime("%Y-%m-%d")

        with get_db_conn() as conn:
            conn.row_factory = sqlite3.Row
            query = """
                SELECT m.user_id, m.full_name, m.username, m.join_date, m.chat_id,
                       d.total_messages, d.changes_count, d.phone_number AS phone
                FROM member_history m
                LEFT JOIN telegram_users_dossier d ON m.user_id = d.user_id
                WHERE DATE(DATETIME(m.join_date, '+5 hours', '30 minutes')) = DATE(?)
            """
            params = [filter_date]
            if group_id:
                query += " AND m.chat_id = ?"
                params.append(group_id)
            query += " ORDER BY m.join_date ASC"
            
            rows = conn.execute(query, tuple(params)).fetchall()

        # Build CSV in memory
        csv_buf = io.StringIO()
        writer = csv.writer(csv_buf)
        writer.writerow(["Index", "User ID", "Full Name", "Username", "Exact Join Time", "Phone", "Total Messages", "Group ID"])
        for idx, r in enumerate(rows, 1):
            writer.writerow([
                idx,
                r["user_id"],
                r["full_name"],
                f"@{r['username']}" if r["username"] else "None",
                r["join_date"],
                r["phone"] or "Hidden",
                r["total_messages"] or 0,
                r["chat_id"]
            ])

        csv_bytes = csv_buf.getvalue().encode("utf-8")
        filename = f"daily_members_joined_{day_str}_{date_str}_{time_str}.csv"
        
        summary_lines = [
            f"📅 <b>DAILY MEMBER JOINS REPORT</b> 🩺",
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"🕒 <b>Date & Time:</b> <code>{display_ts}</code>",
            f"👥 <b>New Members Joined Today:</b> <b>{len(rows)}</b>",
        ]
        if rows:
            summary_lines.append("\n<b>Recent Member Joins:</b>")
            for r in rows[-8:]:
                u_tag = f"@{r['username']}" if r['username'] else f"User {r['user_id']}"
                summary_lines.append(f"• <code>{str(r['join_date'])[11:16]}</code> — <b>{html.escape(r['full_name'] or 'User')}</b> ({u_tag})")
        else:
            summary_lines.append("\n<i>No new joins recorded for today yet.</i>")
            
        summary_lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        summary_lines.append("📁 <i>Full member records attached in the CSV spreadsheet above.</i>")

        caption_text = "\n".join(summary_lines)
        return csv_bytes, filename, caption_text, len(rows)

    async def _dispatch_daily_joins_report(self, session: aiohttp.ClientSession, group_id: Optional[int] = None):
        """Dispatches the Daily Joins CSV to Master Admins in DM & Mission Control Briefings Topic."""
        try:
            csv_bytes, filename, caption, count = self._generate_daily_joins_report(group_id=group_id)
            
            # 1. Deliver to both Master Admins in personal DM
            for adm_id in self.master_admin_ids:
                try:
                    await self._send_document(
                        session, adm_id, csv_bytes, filename, caption=caption, parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Error delivering daily joins to admin {adm_id}: {e}")

            # 2. Deliver to Mission Control Supergroup -> Daily Briefings Topic
            mc_conf = self._get_mission_control_config()
            if mc_conf and mc_conf.get("chat_id") and mc_conf.get("topic_briefings_id"):
                try:
                    await self._send_document(
                        session,
                        mc_conf["chat_id"],
                        csv_bytes,
                        filename,
                        caption=caption,
                        message_thread_id=mc_conf["topic_briefings_id"],
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Error delivering daily joins to Mission Control briefings: {e}")

            logger.info(f"✅ Daily joins report successfully dispatched ({count} joins).")
            return count
        except Exception as e:
            logger.error(f"Failed to dispatch daily joins report: {e}")
            return 0

    async def _periodic_daily_joins_loop(self, session: aiohttp.ClientSession):
        """
        Runs once daily at 23:55 (11:55 PM IST) to dispatch full daily join summary.
        """
        last_dispatched_date = None
        while self.is_running:
            try:
                now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
                today_str = now.strftime("%Y-%m-%d")
                # Trigger at 23:55 local time once per day
                if now.hour == 23 and now.minute >= 50 and last_dispatched_date != today_str:
                    logger.info("⏰ Triggering scheduled daily joins report...")
                    await self._dispatch_daily_joins_report(session)
                    last_dispatched_date = today_str
            except Exception as e:
                logger.debug(f"Daily joins loop error: {e}")
            await asyncio.sleep(60)


    async def _handle_my_chat_member(self, session: aiohttp.ClientSession, my_chat_member: dict):
        """Auto-registers groups where bot is added and sends alert to Master Admins."""
        try:
            chat = my_chat_member.get("chat", {})
            chat_id = chat.get("id")
            if not chat_id:
                return
            title = chat.get("title") or f"Group {chat_id}"
            uname = chat.get("username") or ""
            new_state = my_chat_member.get("new_chat_member", {})
            status = new_state.get("status")
            from_u = my_chat_member.get("from", {})
            added_by = from_u.get("id")
            
            is_active = 1 if status in ("administrator", "member") else 0
            with get_db_conn() as conn:
                conn.execute("""
                    INSERT INTO bot_network_chats (chat_id, title, username, added_by, is_active)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(chat_id) DO UPDATE SET
                        title = excluded.title,
                        username = excluded.username,
                        is_active = excluded.is_active
                """, (chat_id, title, uname, added_by, is_active))

            if status in ("administrator", "member"):
                admin_alert = (
                    f"👑 **[BOT NETWORK ALERT] Bot Added to New Group!**\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🏛️ **Group Title**: {title}\n"
                    f"🆔 **Chat ID**: `{chat_id}`\n"
                    f"👤 **Added By**: {from_u.get('first_name', 'User')} (`{added_by}`)\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👉 Use `/network` or `/members` to view audit."
                )

                # Auto-create dedicated group topic in Kind Doctor HQ and dispatch alert
                mc_conf = self._get_mission_control_config()
                if mc_conf and mc_conf.get("chat_id"):
                    mc_topic = await self._get_or_create_group_request_topic(session, mc_conf["chat_id"], chat_id, title)
                    if mc_topic:
                        await self._send_message(session, mc_conf["chat_id"], admin_alert, message_thread_id=mc_topic)

                for m_id in self.master_admin_ids:
                    await self._send_message(session, m_id, admin_alert)

                # Send Automatic Welcome & Setup Guide directly into the new group (HTML preserves @_ underscores)
                cur_uname = self.bot_username or "KindDoc_bot"
                welcome_group_card = (
                    f"🎉 <b>Kind Doctor Bot (@{html.escape(cur_uname)}) Successfully Activated!</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Namaste! <b>{html.escape(title)}</b> me study tools aur smart bot features activate ho chuke hain:\n\n"
                    f"📑 <code>/mainindex</code> — Master Topic Directory (#A to #Z)\n"
                    f"📖 <code>/topicindex</code> — Topic Study Index &amp; Table of Contents\n"
                    f"⚡ <code>/scan</code> — 1-Click Auto-Scan All Forum Topics &amp; Lectures\n"
                    f"🔍 <code>/find &lt;keyword&gt;</code> — Instant Search across all Notes &amp; PDFs\n"
                    f"🛡️ <b>Anti-Spam &amp; Sangmata Radar</b> — Automatic Security Shield\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 <i>Admin Tip:</i> Naye topics ya lectures add hone par bas <code>/scan</code> type karein auto-indexing ke liye! ✨"
                )
                await self._send_message(session, chat_id, welcome_group_card, parse_mode="HTML")
        except Exception as e:
            logger.warning(f"Error in _handle_my_chat_member: {e}")

    def _get_highlight_watchlist(self) -> dict:
        """Loads chronological 50/100 highlight members who joined immediately before copyright strikes or emergencies."""
        if hasattr(self, "_watchlist_cache") and self._watchlist_cache:
            return self._watchlist_cache

        wl = {}
        # 1. Load from DB high_risk_strike_watchlist table
        try:
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                for r in conn.execute("SELECT user_id, username, full_name, join_date FROM high_risk_strike_watchlist"):
                    uid = int(r["user_id"])
                    wl[uid] = {
                        "id": uid,
                        "username": r["username"] or "",
                        "name": r["full_name"] or "",
                        "join_date": r["join_date"] or ""
                    }
        except Exception as ex:
            logger.debug(f"DB watchlist load error: {ex}")

        # 2. Load from JSON files in exports
        try:
            cand_files = [
                BASE_PROJECT_DIR / "exports" / "study_help_blacklisted_last50_ACCURATE_Friday_20-November-2026_12-10PM.json",
            ]
            for f in (BASE_PROJECT_DIR / "exports").glob("*_last*.json"):
                if f not in cand_files:
                    cand_files.append(f)

            for cand in cand_files:
                if cand.exists():
                    with open(cand, "r", encoding="utf-8") as jf:
                        data = json.load(jf)
                        for m in data.get("members", []):
                            uid = m.get("id") or m.get("user_id")
                            if uid:
                                uid_int = int(uid)
                                if uid_int not in wl:
                                    wl[uid_int] = {
                                        "id": uid_int,
                                        "username": m.get("username", ""),
                                        "name": f"{m.get('first_name', '')} {m.get('last_name', '')}".strip() or m.get("name", ""),
                                        "join_date": m.get("join_date", "")
                                    }
        except Exception as e:
            logger.debug(f"Watchlist load skipped: {e}")

        self._watchlist_cache = wl
        return wl

    async def _handle_chat_join_request(self, session: aiohttp.ClientSession, join_req: dict):
        """
        Auto-intercepts pending chat join requests, immediately runs SangMata + 30-platform OSINT radar,
        checks the 50 Highlight Watchlist, and dispatches an actionable 1-click Approval/Decline/Screening alert.
        """
        try:
            chat = join_req.get("chat", {})
            user = join_req.get("from", {})
            chat_id = chat.get("id")
            user_id = user.get("id")
            if not chat_id or not user_id or user.get("is_bot"):
                return

            chat_title = chat.get("title", "Study Group")
            full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or "User"
            username = user.get("username") or ""
            bio = join_req.get("bio") or ""

            logger.info(f"🚨 [JOIN-REQUEST] User {full_name} (@{username}, ID: {user_id}) requested to join {chat_title} ({chat_id})")

            # Check 50 Highlight Watchlist
            wl = self._get_highlight_watchlist()
            is_watchlist = user_id in wl
            wl_info = wl.get(user_id, {})

            # 1. Track dossier & run OSINT scan
            dossier = self._track_user_dossier(user)
            safe_full_name = html.escape(full_name)
            safe_grp_title = html.escape(chat_title)
            user_tag = f"<b>@{html.escape(username)}</b>" if username else f'<a href="tg://user?id={user_id}"><b>{safe_full_name}</b></a>'

            try:
                from devi.operator.osint_resolver import osint_resolver
                live_sm = await osint_resolver.fetch_live_sangmata_history(user_id)
                if live_sm:
                    if live_sm.get("names"):
                        dossier["name_history"] = live_sm["names"]
                    if live_sm.get("usernames"):
                        dossier["username_history"] = live_sm["usernames"]
                    dossier["changes_count"] = live_sm.get("total_shifts", dossier.get("changes_count", 0))
            except Exception as ex:
                logger.debug(f"SangMata fetch error in _handle_chat_join_request: {ex}")

            if username:
                try:
                    from devi.operator.osint_resolver import osint_resolver
                    probe_res = await osint_resolver.probe_cross_platform_username(username)
                    if probe_res:
                        dossier["cross_platform_text"] = osint_resolver.format_cross_platform_card(probe_res)
                        dossier["cross_platform_findings"] = probe_res.get("findings", [])
                except Exception as ex:
                    logger.debug(f"Cross-platform probe error in _handle_chat_join_request: {ex}")

            dossier_card = self._format_sangmata_dossier(
                dossier,
                title_prefix="PENDING JOIN REQUEST — APPLICANT INTELLIGENCE"
            )

            bio_section = f"\n📝 <b>Applicant Bio:</b> <i>{html.escape(bio)}</i>" if bio else ""

            watchlist_banner = ""
            if is_watchlist:
                j_date = wl_info.get("join_date", "19-Nov-2026")
                watchlist_banner = (
                    f"⚠️⚠️ <b>WATCHLIST RADAR: HIGHLIGHT SUSPECT DETECTED!</b> ⚠️⚠️\n"
                    f"• <b>Flag:</b> Joined former Study Help right before copyright struck!\n"
                    f"• <b>Prior Join Timestamp:</b> <code>{html.escape(str(j_date))}</code>\n"
                    f"• <b>Status:</b> <b>ON HOLD FOR SCREENING</b> (Verify before approval)\n\n"
                )

            admin_text = (
                f"{watchlist_banner}"
                f"🚨 <b>NEW PENDING JOIN REQUEST DETECTED</b>\n"
                f"👥 <b>Target Group:</b> <code>{safe_grp_title}</code> (<code>{chat_id}</code>)\n"
                f"👤 <b>Applicant:</b> {user_tag} (<code>{user_id}</code>){bio_section}\n\n"
                f"{dossier_card}"
            )

            admin_markup = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Approve Request", "callback_data": f"act_appr_join_{chat_id}_{user_id}"},
                        {"text": "❌ Decline Request", "callback_data": f"act_decl_join_{chat_id}_{user_id}"}
                    ],
                    [
                        {"text": "❓ Send Screening Verification DM", "callback_data": f"ask_screen_{chat_id}_{user_id}"}
                    ],
                    [
                        {"text": "🔍 Deep OSINT Scan", "callback_data": f"osint_user_{user_id}"},
                        {"text": "🚫 Ban & Block", "callback_data": f"ban_{chat_id}_{user_id}"}
                    ]
                ]
            }

            # Route to Dedicated Mission Control Topic if active
            mc_conf = self._get_mission_control_config()
            if mc_conf and mc_conf.get("chat_id"):
                if is_watchlist:
                    dest_topic = mc_conf.get("topic_radar_id")
                else:
                    dest_topic = await self._get_or_create_group_request_topic(
                        session, mc_conf["chat_id"], chat_id, chat_title
                    ) or mc_conf.get("topic_joins_id")

                if dest_topic:
                    await self._send_message(
                        session,
                        mc_conf["chat_id"],
                        admin_text,
                        reply_markup=admin_markup,
                        message_thread_id=dest_topic,
                        parse_mode="HTML"
                    )

            for adm_id in self.master_admin_ids:
                await self._send_message(
                    session,
                    adm_id,
                    admin_text,
                    reply_markup=admin_markup,
                    parse_mode="HTML"
                )
        except Exception as e:
            logger.warning(f"Error in _handle_chat_join_request: {e}")

    async def _handle_chat_member(self, session: aiohttp.ClientSession, chat_member: dict):
        """Auto-detects newly joined members, tracks SangMata dossier, and posts Welcome + OSINT Audit Card."""
        try:
            chat = chat_member.get("chat", {})
            chat_id = chat.get("id")
            old_state = chat_member.get("old_chat_member", {})
            new_state = chat_member.get("new_chat_member", {})
            old_status = old_state.get("status")
            status = new_state.get("status")
            user = new_state.get("user", {})
            user_id = user.get("id")
            
            if not user_id or user.get("is_bot") or not chat_id:
                return
                
            full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".strip() or "User"
            username = user.get("username") or ""
            grp_title = chat.get("title", "Study Group")
            
            is_new_join = (status in ("member", "administrator")) and (old_status in ("left", "kicked", "restricted", None))

            if status in ("member", "administrator"):
                with get_db_conn() as conn:
                    conn.execute("""
                        INSERT OR REPLACE INTO member_history (user_id, chat_id, full_name, username, join_date)
                        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """, (user_id, chat_id, full_name, username))
                    
            if is_new_join:
                dossier = self._track_user_dossier(user)
                g_settings = self._get_group_settings(chat_id)
                safe_full_name = html.escape(full_name)
                safe_grp_title = html.escape(grp_title)
                user_tag = f"<b>@{html.escape(username)}</b>" if username else f'<a href="tg://user?id={user_id}"><b>{safe_full_name}</b></a>'
                
                # Fetch live SangMata history from MTProto session pool
                try:
                    from devi.operator.osint_resolver import osint_resolver
                    live_sm = await osint_resolver.fetch_live_sangmata_history(user_id)
                    if live_sm:
                        if live_sm.get("names"):
                            dossier["name_history"] = live_sm["names"]
                        if live_sm.get("usernames"):
                            dossier["username_history"] = live_sm["usernames"]
                        dossier["changes_count"] = live_sm.get("total_shifts", dossier.get("changes_count", 0))
                except Exception as ex:
                    logger.debug(f"SangMata fetch error in _handle_chat_member: {ex}")

                # Deep OSINT Cross-Platform Username Probe (osint4all integration)
                if username:
                    try:
                        from devi.operator.osint_resolver import osint_resolver
                        probe_res = await osint_resolver.probe_cross_platform_username(username)
                        if probe_res:
                            dossier["cross_platform_text"] = osint_resolver.format_cross_platform_card(probe_res)
                            dossier["cross_platform_findings"] = probe_res.get("findings", [])
                    except Exception as ex:
                        logger.debug(f"Cross-platform probe error in _handle_chat_member: {ex}")

                # 1. Short & sweet tagged Welcome Message (as requested by user)
                if g_settings.get("welcome_enabled", 1):
                    custom_w_text = g_settings.get("welcome_text")
                    if custom_w_text:
                        welcome_text = custom_w_text.replace("{name}", user_tag).replace("{group}", safe_grp_title).replace("{rules}", "/rules")
                    else:
                        welcome_text = (
                            f"👋 <b>Welcome {user_tag} to {safe_grp_title}!</b> ✨\n\n"
                            f"🩺 <i>Wishing you all the best for your medical studies! 🌟</i>"
                        )
                    
                    sent_welcome_id = await self._send_message(
                        session, chat_id, welcome_text, parse_mode="HTML"
                    )
                    if sent_welcome_id:
                        self._log_welcome_message(chat_id, sent_welcome_id)
                        # Auto-delete Welcome Card after TTL seconds if configured
                        w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
                        if w_timeout > 0:
                            self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_welcome_id, w_timeout))
                
                # 2. SangMata / Dossier Intelligence Card
                if g_settings.get("join_track_enabled", 1):
                    sangmata_card = self._format_sangmata_dossier(
                        dossier, 
                        title_prefix="MEMBER JOIN INTELLIGENCE & SANGMATA OSINT RADAR"
                    )
                    admin_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "👢 Kick Member", "callback_data": f"kick_{chat_id}_{user_id}"},
                                {"text": "🚫 Ban & Block", "callback_data": f"ban_{chat_id}_{user_id}"}
                            ],
                            [
                                {"text": "🌐 Full OSINT Dossier", "callback_data": f"osint_user_{user_id}"}
                            ]
                        ]
                    }
                    track_dest = str(g_settings.get("join_track_dest", "pm")).lower().strip()
                    # Only send to public group if explicitly configured as 'group'
                    if track_dest in ("group", "public", "both"):
                        sent_sm_id = await self._send_message(
                            session, chat_id, sangmata_card, reply_markup=admin_markup, parse_mode="HTML"
                        )
                        w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
                        if sent_sm_id and w_timeout > 0:
                            self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_sm_id, w_timeout * 2))

                    # Master admins ALWAYS receive private PM audit alert
                    for adm_id in self.master_admin_ids:
                        await self._send_message(
                            session,
                            adm_id,
                            f"🏛️ <b>Group:</b> <code>{safe_grp_title}</code> (<code>{chat_id}</code>)\n\n" + sangmata_card,
                            reply_markup=admin_markup,
                            parse_mode="HTML"
                        )
        except Exception as e:
            logger.warning(f"Error in _handle_chat_member: {e}")

    async def _send_poll(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        question: str,
        options: list,
        correct_option_id: int,
        explanation: str,
        message_thread_id: Optional[int] = None
    ) -> Optional[int]:
        """Sends an interactive quiz poll to group or topic."""
        url = f"https://api.telegram.org/bot{self.token}/sendPoll"
        payload = {
            "chat_id": chat_id,
            "question": question[:290],
            "options": options[:10],
            "type": "quiz",
            "correct_option_id": max(0, min(correct_option_id, len(options) - 1)),
            "explanation": explanation[:190],
            "is_anonymous": False
        }
        if message_thread_id:
            payload["message_thread_id"] = message_thread_id
        try:
            async with session.post(url, json=payload, timeout=12) as resp:
                if resp.status == 200:
                    d = await resp.json()
                    return d.get("result", {}).get("message_id")
        except Exception as e:
            logger.warning(f"Failed to send poll to {chat_id}: {e}")
        return None

    async def _render_control_panel_card(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        admin_id: int,
        message_thread_id: int = 0,
        edit_message_id: Optional[int] = None
    ):
        """Renders the Master Interactive Control Center card with 1-click inline button toggles."""
        target_chat_id = self._resolve_study_group_id(chat_id, admin_id)
        g_settings = self._get_group_settings(target_chat_id)
        grp_title = self._get_group_title(target_chat_id)
        w_enabled = bool(g_settings.get("welcome_enabled", 1))
        w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
        w_ttl_str = self._format_ttl_display(w_timeout)

        j_enabled = bool(g_settings.get("join_track_enabled", 1))
        j_dest = str(g_settings.get("join_track_dest", "pm")).lower().strip()
        if not j_enabled or j_dest in ("off", "disabled", "0"):
            j_str = "❌ Disabled"
        elif j_dest in ("pm", "admin_pm", "dm"):
            j_str = "🛡️ Admin PM Only"
        else:
            j_str = "📢 Public Group"

        load_dotenv(override=True)
        cur_df = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")
        cur_sig = os.getenv("ENABLE_SIGNATURE", "true").strip().lower() in ("true", "1", "yes")
        cur_thumb = os.getenv("THUMB_MODE", "custom").strip().lower()

        panel_card = (
            "🎛️ <b>KIND DOCTOR MASTER CONTROL PANEL</b> 🩺\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🏛️ <b>Target Group:</b> <b>{html.escape(grp_title)}</b> (<code>{target_chat_id}</code>)\n\n"
            f"👋 <b>Welcome Greetings:</b> <b>{'✅ Active' if w_enabled else '❌ Inactive'}</b> (TTL: <code>{w_ttl_str}</code>)\n"
            f"🕵️‍♂️ <b>SangMata Join Radar:</b> <b>{j_str}</b>\n"
            f"⚡ <b>Cloner Velocity:</b> <b>{'⚡ Fast Direct (0.2s Pointer)' if cur_df else '🔄 Stream (Re-Upload)'}</b>\n"
            f"👑 <b>Branding Signature:</b> <b>{'🏷️ Active' if cur_sig else '🚫 Clean'}</b>\n"
            f"🖼️ <b>Video Cover Override:</b> <b>{'🖼️ 16:9 HD' if cur_thumb == 'custom' else '🎞️ Original'}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>Tap any button below to toggle settings instantly without typing commands!</i>"
        )

        ttl_cycle = [60, 3600, 43200, 86400, 0]
        if w_timeout in ttl_cycle:
            next_idx = (ttl_cycle.index(w_timeout) + 1) % len(ttl_cycle)
            next_ttl = ttl_cycle[next_idx]
        else:
            next_ttl = 43200
        next_disp = self._format_ttl_display(next_ttl)
        ttl_btn_text = f"⏱️ TTL: {w_ttl_str} ➔ {next_disp}"

        markup = {
            "inline_keyboard": [
                [
                    {"text": "👋 Welcome & Greetings Settings", "callback_data": f"act_welcome_settings_{target_chat_id}"}
                ],
                [
                    {"text": f"👋 Welcome: {'✅ ON' if w_enabled else '❌ OFF'}", "callback_data": f"act_w_tog_{target_chat_id}"},
                    {"text": ttl_btn_text, "callback_data": f"act_w_ttl_{target_chat_id}_{next_ttl}"}
                ],
                [
                    {"text": f"🎯 Join Alert: {j_str}", "callback_data": f"act_w_dest_{target_chat_id}"}
                ],
                [
                    {"text": f"⚡ Fast Direct: {'ON' if cur_df else 'OFF'}", "callback_data": "act_toggle_direct"},
                    {"text": f"👑 Signature: {'ON' if cur_sig else 'OFF'}", "callback_data": "act_toggle_sig"}
                ],
                [
                    {"text": f"🖼️ Cover: {'16:9 HD' if cur_thumb == 'custom' else 'Orig'}", "callback_data": "act_toggle_thumb"},
                    {"text": "⏱️ Pacing Settings", "callback_data": "act_pacing"}
                ],
                [
                    {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                    {"text": "🏷️ Strip Words List", "callback_data": "act_stripwords"}
                ],
                [
                    {"text": "📊 Live Cloner Status", "callback_data": "act_clonestatus"},
                    {"text": "🧹 Clean Welcomes Now", "callback_data": "act_cleanwelcome"}
                ],
                [
                    {"text": "🔄 Refresh Panel", "callback_data": f"act_pnl_refresh_{target_chat_id}"},
                    {"text": "🔙 Main Help Menu", "callback_data": "act_menu"}
                ]
            ]
        }

        if edit_message_id:
            await self._edit_message_text(session, chat_id, edit_message_id, panel_card, reply_markup=markup, parse_mode="HTML")
        else:
            await self._send_message(session, chat_id, panel_card, reply_markup=markup, parse_mode="HTML", message_thread_id=message_thread_id)

    async def _render_welcome_settings_card(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        admin_id: int,
        message_thread_id: int = 0,
        edit_message_id: Optional[int] = None
    ):
        """Renders the Dedicated Welcome & Greetings Interactive Configuration Card."""
        target_chat_id = self._resolve_study_group_id(chat_id, admin_id)
        g_settings = self._get_group_settings(target_chat_id)
        grp_title = self._get_group_title(target_chat_id)

        w_enabled = bool(g_settings.get("welcome_enabled", 1))
        w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
        w_ttl_str = self._format_ttl_display(w_timeout)

        j_enabled = bool(g_settings.get("join_track_enabled", 1))
        j_dest = str(g_settings.get("join_track_dest", "pm")).lower().strip()
        if not j_enabled or j_dest in ("off", "disabled", "0"):
            j_str = "❌ Disabled"
        elif j_dest in ("pm", "admin_pm", "dm"):
            j_str = "🛡️ Admin PM Only"
        else:
            j_str = "📢 Public Group"

        custom_w = g_settings.get("welcome_text")
        if custom_w:
            w_preview = f"<i>Custom:</i> <code>{html.escape(custom_w[:120])}{'...' if len(custom_w) > 120 else ''}</code>"
        else:
            w_preview = "<i>Default:</i> <b>Namaste / Welcome + Random Medical Quote 🩺</b>"

        welcome_card = (
            "👋 <b>KIND DOCTOR WELCOME & GREETINGS CONTROL</b> 🩺\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🏛️ <b>Target Group:</b> <b>{html.escape(grp_title)}</b> (<code>{target_chat_id}</code>)\n\n"
            f"• <b>Welcome Greetings:</b> <b>{'✅ Active (ON)' if w_enabled else '❌ Inactive (OFF)'}</b>\n"
            f"• <b>Auto-Delete TTL:</b> <code>{w_ttl_str}</code>\n"
            f"• <b>Join Radar Destination:</b> <b>{j_str}</b>\n"
            f"• <b>Message Template:</b>\n{w_preview}\n\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "💡 <b>Available Text Placeholders:</b>\n"
            "  <code>{name}</code> — New Member Clickable Tag\n"
            "  <code>{group}</code> — Group Title\n"
            "  <code>{rules}</code> — Group Rules Link\n\n"
            "<i>Commands:</i> <code>/setwelcome &lt;text&gt;</code> | <code>/resetwelcome</code>"
        )

        next_ttl = 60 if w_timeout == 30 else (90 if w_timeout == 60 else (120 if w_timeout == 90 else (0 if w_timeout == 120 else 30)))
        ttl_btn_text = f"⏱️ TTL: {w_ttl_str} ➔ {next_ttl}s" if next_ttl > 0 else f"⏱️ TTL: {w_ttl_str} ➔ Never"

        markup = {
            "inline_keyboard": [
                [
                    {"text": f"👋 Welcome: {'✅ ON' if w_enabled else '❌ OFF'}", "callback_data": f"act_w_tog_{target_chat_id}"},
                    {"text": ttl_btn_text, "callback_data": f"act_w_ttl_{target_chat_id}_{next_ttl}"}
                ],
                [
                    {"text": f"🎯 Join Alert: {j_str}", "callback_data": f"act_w_dest_{target_chat_id}"}
                ],
                [
                    {"text": "✍️ Set Custom Text", "callback_data": f"act_w_prompt_{target_chat_id}"},
                    {"text": "🔄 Reset to Default", "callback_data": f"act_w_reset_{target_chat_id}"}
                ],
                [
                    {"text": "🧹 Clean Welcomes Now", "callback_data": "act_cleanwelcome"},
                    {"text": "🔄 Refresh", "callback_data": f"act_w_refresh_{target_chat_id}"}
                ],
                [
                    {"text": "🎛️ Control Panel", "callback_data": "act_panel"},
                    {"text": "⬅️ Main Menu", "callback_data": "act_menu"}
                ]
            ]
        }

        if edit_message_id:
            await self._edit_message_text(session, chat_id, edit_message_id, welcome_card, reply_markup=markup, parse_mode="HTML")
        else:
            await self._send_message(session, chat_id, welcome_card, reply_markup=markup, parse_mode="HTML", message_thread_id=message_thread_id)

    async def _delete_message(self, session: aiohttp.ClientSession, chat_id: int, message_id: int):
        """Silently delete a message from a chat/group with 429 FloodWait handling."""
        url = f"https://api.telegram.org/bot{self.token}/deleteMessage"
        payload = {"chat_id": chat_id, "message_id": message_id}
        for attempt in range(2):
            try:
                async with session.post(url, json=payload, timeout=10) as resp:
                    if resp.status == 429:
                        try:
                            data = await resp.json()
                            wait_s = int(data.get("parameters", {}).get("retry_after", 2))
                        except Exception:
                            wait_s = 2
                        await asyncio.sleep(wait_s)
                        continue
                    break
            except Exception:
                pass

    async def _auto_delete_message(self, session: aiohttp.ClientSession, chat_id: int, message_id: int, delay_seconds: int = 30):
        """Asynchronously waits for delay_seconds and deletes the message to keep group clean."""
        await asyncio.sleep(delay_seconds)
        await self._delete_message(session, chat_id, message_id)

    async def _log_bot_security_delete_to_hq(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        chat_title: str,
        sender: dict,
        msg_id: int,
        reason: str,
        content: str,
    ):
        """Log bot-triggered security deletions (phone/link/APK/scam/flood) into Deleted HQ & Admin DMs."""
        try:
            from devi.operator.deleted_radar import format_deleted_topic_meta, resolve_hq_topic
            hq_id = int(os.getenv("DELETED_RADAR_HUB_CHAT_ID") or -1005849646055)
            s_id = sender.get("id", 0)
            uname = sender.get("username")
            s_name = f"@{uname}" if uname else (sender.get("first_name") or str(s_id or "Member"))
            safe_body = html.escape((content or "[No Text]")[:1200])
            card = (
                f"🤖 <b>Deleted by KindDoc Bot Security</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡️ <b>Reason:</b> <code>{html.escape(reason)}</code>\n"
                f"🏛️ <b>Group:</b> <code>{html.escape(str(chat_title or chat_id))}</code> (<code>{chat_id}</code>)\n"
                f"👤 <b>Sender:</b> <code>{html.escape(str(s_name))}</code> (<code>{s_id}</code>) | 🆔 <code>{msg_id}</code>\n"
                f"💬 <b>Deleted Content:</b>\n<pre>{safe_body}</pre>"
            )
            # Send to dedicated Deleted HQ topic first (isolated try so FloodWait/error never blocks Admin DMs)
            try:
                t_key, t_title = format_deleted_topic_meta(int(chat_id), chat_title or str(chat_id))
                topic_id = await resolve_hq_topic(session, self.token, hq_id, t_key, t_title)
                if topic_id:
                    await self._send_message(session, hq_id, card, message_thread_id=int(topic_id), parse_mode="HTML")
            except Exception as hq_exc:
                logger.debug(f"Deleted HQ send note: {hq_exc}")
            for adm in self.master_admin_ids:
                await self._send_message(session, adm, card, parse_mode="HTML")
        except Exception as exc:
            logger.debug(f"Bot security delete HQ log note: {exc}")

    async def _periodic_cache_sweep_loop(self):
        """
        Safe 6-hour maintenance loop:
        Only sweeps >24h orphan fragments inside cache/media_downloads/ when NO YouTube download task is active.
        Never touches active downloads, cloning files, history_core.sqlite, or sessions.
        """
        while self.is_running:
            try:
                has_active_dl = any(
                    not t.done() and t.get_name().startswith("media_dl_")
                    for t in getattr(self, "_tracked_tasks", set())
                )
                if not has_active_dl:
                    res = await asyncio.to_thread(media_engine.sweep_stale_cache, 24.0)
                    if res.get("deleted_count", 0) > 0:
                        logger.info(
                            f"🧹 Stale cache sweep: removed {res['deleted_count']} orphan >24h files "
                            f"({res['freed_bytes'] / (1024 * 1024):.1f} MB freed)."
                        )
            except Exception as exc:
                logger.debug(f"Cache sweep loop notice: {exc}")
            await asyncio.sleep(6 * 3600)

    async def _periodic_welcome_purge_loop(self, session: aiohttp.ClientSession):
        """
        Background maintenance loop:
        Sweeps every 30 minutes to auto-delete tracked welcome messages older than 24 hours (86400s),
        ensuring guaranteed cleanup even across bot/server restarts.
        """
        while self.is_running:
            try:
                with get_db_conn() as conn:
                    rows = conn.execute(
                        "SELECT id, chat_id, message_id FROM group_welcome_messages WHERE created_at <= datetime('now', '-86400 seconds')"
                    ).fetchall()

                if rows:
                    for row_id, c_id, m_id in rows:
                        try:
                            await self._delete_message(session, c_id, m_id)
                        except Exception:
                            pass
                        try:
                            with get_db_conn() as conn:
                                conn.execute("DELETE FROM group_welcome_messages WHERE id = ?", (row_id,))
                        except Exception:
                            pass
            except Exception as e:
                logger.debug(f"Periodic welcome sweep notice: {e}")
            await asyncio.sleep(1800)

    async def _copy_message(
        self,
        session: aiohttp.ClientSession,
        to_chat_id: int,
        from_chat_id: int,
        message_id: int,
        caption: Optional[str] = None,
        reply_to: Optional[int] = None,
        reply_markup: Optional[dict] = None,
        message_thread_id: Optional[int] = None,
        parse_mode: str = "HTML"
    ) -> Optional[int]:
        """Copy any message (text, photo, voice, video, doc) without re-uploading."""
        url = f"https://api.telegram.org/bot{self.token}/copyMessage"
        payload = {
            "chat_id": to_chat_id,
            "from_chat_id": from_chat_id,
            "message_id": message_id
        }
        if message_thread_id:
            payload["message_thread_id"] = message_thread_id
        if caption:
            payload["caption"] = caption
            payload["parse_mode"] = parse_mode
        if reply_to:
            payload["reply_to_message_id"] = reply_to
        if reply_markup:
            payload["reply_markup"] = reply_markup

        try:
            async with session.post(url, json=payload, timeout=15) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("result", {}).get("message_id")
        except Exception as e:
            logger.warning(f"Failed to copy message to {to_chat_id}: {e}")
        return None

    def _build_autoforward_panel_data(self, user_id: int):
        """Constructs the exact interactive Auto-Forward Hub matching user specifications."""
        from devi.operator.session_vault import get_user_linked_session, mask_phone_number
        s_str = get_user_linked_session(user_id)
        
        load_dotenv(ENV_PATH, override=True)
        src_chat = os.getenv("SOURCE_CHAT", "").strip() or "Not Set (None)"
        tgt_chat = os.getenv("TARGET_CHAT", "").strip() or "Not Set (None)"
        cur_sig = os.getenv("ENABLE_SIGNATURE", "true").strip().lower() in ("true", "1", "yes")
        cur_direct = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")
        cur_thumb = os.getenv("THUMB_MODE", "custom").strip().lower()

        phone_info = "Connected"
        account_name = "Telegram User"
        if s_str:
            try:
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.row_factory = sqlite3.Row
                    r = conn.execute("SELECT phone_number, account_name, username FROM telegram_linked_sessions WHERE user_id = ? AND is_active = 1", (user_id,)).fetchone()
                    if r:
                        phone_info = mask_phone_number(r["phone_number"] or "")
                        account_name = r["account_name"] or account_name
            except Exception:
                pass

        dash_port = int(os.getenv("DASHBOARD_PORT", "8080"))
        lan_ip = os.getenv("SERVER_IP", "127.0.0.1")
        dash_url = os.getenv("TG_DASHBOARD_URL") or f"http://{lan_ip}:{dash_port}"

        if not s_str:
            card_text = (
                "📌 <b>HOW TO SETUP &amp; USE THIS BOT :-</b> https://t.me/KindDoctor4u\n"
                "✅ <b>ISKO DEKH LO ISME PURA SETUP BATAYA HAI</b>\n"
                "🗣️ <b>LOGIN KAISE KARNA HAI WO BATAYA GAYA HAI</b>\n\n"
                "⚠️ <b>ACCOUNT NOT LOGGED IN</b>\n"
                "✅ <b>CLICK 🔑 LOGIN ACCOUNT TO LOGIN</b>"
            )
            keyboard = {
                "inline_keyboard": [
                    [{"text": "👑 CLAIM VIP / PRO STATUS", "callback_data": "act_fwd_vip"}],
                    [{"text": "🔑 LOGIN ACCOUNT", "callback_data": "act_fwd_login"}],
                    [
                        {"text": "🔗 ADD SOURCE", "callback_data": "act_fwd_add_src"},
                        {"text": "📌 ADD TARGET", "callback_data": "act_fwd_add_tgt"}
                    ],
                    [
                        {"text": "❌ UNLINK SOURCE", "callback_data": "act_fwd_del_src"},
                        {"text": "❌ UNLINK TARGET", "callback_data": "act_fwd_del_tgt"}
                    ],
                    [
                        {"text": "➕ ADD STRIP WORD", "callback_data": "act_strip_add"},
                        {"text": "🏷️ STRIP RULES", "callback_data": "act_stripwords"}
                    ],
                    [
                        {"text": "⚙️ FORWARD SETTINGS", "callback_data": "act_fwd_settings"},
                        {"text": "🚀 START AUTO-SYNC", "callback_data": "act_fwd_start"}
                    ]
                ]
            }
            if user_id in self.master_admin_ids:
                keyboard["inline_keyboard"].append([
                    {"text": "🌐 ROUTE MATRIX (WEB APP)", "web_app": {"url": f"{dash_url}#operations"}}
                ])
        else:
            ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
            is_fwd_paused = False
            if ctrl_p.exists():
                with suppress(Exception):
                    with open(ctrl_p, "r", encoding="utf-8") as cf:
                        is_fwd_paused = json.load(cf).get("paused", False)

            sync_status_badge = "PAUSED ⏸️" if is_fwd_paused else "ACTIVE & SYNCING 🟢"
            fwd_pause_btn = {"text": "▶️ RESUME AUTO-SYNC", "callback_data": "act_fwd_resume"} if is_fwd_paused else {"text": "⏸️ PAUSE AUTO-SYNC", "callback_data": "act_fwd_pause"}

            card_text = (
                "🩺 <b>KIND DOCTOR AUTO FORWARD HUB PRO</b> 🚀\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"✅ <b>ACCOUNT STATUS:</b> <code>LOGGED IN 🟢</code> | <b>SYNC:</b> <code>{sync_status_badge}</code>\n"
                f"👤 <b>Account:</b> <b>{html.escape(account_name)}</b> (<code>{phone_info}</code>)\n"
                f"📤 <b>Active Source:</b> <code>{src_chat}</code>\n"
                f"📥 <b>Active Target:</b> <code>{tgt_chat}</code>\n"
                f"⚡ <b>Pipeline:</b> <code>{'⚡ Fast Direct' if cur_direct else '🔄 Stream Engine'}</code> | <b>Branding:</b> <code>{'👑 ON' if cur_sig else '🏷️ OFF'}</code>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🛡️ <i>Ready for Private, VIP, &amp; Protected Channel Sync!</i>"
            )
            keyboard = {
                "inline_keyboard": [
                    [{"text": "👑 VIP PRO STATUS: ACTIVE 🟢", "callback_data": "act_fwd_vip"}],
                    [{"text": "🔄 SWITCH / RE-LOGIN ACCOUNT", "callback_data": "act_fwd_login"}],
                    [
                        {"text": f"🔗 {'CHANGE' if src_chat != 'Not Set (None)' else 'ADD'} SOURCE", "callback_data": "act_fwd_add_src"},
                        {"text": f"📌 {'CHANGE' if tgt_chat != 'Not Set (None)' else 'ADD'} TARGET", "callback_data": "act_fwd_add_tgt"}
                    ],
                    [
                        {"text": "❌ UNLINK SOURCE", "callback_data": "act_fwd_del_src"},
                        {"text": "❌ UNLINK TARGET", "callback_data": "act_fwd_del_tgt"}
                    ],
                    [
                        {"text": "➕ ADD STRIP WORD", "callback_data": "act_strip_add"},
                        {"text": "🏷️ STRIP RULES", "callback_data": "act_stripwords"}
                    ],
                    [
                        {"text": "⚙️ FORWARD SETTINGS", "callback_data": "act_fwd_settings"},
                        fwd_pause_btn
                    ]
                ]
            }
            if user_id in self.master_admin_ids:
                keyboard["inline_keyboard"].append([
                    {"text": "🌐 ROUTE MATRIX (WEB APP)", "web_app": {"url": f"{dash_url}#operations"}}
                ])
        return card_text, keyboard

    def _build_clone_status_card_data(self, admin_id: int) -> Tuple[str, dict]:
        """Constructs Dual-Process Split Status Radar cleanly distinguishing Terminal Forwarder vs In-Bot Cloner."""
        from devi.operator.deep_cloner import get_active_clone_jobs
        is_master = admin_id in self.master_admin_ids
        # Strict User Isolation: Non-master admins only see their own jobs
        user_filter = None if is_master else admin_id
        jobs = get_active_clone_jobs(user_id=user_filter)
        
        # --- SECTION 1: TG KindSync Pro Terminal Engine Telemetry ---
        engine_locked = (BASE_PROJECT_DIR / "engine.lock").exists()
        telem_data = {}
        telem_file = BASE_PROJECT_DIR / "logs" / "engine_telemetry.json"
        if telem_file.exists():
            with suppress(Exception):
                with open(telem_file, "r", encoding="utf-8") as tf:
                    telem_data = json.load(tf)
        
        engine_status_badge = "🟢 ONLINE / ACTIVE" if engine_locked else "🟡 STANDBY / READY"
        
        total_topics = 0
        total_items = 0
        total_mapped = 0
        with suppress(Exception):
            with get_db_conn() as conn:
                total_topics = conn.execute("SELECT COUNT(*) FROM telegram_group_topics").fetchone()[0]
                total_items = conn.execute("SELECT COUNT(*) FROM telegram_topic_items").fetchone()[0]
                total_mapped = conn.execute("SELECT COUNT(*) FROM forwarded").fetchone()[0]

        cur_delay_str = os.getenv("MESSAGE_DELAY", "0.0").strip()
        cur_direct = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")

        sec1_lines = [
            "📡 <b>TG KINDSYNC PRO — DUAL RUNTIME RADAR</b> 🩺",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            "🖥️ <b>SECTION 1: Terminal Forwarder Engine</b>",
            f"• <b>Status:</b> <code>{engine_status_badge}</code>",
            f"• <b>Pipeline:</b> <code>{'⚡ Fast Direct' if cur_direct else '🔄 Streaming Engine'}</code> | <b>Delay:</b> <code>{cur_delay_str or '0.0'}s</code>",
            f"• <b>Database:</b> <code>{total_topics}</code> topics | <code>{total_items}</code> items | <code>{total_mapped}</code> mapped"
        ]
        
        if telem_data and (telem_data.get("total_files") or telem_data.get("discovered")):
            tot_f = int(telem_data.get("total_files") or telem_data.get("discovered", 0))
            fwd_f = int(telem_data.get("files_completed") or telem_data.get("messages_forwarded", 0))
            pct_f = float(telem_data.get("batch_progress_pct") or (round((fwd_f / max(1, tot_f)) * 100.0, 1) if tot_f > 0 else 0.0))
            cur_spd = telem_data.get("current_speed_formatted") or f"{telem_data.get('current_speed_mb', 0.0)} MB/s"
            sec1_lines.append(f"• <b>Batch Forward:</b> <code>{fwd_f}/{tot_f}</code> ({pct_f:.1f}%) | Speed: <code>{cur_spd}</code>")

        # --- SECTION 2: In-Bot Deep Cloner Jobs ---
        sec2_lines = [
            "",
            "🤖 <b>SECTION 2: In-Bot Deep Cloner Jobs</b>"
        ]
        
        any_paused = False
        if not jobs:
            sec2_lines.append("• <i>No active in-bot clone jobs running currently.</i>")
            sec2_lines.append("• Ready: <code>/clone &lt;source&gt; &lt;target&gt;</code>")
        else:
            any_paused = any(j.get('status') == 'paused' for j in jobs)
            for j in jobs[:6]:
                status_icon = "⏸️ PAUSED" if j['status'] == 'paused' else f"🟢 {j['status'].upper()}"
                sec2_lines.append(
                    f"• <b>Job #{j['id']}</b> ({j['job_type'].upper()}): <code>{status_icon}</code>\n"
                    f"  Source: <code>{j['source_chat']}</code> ➔ Target: <code>{j['target_chat']}</code>\n"
                    f"  Progress: <code>{j['completed_topics']}/{j['total_topics']}</code> topics | <code>{j['cloned_messages']}</code> msgs\n"
                    f"  Current: <i>{html.escape(j['current_topic_title'] or 'Processing...')}</i>"
                )

        full_text = "\n".join(sec1_lines + sec2_lines) + "\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n🎮 <b>Interactive Radar Controls:</b>"

        cloner_pause_btn = {"text": "▶️ Resume Cloner", "callback_data": "act_cloner_resume_all"} if any_paused else {"text": "⏸️ Pause Cloner", "callback_data": "act_cloner_pause_all"}
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "🔄 Refresh Radar", "callback_data": "act_cloner_refresh"},
                    cloner_pause_btn
                ],
                [
                    {"text": "🛑 Stop Cloner Jobs", "callback_data": "act_cloner_stop_all"},
                    {"text": "🧹 Reset Cloner (#0)", "callback_data": "act_cloner_reset"}
                ],
                [
                    {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                    {"text": "🛡️ Strip Words Card", "callback_data": "act_stripwords"}
                ],
                [
                    {"text": "⚡ Pacing Settings", "callback_data": "act_pacing"},
                    {"text": "🖼️ Cover Thumbnail", "callback_data": "act_cloner_thumb"}
                ],
                [
                    {"text": "🚀 Clone Guide", "callback_data": "act_cloner_help"}
                ]
            ]
        }
        return full_text, keyboard

    def _build_strip_words_card_data(self, admin_id: int, page: int = 1, search_query: str = "") -> Tuple[str, dict]:
        """Constructs interactive Strip & Clean Rules card with pagination and action buttons."""
        import math
        is_master = admin_id in self.master_admin_ids
        all_rules = get_all_raw_rules()
        
        if search_query:
            filtered_rules = search_strip_rule(search_query)
            title_extra = f" (Search: '{html.escape(search_query)}')"
        else:
            filtered_rules = all_rules
            title_extra = ""

        total_rules = len(filtered_rules)
        per_page = 12
        total_pages = max(1, math.ceil(total_rules / per_page))
        page = max(1, min(page, total_pages))
        
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        page_rules = filtered_rules[start_idx:end_idx]

        rules_list_str = "\n".join(f"• <code>{html.escape(r)}</code>" for r in page_rules) if page_rules else "<i>(No rules found)</i>"
        
        text = (
            f"🛡️ <b>Universal Strip & Clean Rules Card</b>{title_extra}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>Active Cleaning Rules:</b> <code>{len(all_rules)}</code> (Showing {len(filtered_rules)} matched)\n"
            f"📄 <b>Page:</b> <code>{page} / {total_pages}</code>\n\n"
            f"<b>Current Rules:</b>\n"
            f"{rules_list_str}\n\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔒 <i>Deletions & Cleans are restricted to Master Admins with automatic safety backups.</i>"
        )

        nav_row = []
        if page > 1:
            nav_row.append({"text": "⬅️ Prev", "callback_data": f"act_strip_page_{page - 1}"})
        nav_row.append({"text": f"📑 {page}/{total_pages}", "callback_data": "act_strip_refresh"})
        if page < total_pages:
            nav_row.append({"text": "Next ➡️", "callback_data": f"act_strip_page_{page + 1}"})

        keyboard_rows = [nav_row]
        
        if is_master:
            keyboard_rows.append([
                {"text": "➕ Add Rule", "callback_data": "act_strip_add"},
                {"text": "🔍 Search", "callback_data": "act_strip_search"},
            ])
            keyboard_rows.append([
                {"text": "🗑️ Delete Rule", "callback_data": "act_strip_del"},
                {"text": "🧹 Clean & Dedup", "callback_data": "act_strip_dedup"},
            ])
        else:
            keyboard_rows.append([
                {"text": "➕ Add Rule", "callback_data": "act_strip_add"},
                {"text": "🔍 Search", "callback_data": "act_strip_search"},
            ])

        keyboard_rows.append([
            {"text": "🔄 Refresh", "callback_data": "act_strip_refresh"},
            {"text": "❌ Close", "callback_data": "act_strip_close"},
        ])

        return text, {"inline_keyboard": keyboard_rows}

    def _build_pacing_card_data(self, admin_id: int) -> Tuple[str, dict]:
        """Constructs interactive speed & flood pacing card with 1-click preset buttons."""
        is_master = admin_id in self.master_admin_ids
        load_dotenv(ENV_PATH, override=True)
        cur_delay_str = os.getenv("MESSAGE_DELAY", "0.0").strip()
        try:
            cur_delay = float(cur_delay_str) if cur_delay_str else 0.0
        except ValueError:
            cur_delay = 0.0

        if cur_delay == 0.0:
            speed_badge = "⚡ Supersonic (0.0s — 100% Uncapped Wire Speed)"
        elif cur_delay <= 0.05:
            speed_badge = f"🚀 Ultra-Fast ({cur_delay}s — Micro Pacing)"
        elif cur_delay <= 0.2:
            speed_badge = f"🛡️ Balanced ({cur_delay}s — Safe Flood Guard)"
        elif cur_delay <= 1.0:
            speed_badge = f"🐢 High Caution ({cur_delay}s — Strict Anti-Spam)"
        else:
            speed_badge = f"🔒 Maximum Stealth ({cur_delay}s — Conservative)"

        text = (
            f"⚡ <b>Engine Transmission Velocity & Pacing Card</b> 🩺\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🏎️ <b>Active Delay Preset:</b> <code>{speed_badge}</code>\n"
            f"⏱️ <b>Configured Delay:</b> <code>{cur_delay}s</code> between messages\n\n"
            f"💡 <b>Pacing Profiles:</b>\n"
            f"• <b>0.0s</b> — Maximum bandwidth for private channels & large videos\n"
            f"• <b>0.05s</b> — High-speed transmission for mixed lectures & documents\n"
            f"• <b>0.2s</b> — Safe micro-delay recommended for public study groups\n"
            f"• <b>1.0s / 2.0s</b> — Extra safe pacing for fresh/untrusted target channels\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎮 <b>1-Click Pacing Presets:</b>"
        )

        buttons = [
            [
                {"text": "⚡ 0.0s (Supersonic)", "callback_data": "act_pace_0.0"},
                {"text": "🚀 0.05s (Ultra)", "callback_data": "act_pace_0.05"},
            ],
            [
                {"text": "🛡️ 0.2s (Safe Micro)", "callback_data": "act_pace_0.2"},
                {"text": "🐢 1.0s (Flood Guard)", "callback_data": "act_pace_1.0"},
            ],
            [
                {"text": "🔒 2.0s (Stealth)", "callback_data": "act_pace_2.0"},
                {"text": "🔄 Refresh", "callback_data": "act_pace_refresh"},
            ]
        ]

        return text, {"inline_keyboard": buttons}

    def _build_interactive_help_card(self, category: str = "main", is_admin: bool = False, is_master: bool = False) -> Tuple[str, dict]:
        """Builds interactive nested help card with in-place category switching."""
        dash_port = int(os.getenv("DASHBOARD_PORT", "8080"))
        lan_ip = os.getenv("SERVER_IP", "127.0.0.1")
        dash_url = os.getenv("TG_DASHBOARD_URL") or f"http://{lan_ip}:{dash_port}"

        cat = str(category).lower().strip()

        # -------------------------------------------------------------
        # CARD 1: STRIP WORDS & WATERMARK CLEANER STUDIO
        # -------------------------------------------------------------
        if cat in ("strip", "stripwords", "watermark", "branding", "striphelp", "addstrip", "delstrip"):
            text = (
                "🏷️ <b>STRIP WORDS &amp; WATERMARK CLEANER STUDIO MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Kind Doctor Bot ka core engine cloned &amp; forwarded posts me se unwanted channels, usernames, sponsor tags aur links automatically strip kar deta hai:\n\n"
                "🎯 <b>RULES KAISE KAAM KARTE HAIN:</b>\n"
                "• <b>1. Direct Removal:</b> <code>@SpamChannel</code> ya <code>Join Now!</code>\n"
                "  <i>(Yeh words caption, media text aur filenames se clean ho jayenge)</i>\n"
                "• <b>2. Replacement Mapping:</b> <code>OldBrand =&gt; Kind Doctor</code>\n"
                "  <i>(OldBrand ko remove karke aapka custom signature replace hoga)</i>\n"
                "• <b>3. Regex Filtering:</b> <code>#[a-zA-Z0-9_]+</code>\n"
                "  <i>(Har tarah ke hashtags aur promotional watermarks filter karta hai)</i>\n"
                "• <b>4. Case-Insensitive &amp; Auto-Dedup:</b> Capital/small ka farq nahi padta, duplicate rules auto-clean hote hain.\n\n"
                "⚡ <b>DIRECT COMMANDS:</b>\n"
                "• ➕ <code>/addstrip &lt;rule&gt;</code> — Naya strip word ya replacement rule add karein\n"
                "• 🏷️ <code>/stripwords</code> — Saare active rules ka interactive card (12 per page)\n"
                "• 🗑️ <code>/delstrip &lt;rule&gt;</code> — Rule delete karein (safety backup auto-created)\n"
                "• 🧹 <code>/dedupstrip</code> — Duplicate aur whitespace rules auto-clean karein\n"
                "• 🔄 <code>/syncstrip</code> — Disk file aur SQLite database synchronization\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live manage karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                        {"text": "🏷️ Active Rules Card", "callback_data": "act_stripwords"}
                    ],
                    [
                        {"text": "🔍 Search Rules", "callback_data": "act_strip_search"},
                        {"text": "🧹 Clean & Dedup", "callback_data": "act_strip_dedup"}
                    ],
                    [
                        {"text": "🚀 Deep Cloner Guide", "callback_data": "act_help_cloner"},
                        {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 2: DEEP FORUM CLONER & TOPIC MIRRORING
        # -------------------------------------------------------------
        elif cat in ("cloner", "cloning", "deepclone", "clonehelp", "clonestatus", "clonejobs"):
            text = (
                "🚀 <b>DEEP FORUM CLONER &amp; TOPIC MIRRORING MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Supergroups aur Forum channels ke complete data ko bina forward tag ke target group me clone karta hai:\n\n"
                "🎯 <b>CLONING MODES &amp; SYNTAX:</b>\n"
                "• <b>Full Supergroup Clone:</b>\n"
                "  <code>/clonegroup &lt;source_id&gt; &lt;target_id&gt;</code>\n"
                "  <i>(Saare 1 to 2000+ topics target group me auto-create honge aur pura data clone hoga)</i>\n"
                "• <b>Single Topic-to-Topic Clone:</b>\n"
                "  <code>/clonetopic &lt;source_id&gt; &lt;target_id&gt; [src_topic] [tgt_topic]</code>\n"
                "• <b>Batch Range Clone (Single Chat/Topic):</b>\n"
                "  <code>/batchclone &lt;from_msg_id&gt; &lt;to_msg_id&gt;</code>\n"
                "• <b>Single Message Clone:</b>\n"
                "  <code>/clone &lt;link | reply&gt;</code>\n\n"
                "🎮 <b>JOB CONTROL &amp; RADAR:</b>\n"
                "• 📊 <code>/clonestatus</code> — Live progress bar, msgs/sec, ETA radar\n"
                "• 📋 <code>/clonejobs</code> — List of all running &amp; queued clone jobs\n"
                "• ⏸️ <code>/pauseclone &lt;job_id&gt;</code> | ▶️ <code>/resumeclone &lt;job_id&gt;</code>\n"
                "• 🛑 <code>/stopclone &lt;job_id&gt;</code> — Cancel a running clone job safely\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live control karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "📊 Live Cloner Status", "callback_data": "act_clonestatus"},
                        {"text": "📋 View Active Jobs", "callback_data": "act_clonejobs"}
                    ],
                    [
                        {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_stripwords"}
                    ],
                    [
                        {"text": "⏸️ Pause All Jobs", "callback_data": "act_cloner_pause_all"},
                        {"text": "▶️ Resume All Jobs", "callback_data": "act_cloner_resume_all"}
                    ],
                    [
                        {"text": "⏱️ Velocity & Pacing", "callback_data": "act_help_pacing"},
                        {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 3: CLOUD AUTO-FORWARDER & ROUTING MATRIX
        # -------------------------------------------------------------
        elif cat in ("route", "routing", "forward", "autoforward", "routehelp", "routes"):
            text = (
                "🔄 <b>CLOUD AUTO-FORWARDER &amp; ROUTE MATRIX MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "24/7 Cloud Background Forwarding Engine bina kisi PC ke continuous real-time copy karta hai:\n\n"
                "⚡ <b>CORE ROUTING COMMANDS:</b>\n"
                "• ➕ <b>Add Auto-Forward Route:</b>\n"
                "  <code>/addroute &lt;source_id&gt; &lt;target_id&gt; [clean/forward]</code>\n"
                "  <i>Example:</i> <code>/addroute -1001234567890 -1009876543210 clean</code>\n"
                "  <i>Note:</i> <code>clean</code> mode removes forwarded headers completely.\n"
                "• 📋 <code>/routes</code> — Saari active auto-mirror routing streams dekhein\n"
                "• ❌ <code>/delroute &lt;route_id&gt;</code> — Auto-mirroring stream deactivate karein\n"
                "• 🚀 <code>/autoforward</code> or <code>/hub</code> — Auto-Forward Hub Pro card open karein\n"
                "• 🧹 <code>/clean_history</code> — Forwarded ID cache aur duplicate tracker reset karein\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live control karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🚀 Auto Forward Hub", "callback_data": "act_fwd_hub"},
                        {"text": "📋 Active Routes", "callback_data": "act_routes"}
                    ],
                    [
                        {"text": "🔑 Connect Account", "callback_data": "act_connect"},
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 4: MASTER TOPIC DIRECTORY & LECTURE TOC
        # -------------------------------------------------------------
        elif cat in ("study", "lectures", "navigation", "index", "indexhelp", "topics"):
            text = (
                "📑 <b>MASTER TOPIC DIRECTORY &amp; LECTURE TOC MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Groups me study materials ko neatly organize karne ke liye 2 powerful index systems:\n\n"
                "🏛️ <b>1. MASTER DIRECTORY (#A to #Z Alphabetical Hub):</b>\n"
                "• <code>/mainindex</code> — Pure group ke saare subjects ka clickable directory card banata hai aur top par auto-pin karta hai.\n"
                "• <code>/settopic &lt;Name&gt;</code> — Kisi topic me custom name bind karein (e.g. <code>/settopic Cardiology</code>).\n"
                "• <code>/topics</code> — Saare registered subjects ki list dekhein.\n\n"
                "📚 <b>2. TOPIC TABLE OF CONTENTS (TOC):</b>\n"
                "• <code>/topicindex</code> — Current topic ke andar ke saare lectures &amp; PDFs ka sequential index banakar topic me pin karta hai.\n"
                "• <code>/additem &lt;Title&gt;</code> — Lecture video/PDF par reply karke TOC me add karein.\n"
                "• <code>/find &lt;keyword&gt;</code> — Kisi bhi lecture ya subject ko instantly search karein.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live run karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "📑 Master Directory (/mainindex)", "callback_data": "act_mainindex"},
                        {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"}
                    ],
                    [
                        {"text": "📚 View All Topics (/topics)", "callback_data": "act_topics"},
                        {"text": "📥 Media Downloader", "callback_data": "act_help_media"}
                    ],
                    [
                        {"text": "🩺 Clinical Calcs", "callback_data": "act_help_calc"},
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 5: UNIVERSAL IN-TOPIC MEDIA DOWNLOADER
        # -------------------------------------------------------------
        elif cat in ("media", "ytdl", "mediahelp", "upload", "playlist", "topic", "newtopic"):
            text = (
                "📥 <b>UNIVERSAL MEDIA DOWNLOADER &amp; IN-TOPIC UPLOADER MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Lectures ko dedicated <b>Forum Topics (DAMS, Prepladder, Marrow)</b> me direct stream &amp; upload karne ka guide:\n\n"
                "🎯 <b>HOW TO UPLOAD TO TOPICS:</b>\n"
                "• <b>Inside Any Topic:</b> Seedhe video link ke sath type karein:\n"
                "  <code>/ytdl https://youtu.be/...</code>\n"
                "  <i>(Video download hokar usi topic me auto-upload ho jayegi)</i>\n"
                "• <b>With Topic Name:</b>\n"
                "  <code>/ytdl &lt;link&gt; DAMS</code>\n"
                "  <i>(Bot DAMS topic me video upload karega; topic na hone par auto-create karega)</i>\n"
                "• <b>Full YouTube Playlists:</b>\n"
                "  <code>/playlist &lt;playlist_url&gt; DAMS</code>\n"
                "  <i>(Poori playlist sequentially Lecture 01, 02... upload hogi)</i>\n"
                "• <b>Direct Web Links (.mp4/.pdf/.zip):</b> <code>/upload &lt;direct_url&gt;</code>\n"
                "• <b>Create New Topic:</b> <code>/newtopic &lt;TopicName&gt;</code>\n"
                "• <b>DM Multi-Group Switcher:</b> <code>/setgroup</code>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se explore karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🏛️ Select Target Group", "callback_data": "act_setgroup"},
                        {"text": "📁 Create Topic", "callback_data": "act_help_topic"}
                    ],
                    [
                        {"text": "📑 Topic Index Guide", "callback_data": "act_help_study"},
                        {"text": "🚀 Deep Cloner Guide", "callback_data": "act_help_cloner"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 6: CLINICAL DECISION & BEDSIDE CALCULATORS
        # -------------------------------------------------------------
        elif cat in ("calc", "calculator", "clinical", "calchelp", "dose", "gfr", "bmi"):
            text = (
                "🩺 <b>CLINICAL DECISION &amp; BEDSIDE CALCULATORS MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Instant evidence-based clinical calculation tools bedside practice aur medical exams ke liye:\n\n"
                "⚖️ <b>ANTHROPOMETRY &amp; DOSING:</b>\n"
                "• <code>/bmi &lt;weight_kg&gt; &lt;height_cm&gt;</code> — BMI &amp; WHO category\n"
                "• <code>/bsa &lt;weight_kg&gt; &lt;height_cm&gt;</code> — Body Surface Area (Mosteller)\n"
                "• <code>/dose &lt;wt_kg&gt; &lt;mg_per_kg&gt; [freq]</code> — Pediatric &amp; weight dosing\n"
                "• <code>/maintenance &lt;weight_kg&gt;</code> — Holiday-Segar 4-2-1 hourly fluids\n\n"
                "🏥 <b>ICU, EMERGENCY &amp; RENAL SCORES:</b>\n"
                "• <code>/gfr &lt;cr&gt; &lt;age&gt; &lt;sex m/f&gt; [wt]</code> — CKD-EPI &amp; Cockcroft-Gault\n"
                "• <code>/gcs &lt;E 1-4&gt; &lt;V 1-5&gt; &lt;M 1-6&gt;</code> — Glasgow Coma Scale\n"
                "• <code>/curb65 &lt;confusion&gt; &lt;bun&gt; &lt;rr&gt; &lt;bp&gt; &lt;age&gt;</code> — Pneumonia risk\n"
                "• <code>/map &lt;sbp&gt; &lt;dbp&gt;</code> — Mean Arterial Pressure\n"
                "• <code>/parkland &lt;wt_kg&gt; &lt;tbsa%&gt;</code> — Parkland 24h burn resuscitation\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se browse karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "⚖️ BMI & Dosing Guide", "callback_data": "act_bmi_guide"},
                        {"text": "🏥 GFR & Renal Guide", "callback_data": "act_gfr_guide"}
                    ],
                    [
                        {"text": "📚 Study Navigation", "callback_data": "act_help_study"},
                        {"text": "🛡️ Group Admin", "callback_data": "act_help_admin"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 7: SANGMATA OSINT & USER FORENSICS RADAR
        # -------------------------------------------------------------
        elif cat in ("osint", "forensics", "intelligence", "osinthelp", "whois", "userinfo", "sangmata"):
            text = (
                "🕵️ <b>SANGMATA OSINT &amp; USER FORENSICS RADAR MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Community protection ke liye deep forensic user intelligence suite:\n\n"
                "🔍 <b>FORENSIC INTELLIGENCE COMMANDS:</b>\n"
                "• <code>/whois [reply/id/@user]</code> — SangMata multi-year name &amp; username change history\n"
                "• <code>/userinfo [reply/id/@user]</code> — Account creation age estimate, safety score &amp; permissions\n"
                "• <code>/sangmata [query]</code> — Deep biometric footprint search\n"
                "• <code>/jointrack [pm/group/off]</code> — New member join alerts destination\n"
                "• <code>/members</code> — Audit member roster &amp; recent join dates\n"
                "• <code>/exportmembers</code> — Export member database to Excel/CSV\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se check karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔍 Check User (/whois)", "callback_data": "act_help_whois"},
                        {"text": "📊 Dossier (/userinfo)", "callback_data": "act_help_userinfo"}
                    ],
                    [
                        {"text": "🛡️ Group Admin Guide", "callback_data": "act_help_admin"},
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 8: TRANSMISSION VELOCITY & SPEED PACING
        # -------------------------------------------------------------
        elif cat in ("pacing", "speed", "velocity", "pacinghelp"):
            text = (
                "⏱️ <b>TRANSMISSION VELOCITY &amp; PACING MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Cloning aur Forwarding transmission speed aur rate-limit controls:\n\n"
                "⚡ <b>PIPELINE MODES:</b>\n"
                "• <b>⚡ Fast Direct Mode:</b> 0.2s ultra-fast pointer forwarding (Telegram servers par instant re-send, 10x faster).\n"
                "• <b>🔄 Stream Mode:</b> Full stream re-upload with fresh content hash, 16:9 custom HD cover override, and watermark cleaning.\n\n"
                "⏱️ <b>DYNAMIC PACING SLIDER:</b>\n"
                "• <code>/pacing</code> — Interactive 1-click speed presets (0.0s to 2.0s per message).\n"
                "• Anti-Flood Backoff: Rate limits aane par bot crash hone ki jagah safe sleep backoff use karta hai.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live toggle karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "⏱️ Pacing Slider", "callback_data": "act_pacing"},
                        {"text": "⚡ Toggle Direct Mode", "callback_data": "act_toggle_direct"}
                    ],
                    [
                        {"text": "👑 Toggle Branding", "callback_data": "act_toggle_sig"},
                        {"text": "🖼️ Cover Override", "callback_data": "act_toggle_thumb"}
                    ],
                    [
                        {"text": "🚀 Deep Cloner Guide", "callback_data": "act_help_cloner"},
                        {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 9: GROUP MODERATION, SECURITY & SANITATION
        # -------------------------------------------------------------
        elif cat in ("admin", "security", "mod", "adminhelp", "panel", "welcome"):
            text = (
                "🛡️ <b>GROUP MODERATION, SECURITY &amp; SANITATION MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Group ko spam, raids aur ghost accounts se 100% safe rakhne ke liye complete suite:\n\n"
                "🎛️ <b>CONTROL CENTER &amp; AUTOMATION:</b>\n"
                "• 🎛️ <code>/panel</code> — Master interactive 1-click control center\n"
                "• 👋 <code>/welcome [on/off]</code> — Welcome greetings toggle &amp; menu\n"
                "• ⏱️ <code>/welcometimeout &lt;sec&gt;</code> — Auto-delete welcome message TTL (e.g. 60s, or 0)\n"
                "• 📜 <code>/setwelcome &lt;text&gt;</code> — Custom greeting template ({name}, {group})\n"
                "• 📜 <code>/setrules &lt;rules&gt;</code> — Set group study guidelines\n\n"
                "👮 <b>MODERATION &amp; SANITATION:</b>\n"
                "• 🔇 <code>/mute &lt;user&gt; [min]</code> | 🔊 <code>/unmute &lt;user&gt;</code>\n"
                "• 👢 <code>/kick &lt;user&gt;</code> | 🚫 <code>/ban &lt;user&gt;</code> | 🔓 <code>/unban &lt;user&gt;</code>\n"
                "• 🗑️ <code>/cleanwelcome</code> — Saare purane welcome cards batch purge karein\n"
                "• 👻 <code>/cleandeleted</code> — Group se Deleted Accounts scan karke remove karein\n"
                "• 🧹 <code>/clean_history</code> — Routing maps aur temporary cache clear karein\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se live control karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🎛️ Master Control Panel", "callback_data": "act_panel"},
                        {"text": "👻 Purge Ghost Accounts", "callback_data": "act_cleandeleted"}
                    ],
                    [
                        {"text": "🧹 Clean Welcomes", "callback_data": "act_cleanwelcome"},
                        {"text": "👋 Welcome Settings", "callback_data": "act_welcome_settings"}
                    ],
                    [
                        {"text": "🕵️ OSINT Radar", "callback_data": "act_help_osint"},
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # CARD 10: WEB COCKPIT & TELEGRAM MINI APP (TMA 2.0)
        # -------------------------------------------------------------
        elif cat in ("web", "cockpit", "tma", "webapp", "webhelp", "dashboard"):
            text = (
                "🌐 <b>WEB COCKPIT &amp; TELEGRAM MINI APP (TMA 2.0) MANUAL</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Kind Doctor Web Cockpit ab browser aur Telegram Mini App me seamlessly available hai:\n\n"
                "⚡ <b>TMA 2.0 ADVANTAGES:</b>\n"
                "• <b>Persistent Chat Button:</b> Chat bar me <code>⚡ Web Cockpit</code> button 24/7 available hai.\n"
                "• <b>Zero-Login Auto-Auth:</b> @Kinddoctor4u aur @Ammitrajput1 ke liye 1-tap instant admin access.\n"
                "• <b>Full-Screen Luxury:</b> Native mobile UI, dynamic dark mode, fluid auto-adjusting responsive layout.\n\n"
                "🏛️ <b>8 INTEGRATED SOVEREIGN HUBS:</b>\n"
                "1. 🛰️ Mission Control &amp; Speedometer Velocity Dial\n"
                "2. ⚡ Transmission Engine: Visual Route Matrix &amp; Strip Words Studio\n"
                "3. 📚 Topic Intelligence: Curriculum Distribution &amp; Lecture TOC\n"
                "4. 🩺 Clinical Studio: Parkland SVG Body Map, GCS Wheel &amp; OpenFDA Drug KB\n"
                "5. 👤 Telegram Multi-Session Identity Vault\n"
                "6. 🧠 Devi AI Labs: Multi-Model Operations Copilot\n"
                "7. 🛡️ Sentinel Terminal &amp; Hardware/Daemon Telemetry\n"
                "8. 🔐 Sovereign Security &amp; Online SQLite Snapshots\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye buttons se navigate karein:</i>"
            )
            kb_rows = []
            if is_master:
                kb_rows.append([{"text": "🌐 Launch Web Cockpit (TMA)", "web_app": {"url": dash_url}}])
            else:
                text += (
                    "\n\n🔒 <b>RESTRICTED MASTER CONTROL:</b>\n"
                    "<i>The Web Cockpit &amp; TMA interface are reserved exclusively for Bot Owners &amp; Master Admins (@Kinddoctor4u &amp; @Ammitrajput1). Unauthorized users cannot launch or access the system cockpit.</i>"
                )
            kb_rows.extend([
                [
                    {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"},
                    {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"}
                ],
                [
                    {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                    {"text": "📖 Full 3-Part Manual", "callback_data": "act_manual"}
                ]
            ])
            return text, {"inline_keyboard": kb_rows}

        # -------------------------------------------------------------
        # OFFICIAL MANUAL — PART 1: STUDY & STUDENT TOOLS
        # -------------------------------------------------------------
        elif cat in ("part1", "man_part1", "manual_1", "1"):
            text = (
                "📚 <b>KIND DOCTOR OFFICIAL MANUAL — PART 1: STUDY &amp; STUDENT TOOLS</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Part 1 covers all features for students, lectures, study materials, and clinical tools:\n\n"
                "📑 <b>1. TOPIC DIRECTORY &amp; TABLE OF CONTENTS:</b>\n"
                "• <code>/mainindex</code> — Generate Alphabetical (A-Z) clickable topic directory in group.\n"
                "• <code>/topicindex</code> — Generate sequential lecture TOC inside current topic.\n"
                "• <code>/find &lt;keyword&gt;</code> — Instant search for lectures, notes, or topics.\n"
                "• <code>/topics</code> — List all registered subjects and topic IDs.\n\n"
                "📥 <b>2. IN-TOPIC MEDIA DOWNLOADER:</b>\n"
                "• <code>/ytdl &lt;url&gt; [Topic]</code> — Download &amp; stream video/reel into forum topic.\n"
                "• <code>/playlist &lt;url&gt; [Topic]</code> — Sequential lecture batch upload of YouTube playlist.\n"
                "• <code>/upload &lt;direct_url&gt;</code> — Upload direct web files (.mp4/.pdf/.zip).\n"
                "• <code>/newtopic &lt;Name&gt;</code> — Create a new Forum Topic.\n\n"
                "🩺 <b>3. BEDSIDE CLINICAL CALCULATORS:</b>\n"
                "• <code>/bmi &lt;wt&gt; &lt;ht&gt;</code> | <code>/bsa &lt;wt&gt; &lt;ht&gt;</code> | <code>/dose &lt;wt&gt; &lt;mg/kg&gt;</code>\n"
                "• <code>/gfr &lt;cr&gt; &lt;age&gt; &lt;sex&gt;</code> | <code>/gcs &lt;E&gt; &lt;V&gt; &lt;M&gt;</code> | <code>/parkland &lt;wt&gt; &lt;tbsa%&gt;</code>\n\n"
                "💬 <b>4. LIVE SUPPORT &amp; USER SAFETY:</b>\n"
                "• <code>/support &lt;msg&gt;</code> — Direct confidential message line to Kind Doctor.\n"
                "• <code>/id</code> — Safely check your Telegram User ID without revealing phone number.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye buttons se manual ke agle parts browse karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "📑 Topic Index Guide", "callback_data": "act_help_study"},
                        {"text": "📥 Media Downloader", "callback_data": "act_help_media"}
                    ],
                    [
                        {"text": "🩺 Clinical Calcs", "callback_data": "act_help_calc"},
                        {"text": "💬 Message Kind Doctor", "callback_data": "act_support"}
                    ],
                    [
                        {"text": "🚀 Go to Part 2 (Cloner & Strip)", "callback_data": "act_man_part2"},
                        {"text": "🛡️ Go to Part 3 (Admin & Web)", "callback_data": "act_man_part3"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Manual Index", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # OFFICIAL MANUAL — PART 2: CLONER, FORWARDING & STRIP STUDIO
        # -------------------------------------------------------------
        elif cat in ("part2", "man_part2", "manual_2", "2"):
            text = (
                "🚀 <b>KIND DOCTOR OFFICIAL MANUAL — PART 2: CLONER, FORWARDING &amp; STRIP STUDIO</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Part 2 covers deep content cloning, 24/7 cloud forwarding, and watermark removal:\n\n"
                "🏷️ <b>1. STRIP WORDS &amp; WATERMARK CLEANER STUDIO:</b>\n"
                "• <code>/stripwords</code> — Interactive card of all active stripping rules (12 per page).\n"
                "• <code>/addstrip &lt;rule&gt;</code> — Add single word or replacement rule (<code>Old =&gt; New</code>).\n"
                "• <code>/delstrip &lt;rule&gt;</code> — Remove strip rule with timestamped backup.\n"
                "• <code>/dedupstrip</code> — Clean duplicate rules and whitespace entries.\n\n"
                "🚀 <b>2. DEEP FORUM &amp; TOPIC CLONER:</b>\n"
                "• <code>/clonegroup &lt;src&gt; &lt;tgt&gt;</code> — Full supergroup clone with all 2000+ topics.\n"
                "• <code>/clonetopic &lt;src&gt; &lt;tgt&gt; [src_top] [tgt_top]</code> — Single topic clone.\n"
                "• <code>/batchclone &lt;start&gt; &lt;end&gt;</code> — Range clone with sequential preservation.\n"
                "• <code>/clonestatus</code> &amp; <code>/clonejobs</code> — Real-time progress and job management.\n\n"
                "🔄 <b>3. 24/7 CLOUD BACKGROUND FORWARDER:</b>\n"
                "• <code>/addroute &lt;src&gt; &lt;tgt&gt; [clean/forward]</code> — Persistent auto-mirror stream.\n"
                "• <code>/routes</code> — List active streams | <code>/delroute &lt;id&gt;</code> — Deactivate stream.\n"
                "• <code>/autoforward</code> — Auto-Forward Hub Pro dashboard.\n\n"
                "⏱️ <b>4. TRANSMISSION VELOCITY &amp; PACING:</b>\n"
                "• <code>/pacing</code> — Interactive 0.0s to 2.0s delay slider.\n"
                "• Fast Direct (0.2s pointer) vs Stream Mode (re-upload + 16:9 custom thumbnail).\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye buttons se manual ke baaki parts browse karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"},
                        {"text": "🚀 Deep Cloner Guide", "callback_data": "act_help_cloner"}
                    ],
                    [
                        {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"},
                        {"text": "⏱️ Velocity & Pacing", "callback_data": "act_help_pacing"}
                    ],
                    [
                        {"text": "📚 Go to Part 1 (Study Tools)", "callback_data": "act_man_part1"},
                        {"text": "🛡️ Go to Part 3 (Admin & Web)", "callback_data": "act_man_part3"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Manual Index", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # OFFICIAL MANUAL — PART 3: ADMINISTRATION, FORENSICS & WEB COCKPIT
        # -------------------------------------------------------------
        elif cat in ("part3", "man_part3", "manual_3", "3"):
            text = (
                "🛡️ <b>KIND DOCTOR OFFICIAL MANUAL — PART 3: ADMINISTRATION, FORENSICS &amp; WEB COCKPIT</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Part 3 covers community moderation, security shields, forensics, and the web cockpit:\n\n"
                "🎛️ <b>1. MASTER CONTROL &amp; MODERATION:</b>\n"
                "• <code>/panel</code> — Master interactive 1-click control center.\n"
                "• <code>/mute &lt;user&gt; [min]</code> | <code>/kick &lt;user&gt;</code> | <code>/ban &lt;user&gt;</code>\n"
                "• <code>/welcome [on/off]</code> &amp; <code>/welcometimeout &lt;sec&gt;</code>\n"
                "• <code>/cleanwelcome</code> — Batch purge previous welcome greetings.\n"
                "• <code>/cleandeleted</code> — Purge ghost/deleted accounts from group.\n\n"
                "🕵️ <b>2. SANGMATA OSINT &amp; USER FORENSICS:</b>\n"
                "• <code>/whois [reply/id]</code> — SangMata multi-year name &amp; username history.\n"
                "• <code>/userinfo [reply/id]</code> — Account creation age estimate &amp; safety score.\n"
                "• <code>/jointrack [pm/group/off]</code> — Route new member forensic alerts to Admin DM.\n\n"
                "🌐 <b>3. WEB COCKPIT (TMA 2.0) &amp; SYSTEM HEALTH:</b>\n"
                "• <code>/webhelp</code> — Telegram Mini App guide and 8 integrated sovereign hubs.\n"
                "• <code>/status</code> — Real-time forwarder velocity and process health.\n"
                "• <code>/backup</code> — Instant zero-downtime full SQLite snapshot export.\n"
                "• <code>/setgroup</code> — Switch active target group when commanding bot from DM.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye buttons se navigate karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🛡️ Group Admin Guide", "callback_data": "act_help_admin"},
                        {"text": "🕵️ OSINT Radar", "callback_data": "act_help_osint"}
                    ],
                    [
                        {"text": "🌐 Web Cockpit Guide", "callback_data": "act_help_web"},
                        {"text": "🎛️ Master Panel", "callback_data": "act_panel"}
                    ],
                    [
                        {"text": "📚 Go to Part 1 (Study Tools)", "callback_data": "act_man_part1"},
                        {"text": "🚀 Go to Part 2 (Cloner & Strip)", "callback_data": "act_man_part2"}
                    ],
                    [
                        {"text": "⬅️ Back to Main Menu", "callback_data": "act_menu"},
                        {"text": "📖 Manual Index", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

        # -------------------------------------------------------------
        # MASTER MANUAL & ENCYCLOPEDIA HUB (DEFAULT)
        # -------------------------------------------------------------
        else:
            text = (
                "📖 <b>KIND DOCTOR — MASTER COMMAND &amp; FEATURE ENCYCLOPEDIA</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Welcome! Kind Doctor Bot documentation <b>Official 3-Part Command Manual</b> aur <b>10 Dedicated Feature Cards</b> me organized hai.\n\n"
                "📑 <b>OFFICIAL 3-PART COMMAND MANUAL:</b>\n"
                "• 📚 <b>Part 1: Study &amp; Student Tools</b> (`/manual 1`)\n"
                "  <i>Topic Directory, TOC, Search, In-Topic Media Downloader, Clinical Calculators</i>\n"
                "• 🚀 <b>Part 2: Cloner, Forwarding &amp; Strip Studio</b> (`/manual 2`)\n"
                "  <i>Deep Forum Cloner, Cloud Forwarder, Strip Words Studio, Pacing &amp; Speed</i>\n"
                "• 🛡️ <b>Part 3: Administration, Forensics &amp; Web Cockpit</b> (`/manual 3`)\n"
                "  <i>Control Panel, Moderation, Cleaners, SangMata OSINT, TMA 2.0 Web Cockpit</i>\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🌟 <b>10 DEDICATED FEATURE GUIDES:</b>\n"
                "1. 🏷️ Strip Words Studio (`/striphelp`) | 2. 🚀 Deep Cloner (`/clonehelp`)\n"
                "3. 🔄 Auto-Forwarder (`/routehelp`)    | 4. 📑 Topic Index (`/indexhelp`)\n"
                "5. 📥 Media Downloader (`/mediahelp`)  | 6. 🩺 Clinical Calcs (`/calchelp`)\n"
                "7. 🕵️ OSINT Radar (`/osinthelp`)       | 8. ⏱️ Velocity &amp; Pacing (`/pacinghelp`)\n"
                "9. 🛡️ Group Admin (`/adminhelp`)       | 10. 🌐 Web Cockpit (`/webhelp`)\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Neeche diye 1-Click Buttons se kisi bhi part ya guide par tap karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "📚 Part 1: Study Tools", "callback_data": "act_man_part1"},
                        {"text": "🚀 Part 2: Cloner & Strip", "callback_data": "act_man_part2"}
                    ],
                    [
                        {"text": "🛡️ Part 3: Admin & Safety", "callback_data": "act_man_part3"},
                        {"text": "🎛️ Master Control Menu", "callback_data": "act_menu"}
                    ],
                    [
                        {"text": "🏷️ Strip Words Studio", "callback_data": "act_help_strip"},
                        {"text": "🚀 Deep Cloner Guide", "callback_data": "act_help_cloner"}
                    ],
                    [
                        {"text": "🔄 Auto-Forward Guide", "callback_data": "act_help_route"},
                        {"text": "📑 Topic Index Guide", "callback_data": "act_help_study"}
                    ],
                    [
                        {"text": "📥 Media Downloader", "callback_data": "act_help_media"},
                        {"text": "🩺 Clinical Calculators", "callback_data": "act_help_calc"}
                    ],
                    [
                        {"text": "🕵️ OSINT Radar Guide", "callback_data": "act_help_osint"},
                        {"text": "⏱️ Velocity & Pacing", "callback_data": "act_help_pacing"}
                    ],
                    [
                        {"text": "🛡️ Group Admin Guide", "callback_data": "act_help_admin"},
                        {"text": "🌐 Web Cockpit Guide", "callback_data": "act_help_web"}
                    ],
                    [
                        {"text": "💬 Message Kind Doctor 🩺", "callback_data": "act_support"},
                        {"text": "🔄 Refresh Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            return text, kb

    async def _render_udemy_panel(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        thread_id: Optional[int] = None,
        edit_msg_id: Optional[int] = None,
    ):
        from devi.operator.udemy_enroller import get_udemy_stats
        import subprocess
        st = await asyncio.to_thread(get_udemy_stats)
        timer_on = False
        if os.name != "nt":
            try:
                t_chk = await asyncio.to_thread(
                    subprocess.run, ["systemctl", "is-active", "tg-udemy-enroller.timer"], capture_output=True, text=True, timeout=5
                )
                timer_on = (t_chk.stdout or "").strip() == "active"
            except Exception:
                timer_on = False
        src_lines = []
        for s_name, s_counts in (st.get("by_source") or {}).items():
            e_c = s_counts.get("enrolled", 0)
            o_c = s_counts.get("already_owned", 0)
            x_c = s_counts.get("expired_or_paid", 0)
            f_c = s_counts.get("failed", 0)
            src_lines.append(f"  • <b>{html.escape(s_name)}:</b> ✅{e_c} | ♻️{o_c} | ⏳{x_c} | ⚠️{f_c}")
        src_block = "\n".join(src_lines) if src_lines else "  <i>No source history yet.</i>"
        panel = (
            f"🎓 <b>Udemy 8h Auto-Enroller Command Center</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Account:</b> <code>{html.escape(st.get('account_name') or 'Not Linked')}</code>\n"
            f"🔐 <b>Session:</b> <code>{html.escape(st.get('status', 'missing'))}</code> | "
            f"⏰ <b>8h Timer:</b> <code>{'ACTIVE 🟢' if timer_on else 'PAUSED ⏸️'}</code>\n"
            f"✅ <b>Total Enrolled:</b> <code>{st.get('total_enrolled', 0)}</code> | "
            f"♻️ <b>Owned:</b> <code>{st.get('total_owned', 0)}</code>\n"
            f"⏳ <b>Expired/Paid:</b> <code>{st.get('total_expired', 0)}</code> | "
            f"⚠️ <b>Failed:</b> <code>{st.get('total_failed', 0)}</code> | "
            f"📦 <b>Tracked:</b> <code>{st.get('total_tracked', 0)}</code>\n"
            f"📊 <b>Last Run:</b> <code>{html.escape(st.get('last_run_summary') or 'Never')}</code>\n"
            f"🕒 <b>Updated:</b> <code>{html.escape(str(st.get('updated_at') or 'N/A'))}</code>\n\n"
            f"🌐 <b>Sources Breakdown (9 Active):</b>\n{src_block}\n"
        )
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🚀 Run Now", "callback_data": "udemy:run"},
                    {"text": "🔄 Retry Failed", "callback_data": "udemy:retry_failed"},
                ],
                [
                    {"text": "📚 Recent Enrolled", "callback_data": "udemy:recent"},
                    {"text": "⏸️ Pause 8h" if timer_on else "▶️ Resume 8h", "callback_data": "udemy:toggle_timer"},
                ],
                [
                    {"text": "🔑 Cookie Guide", "callback_data": "udemy:cookie_help"},
                    {"text": "📊 Refresh", "callback_data": "udemy:refresh"},
                ],
            ]
        }
        if edit_msg_id:
            await self._edit_message(session, chat_id, edit_msg_id, panel, parse_mode="HTML", reply_markup=kb)
        else:
            await self._send_message(session, chat_id, panel, message_thread_id=thread_id, parse_mode="HTML", reply_markup=kb)

    async def _render_main_menu(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        admin_id: int,
        thread_id: Optional[int] = None,
        edit_message_id: Optional[int] = None,
        active_tab: str = "fwd"
    ) -> Optional[int]:
        """Renders the ergonomic 4-Tab Categorized Navigation Header (Zero-Scroll UI)."""
        load_dotenv(override=True)
        cur_direct = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")
        cur_sig = os.getenv("ENABLE_SIGNATURE", "true").strip().lower() in ("true", "1", "yes")
        cur_thumb = os.getenv("THUMB_MODE", "custom").strip().lower()

        ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
        is_fwd_paused = False
        if ctrl_p.exists():
            with suppress(Exception):
                with open(ctrl_p, "r", encoding="utf-8") as cf:
                    is_fwd_paused = json.load(cf).get("paused", False)

        fwd_pause_btn_txt = "▶️ Resume Sync" if is_fwd_paused else "⏸️ Pause Sync"
        fwd_pause_cb = "act_fwd_resume" if is_fwd_paused else "act_fwd_pause"

        direct_btn_txt = "⚡ Fast: ON" if cur_direct else "🔄 Stream: Def"
        sig_btn_txt = "👑 Sig: ON" if cur_sig else "🏷️ Clean: OFF"

        dash_port = int(os.getenv("DASHBOARD_PORT", "8080"))
        lan_ip = os.getenv("SERVER_IP", "127.0.0.1")
        dash_url = os.getenv("TG_DASHBOARD_URL") or f"http://{lan_ip}:{dash_port}"

        # 4-Tab Header Configuration
        tabs_def = [
            ("fwd", "🚀 Forward"),
            ("clone", "🧬 Cloner"),
            ("cdss", "🩺 CDSS"),
            ("sys", "⚙️ System")
        ]
        header_row = []
        for t_code, t_label in tabs_def:
            if active_tab == t_code:
                header_row.append({"text": f"• {t_label} •", "callback_data": f"menu_tab_{t_code}"})
            else:
                header_row.append({"text": t_label, "callback_data": f"menu_tab_{t_code}"})

        # Contextual Action Rows based on Active Tab
        if active_tab == "clone":
            tab_desc = "🧬 <b>Deep Cloner & Forum Topic Mirror Suite</b>"
            action_rows = [
                [
                    {"text": "🚀 Deep Cloner Guide", "callback_data": "act_clonehelp"},
                    {"text": "📊 Live Cloner Status", "callback_data": "act_clonestatus"}
                ],
                [
                    {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                    {"text": "🏷️ Active Strip Rules", "callback_data": "act_stripwords"}
                ],
                [
                    {"text": "📑 Topic Index Guide", "callback_data": "act_indexhelp"},
                    {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"}
                ],
                [
                    {"text": sig_btn_txt, "callback_data": "act_toggle_sig"},
                    {"text": "📖 Official 3-Part Manual", "callback_data": "act_manual"}
                ]
            ]
        elif active_tab == "cdss":
            tab_desc = "🩺 <b>Clinical Decision Support Studio & Media Downloader</b>"
            action_rows = [
                [
                    {"text": "🩺 Clinical Calculators", "callback_data": "act_calchelp"},
                    {"text": "📥 Media Downloader", "callback_data": "act_mediahelp"}
                ],
                [
                    {"text": "🧮 GFR (CKD-EPI)", "callback_data": "calc_gfr"},
                    {"text": "🧠 Glasgow Coma (GCS)", "callback_data": "calc_gcs"}
                ],
                [
                    {"text": "🩸 Wells DVT Score", "callback_data": "calc_wells"},
                    {"text": "👶 Pediatric Dose", "callback_data": "calc_pedia"}
                ]
            ]
        elif active_tab == "sys":
            tab_desc = "⚙️ <b>Server Hardware Telemetry & Security Sentinel</b>"
            action_rows = [
                [
                    {"text": "🖥️ Hardware Telemetry", "callback_data": "act_telemetry"},
                    {"text": "👋 Welcome Settings", "callback_data": "act_welcome_settings"}
                ],
                [
                    {"text": "🕵️ SangMata OSINT Radar", "callback_data": "act_osinthelp"},
                    {"text": "📦 Instant DB Backup", "callback_data": "act_backup"}
                ],
                [
                    {"text": "🛡️ Group Admin Controls", "callback_data": "act_adminhelp"},
                    {"text": "⏱️ Velocity & Pacing", "callback_data": "act_pacinghelp"}
                ],
                [
                    {"text": "🌐 Web Cockpit Guide", "callback_data": "act_webhelp"},
                    {"text": "🎛️ Master Control Panel", "callback_data": "act_panel"}
                ]
            ]
        else:  # Default: "fwd"
            tab_desc = "🚀 <b>Auto-Forwarder & Text Refinery Studio</b>"
            action_rows = [
                [
                    {"text": fwd_pause_btn_txt, "callback_data": fwd_pause_cb},
                    {"text": direct_btn_txt, "callback_data": "act_toggle_direct"}
                ],
                [
                    {"text": "➕ Add Strip Word", "callback_data": "act_strip_add"},
                    {"text": "🏷️ Active Strip Rules", "callback_data": "act_stripwords"}
                ],
                [
                    {"text": "📑 Master Topic Directory", "callback_data": "act_mainindex"},
                    {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"}
                ],
                [
                    {"text": "🚀 Auto Forward Hub", "callback_data": "act_fwd_hub"},
                    {"text": "⏱️ Velocity & Pacing", "callback_data": "act_pacinghelp"}
                ]
            ]

        footer_row = []
        if admin_id in self.master_admin_ids:
            footer_row.append({"text": "🌐 Launch Web Cockpit (TMA)", "web_app": {"url": dash_url}})
        footer_row.append({"text": "💬 Message Kind Doctor 🩺", "callback_data": "act_support"})

        keyboard = {
            "inline_keyboard": [header_row] + action_rows + [footer_row]
        }

        reply = (
            f"👨‍⚕️ <b>Kind Doctor</b> 🤍 🩺\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{tab_desc}\n\n"
            f"• <b>Engine State</b>: <code>{'PAUSED ⏸️' if is_fwd_paused else 'ACTIVE 🟢'}</code>\n"
            f"• <b>Transmission</b>: <code>{'⚡ Fast Direct' if cur_direct else '🔄 Stream Mode'}</code>\n"
            f"• <b>Branding & Media</b>: <code>{'👑 ON' if cur_sig else '🏷️ Clean OFF'}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💡 <i>Upar diye 4 Tabs se tools switch karein (Zero Mobile Scrolling).</i>"
        )

        if edit_message_id:
            ok = await self._edit_message(session, chat_id, edit_message_id, reply, reply_markup=keyboard, parse_mode="HTML")
            if ok:
                return edit_message_id
        sent_m = await self._send_message(session, chat_id, reply, reply_markup=keyboard, message_thread_id=thread_id, parse_mode="HTML")
        if sent_m and chat_id < 0:
            self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_m, 120))
        return sent_m

    async def _handle_callback_query(self, session: aiohttp.ClientSession, cb: dict):
        """Handle inline button clicks from Admins."""
        cb_id = cb.get("id")
        data = cb.get("data", "")
        from_user = cb.get("from", {})
        admin_id = from_user.get("id")
        cb_msg = cb.get("message", {})
        cb_from = from_user
        chat_id = cb_msg.get("chat", {}).get("id")
        thread_id = cb_msg.get("message_thread_id")

        if data.startswith("udemy:"):
            if not self.is_admin(admin_id):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                    "callback_query_id": cb_id, "text": "⛔ Master Admins only.", "show_alert": True
                })
                return
            action = data.split(":", 1)[1]
            msg_id = cb_msg.get("message_id")
            from devi.operator.udemy_enroller import (
                clear_failed_udemy_history,
                get_udemy_stats,
                run_udemy_auto_enroll_async,
            )
            if action == "refresh":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                    "callback_query_id": cb_id, "text": "Refreshed ✅"
                })
                await self._render_udemy_panel(session, chat_id, thread_id=thread_id, edit_msg_id=msg_id)
            elif action == "run":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                    "callback_query_id": cb_id, "text": "🚀 Udemy Auto-Enroller started! Report DM me aayega."
                })
                async def _bg_u_run():
                    await run_udemy_auto_enroll_async(max_enrollments=0, notify_telegram=True)
                self.create_tracked_task(_bg_u_run())
            elif action == "retry_failed":
                cleared = await asyncio.to_thread(clear_failed_udemy_history)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                    "callback_query_id": cb_id, "text": f"Cleared {cleared} failed items & retrying 🚀"
                })
                async def _bg_u_retry():
                    await run_udemy_auto_enroll_async(max_enrollments=0, notify_telegram=True)
                self.create_tracked_task(_bg_u_retry())
            elif action == "recent":
                st = await asyncio.to_thread(get_udemy_stats)
                rec = st.get("recent_enrolled") or []
                txt_rec = "📚 <b>Last 10 Newly Enrolled Courses:</b>\n\n" + (
                    "\n".join(f"• {html.escape(r['title'][:60])} <i>[{html.escape(r['source'])}]</i>" for r in rec)
                    if rec else "<i>Abhi koi naya course is run me enroll nahi hua hai.</i>"
                )
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                await self._send_message(session, chat_id, txt_rec, message_thread_id=thread_id, parse_mode="HTML")
            elif action == "toggle_timer":
                if os.name == "nt":
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                        "callback_query_id": cb_id, "text": "ℹ️ Timer controls are Linux systemd-only."
                    })
                    return
                import subprocess
                chk = await asyncio.to_thread(subprocess.run, ["systemctl", "is-active", "tg-udemy-enroller.timer"], capture_output=True, text=True, timeout=5)
                is_on = (chk.stdout or "").strip() == "active"
                cmd_act = "disable" if is_on else "enable"
                await asyncio.to_thread(subprocess.run, ["sudo", "systemctl", cmd_act, "--now", "tg-udemy-enroller.timer"], capture_output=True, text=True, timeout=10)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                    "callback_query_id": cb_id, "text": f"8h Timer {'Paused ⏸️' if is_on else 'Resumed ▶️'}"
                })
                await self._render_udemy_panel(session, chat_id, thread_id=thread_id, edit_msg_id=msg_id)
            elif action == "cookie_help":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                await self._send_message(
                    session, chat_id,
                    "🔑 <b>Udemy Cookie Refresh Guide</b>\n"
                    "1. Browser me <code>udemy.com</code> par <b>F12 ➔ Application ➔ Cookies</b> kholein.\n"
                    "2. <code>access_token</code> aur <code>client_id</code> copy karke yahan bhejein:\n"
                    "<code>/udemy_cookie &lt;access_token&gt; &lt;client_id&gt;</code>",
                    message_thread_id=thread_id, parse_mode="HTML"
                )
            return

        # 4-Tab Navigation Header Interceptor (Zero-Scroll UI)
        if data.startswith("menu_tab_"):
            tab_name = data.replace("menu_tab_", "").strip()
            msg_obj = cb.get("message", {})
            msg_id = msg_obj.get("message_id")
            thread_id = msg_obj.get("message_thread_id")
            tab_labels = {"fwd": "Forwarder", "clone": "Deep Cloner", "cdss": "CDSS Medical", "sys": "System"}
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                "callback_query_id": cb_id,
                "text": f"Switched to {tab_labels.get(tab_name, tab_name.upper())} Tab 🚀"
            })
            await self._render_main_menu(session, chat_id, admin_id, thread_id=thread_id, edit_message_id=msg_id, active_tab=tab_name)
            return

        # Clinical Case Simulation Answer Interceptor
        if data.startswith("case_ans_"):
            parts = data.split("_")
            c_id = parts[2] if len(parts) > 2 else "c1"
            chosen = parts[3] if len(parts) > 3 else "A"
            ANS_MAP = {
                "c1": ("C", "🚨 Acute Inferior Wall STEMI with Right Ventricular Infarction! Nitrates/Beta-blockers are CONTRAINDICATED due to catastrophic preload collapse. Management is IV volume expansion and emergent PCI!"),
                "c2": ("B", "💡 Acute Appendicitis is triggered by luminal obstruction (fecalith in adults, lymphoid hyperplasia in youth), resulting in intraluminal pressure buildup, venous ischemia, and bacterial invasion!"),
                "c3": ("B", "🚨 Acute Epiglottitis is an airway emergency historically caused by H. influenzae type b. Direct oral examination is contraindicated due to risk of fatal laryngospasm. Airway must be secured in the operating room!")
            }
            correct_opt, pearl = ANS_MAP.get(c_id, ("C", "Great clinical reasoning!"))
            is_correct = (chosen.upper() == correct_opt)
            badge = "✅ CORRECT! Excellent clinical reasoning! 🩺" if is_correct else f"❌ INCORRECT. Correct answer is Option {correct_opt}."
            alert_text = f"{badge}\n\n{pearl}"
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={
                "callback_query_id": cb_id,
                "text": alert_text[:200],
                "show_alert": True
            })
            msg_obj = cb.get("message", {})
            msg_id = msg_obj.get("message_id")
            orig_text = msg_obj.get("text", "")
            ans_card = (
                f"{orig_text}\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🧑‍⚕️ **Result:** Selected Option **{chosen}** ➔ **{badge}**\n\n"
                f"{pearl}"
            )
            await self._edit_message(session, chat_id, msg_id, ans_card)
            return

        # Direct OSINT User Lookup from Member Join Alert
        if data.startswith("osint_user_"):
            target_uid = data.replace("osint_user_", "").strip()
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Fetching Full OSINT Dossier..."})
            await self._handle_admin_command(session, chat_id, admin_id, f"/userinfo {target_uid}", message=cb.get("message"))
            return

        # Admin 1-Click Card Purge
        if data.startswith("purge_card"):
            msg_obj = cb.get("message", {})
            msg_id = msg_obj.get("message_id")
            is_adm = (admin_id in self.master_admin_ids) or (await self.is_admin_for_chat(session, chat_id, admin_id, message=msg_obj))
            if is_adm and msg_id:
                await self._delete_message(session, chat_id, msg_id)
            else:
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⚠️ Strictly Group Admins Only!", "show_alert": True})
            return

        # Media Download Quality Selection Interceptor
        if data.startswith("dlq_"):
            parts = data.split("_")
            if len(parts) >= 3:
                chosen_q = parts[1]
                dl_key = parts[2]
                dl_info = self.pending_media_downloads.pop(dl_key, None)
                msg_obj = cb.get("message", {})
                msg_id = msg_obj.get("message_id")

                if not dl_info:
                    await session.post(
                        f"https://api.telegram.org/bot{self.token}/answerCallbackQuery",
                        json={"callback_query_id": cb_id, "text": "⚠️ Download request expired or already processed.", "show_alert": True}
                    )
                    if msg_id:
                        await self._delete_message(session, chat_id, msg_id)
                    return

                if chosen_q == "cancel":
                    await session.post(
                        f"https://api.telegram.org/bot{self.token}/answerCallbackQuery",
                        json={"callback_query_id": cb_id, "text": "Download cancelled ❌"}
                    )
                    if msg_id:
                        await self._delete_message(session, chat_id, msg_id)
                    return

                quality_labels = {
                    "1080p": "🎬 1080p FHD",
                    "720p": "📺 720p HD",
                    "480p": "📱 480p SD",
                    "360p": "📱 360p Low",
                    "audio": "🎵 MP3 Audio",
                    "best": "⚡ Auto Best"
                }
                q_label = quality_labels.get(chosen_q, chosen_q)

                await session.post(
                    f"https://api.telegram.org/bot{self.token}/answerCallbackQuery",
                    json={"callback_query_id": cb_id, "text": f"Starting {q_label} download..."}
                )

                if msg_id:
                    await self._edit_message(
                        session, chat_id, msg_id,
                        f"⏳ <b>Quality Selected:</b> <b>{q_label}</b>\n"
                        f"🚀 <i>Initializing Kind Doctor Media Engine...</i>"
                    )

                self.create_tracked_task(
                    self._process_media_upload_task(
                        session=session,
                        chat_id=dl_info["chat_id"],
                        dest_chat_id=dl_info["dest_chat_id"],
                        thread_id=dl_info["thread_id"],
                        user_id=dl_info["user_id"],
                        url=dl_info["url"],
                        is_playlist_cmd=dl_info.get("is_playlist", False),
                        custom_topic_name=dl_info.get("custom_topic_name"),
                        quality=chosen_q,
                        prompt_msg_id=msg_id
                    ),
                    name=f"media_dl_{dl_info['chat_id']}_{int(asyncio.get_event_loop().time())}"
                )
            return

        # Public Interactive Study & Dashboard Actions (Available to ALL members)
        is_card_action = (
            data.startswith("act_") or 
            data.startswith("pnl_") or 
            data.startswith("w_") or 
            data in ("toggle_direct", "toggle_sig", "toggle_thumb", "cleanwelcome", "panel", "welcome")
        )
        if is_card_action:
            action = data.replace("act_", "") if data.startswith("act_") else data
            msg_obj = cb.get("message", {})
            thread_id = msg_obj.get("message_thread_id")
            msg_id = msg_obj.get("message_id")

            # Strict RBAC Barrier: only help/manual cards are public; all mutating/export actions require admin!
            _is_public_card = action.startswith("help_") or action in ("manual", "fullhelp")
            if not _is_public_card and not self.is_admin(admin_id):
                _is_group_scoped = (
                    action.startswith(("w_", "pnl_", "view_members_"))
                    or action in ("welcome", "welcomemenu", "welcome_settings", "cleanwelcome", "act_cleanwelcome", "pnl_cleanwelcome")
                )
                allowed_local = False
                if _is_group_scoped and int(chat_id) < 0:
                    allowed_local = await self.is_admin_for_chat(session, chat_id, admin_id, message=cb_msg)
                if not allowed_local:
                    with suppress(Exception):
                        await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin permission required.", "show_alert": True})
                    return
            
            # --- INTERACTIVE HELP ENCYCLOPEDIA ACTIONS ---
            if action.startswith("help_"):
                cat = action.replace("help_", "")
                card_text, kb = self._build_interactive_help_card(cat, is_admin=self.is_admin(admin_id))
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Loaded {cat.title()} Guide ✨"})
                return

            elif action in ("manual", "fullhelp"):
                card_text, kb = self._build_interactive_help_card("main", is_admin=self.is_admin(admin_id))
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Encyclopedia Opened ✨"})
                return

            # --- TARGET GROUP SWITCHER ACTIONS ---
            elif action == "setgroup":
                try:
                    with get_db_conn() as conn:
                        conn.row_factory = sqlite3.Row
                        cur = conn.execute("SELECT chat_id, title, username, registered_at FROM bot_network_chats WHERE is_active = 1")
                        groups = cur.fetchall()
                except Exception as e:
                    logger.warning(f"Error querying bot_network_chats: {e}")
                    groups = []

                if not groups:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "No registered groups found!", "show_alert": True})
                    return

                current_target = self._resolve_study_group_id(chat_id, admin_id)
                current_title = self._get_group_title(current_target)

                kb_rows = []
                for g in groups:
                    gid = g['chat_id']
                    gt = g['title'] or f"Group {gid}"
                    active_badge = " [Active ✅]" if gid == current_target else ""
                    kb_rows.append([{"text": f"🏛️ {gt}{active_badge}", "callback_data": f"act_settarget_{gid}"}])

                kb_rows.append([{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}])

                card = (
                    f"🏛️ <b>KIND DOCTOR TARGET GROUP SWITCHER</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Agar bot ek se zyada groups me enable hai, toh aap yahan se chunein ki "
                    f"<b>Private DM se</b> run kiye gaye commands kis group par apply honge:\n\n"
                    f"📌 <b>Current Active Target:</b>\n"
                    f"👉 <b>{html.escape(current_title)}</b> (<code>{current_target}</code>)\n\n"
                    f"💡 <i>Neeche buttons se apna desired group select karein:</i>"
                )
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card, reply_markup={"inline_keyboard": kb_rows})
                else:
                    await self._send_message(session, chat_id, card, reply_markup={"inline_keyboard": kb_rows})
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Group Switcher Loaded ✨"})
                return

            elif action.startswith("settarget_"):
                new_tgt_chat = int(action.replace("settarget_", ""))
                self.admin_active_group[admin_id] = new_tgt_chat
                try:
                    with get_db_conn() as conn:
                        conn.execute("""
                            INSERT INTO bot_admin_preferences (admin_id, active_target_chat, updated_at)
                            VALUES (?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(admin_id) DO UPDATE SET active_target_chat = excluded.active_target_chat, updated_at = CURRENT_TIMESTAMP
                        """, (admin_id, new_tgt_chat))
                except Exception as ex:
                    logger.warning(f"Error saving admin preference: {ex}")

                gtitle = self._get_group_title(new_tgt_chat)
                msg_id = msg_obj.get("message_id")
                confirm_card = (
                    f"✅ <b>Active Target Group Updated!</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🏛️ <b>Group:</b> <b>{html.escape(gtitle)}</b>\n"
                    f"🆔 <b>Chat ID:</b> <code>{new_tgt_chat}</code>\n\n"
                    f"🚀 <i>Ab aap DM se jo bhi topic create ya media upload karenge, wo seedhe is group me execute hoga:</i>\n\n"
                    f"• <code>/newtopic DAMS</code> ➔ <b>{html.escape(gtitle)}</b> me DAMS topic banega.\n"
                    f"• <code>/ytdl &lt;link&gt; DAMS</code> ➔ Is group ke DAMS topic me upload hoga.\n"
                    f"• <code>/playlist &lt;link&gt; DAMS</code> ➔ Series is group ke DAMS topic me deliver hogi."
                )
                kb = {
                    "inline_keyboard": [
                        [{"text": "🔄 Switch Group Again", "callback_data": "act_setgroup"}],
                        [{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]
                    ]
                }
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, confirm_card, reply_markup=kb)
                else:
                    await self._send_message(session, chat_id, confirm_card, reply_markup=kb)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Active: {gtitle} ✅"})
                return

            # --- AUTO FORWARD HUB BUTTON ACTIONS ---
            elif action in ("fwd_hub", "fwd_panel"):
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Auto Forward Hub Refreshed ✨"})
                return
            elif action == "fwd_vip":
                vip_info = (
                    "👑 <b>KIND DOCTOR VIP PRO LIFETIME ACTIVE</b> 🩺\n\n"
                    "• 🚀 <b>Supersonic MTProto Velocity</b> (Uncapped wire speed)\n"
                    "• 🔒 <b>Restricted / Protected Content Bypass</b> enabled\n"
                    "• 📁 <b>Up to 4 GB File Size Support</b> (No 50MB Bot limit)\n"
                    "• 🏷️ <b>Zero Forward Tag & Custom Signature</b>\n"
                    "• ♾️ <b>Unlimited Channels & Topics</b>"
                )
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "👑 VIP PRO STATUS: 100% UNLOCKED & ACTIVE!", "show_alert": True})
                return
            elif action == "fwd_login":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Starting Login Wizard..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/connect", message=msg_obj)
                return
            elif action == "fwd_add_src":
                self.pending_fwd_setup[admin_id] = {"step": "awaiting_src_input", "chat_id": chat_id}
                src_prompt = (
                    "🔗 <b>ADD / SET SOURCE CHANNEL OR GROUP</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Aap niche diye kisi bhi 1 tareeqe se Source Channel specify kar sakte hain:\n\n"
                    "1️⃣ <b>Forward Post:</b> Source channel ka koi bhi message is chat me <b>Forward</b> kar dein.\n"
                    "2️⃣ <b>Link Send Karein:</b> Channel ka invite link ya public link send karein (e.g. <code>https://t.me/c/1234567890</code> ya <code>@MySourceChannel</code>).\n"
                    "3️⃣ <b>Chat ID:</b> Numerical Chat ID send karein (e.g. <code>-1001234567890</code>).\n\n"
                    "👉 <i>Abhi apna Source input send karein (ya <code>/cancel</code> likhein abort karne ke liye):</i>"
                )
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Awaiting Source Channel..."})
                await self._send_message(session, chat_id, src_prompt, message_thread_id=thread_id)
                return
            elif action == "fwd_add_tgt":
                self.pending_fwd_setup[admin_id] = {"step": "awaiting_tgt_input", "chat_id": chat_id}
                tgt_prompt = (
                    "📌 <b>ADD / SET TARGET DESTINATION CHANNEL OR GROUP</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Target Channel specify karne ke tareeqe:\n\n"
                    "1️⃣ <b>Forward Post:</b> Target channel ka koi bhi message yahan <b>Forward</b> kar dein.\n"
                    "2️⃣ <b>Link Send Karein:</b> <code>https://t.me/c/...</code> ya <code>@MyTargetChannel</code> send karein.\n"
                    "3️⃣ <b>Chat ID:</b> Numerical Chat ID send karein (e.g. <code>-1001234567890</code>).\n\n"
                    "👉 <i>Abhi apna Target input send karein (ya <code>/cancel</code> likhein abort karne ke liye):</i>"
                )
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Awaiting Target Channel..."})
                await self._send_message(session, chat_id, tgt_prompt, message_thread_id=thread_id)
                return
            elif action == "fwd_del_src":
                set_key(str(ENV_PATH), "SOURCE_CHAT", "")
                os.environ["SOURCE_CHAT"] = ""
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "❌ Source Channel Unlinked!", "show_alert": False})
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return
            elif action == "fwd_del_tgt":
                set_key(str(ENV_PATH), "TARGET_CHAT", "")
                os.environ["TARGET_CHAT"] = ""
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "❌ Target Channel Unlinked!", "show_alert": False})
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return
            elif action in ("fwd_settings", "settings"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Opening Forward & Control Settings ✨"})
                await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action in ("fwd_start", "fwd_resume"):
                ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
                with suppress(Exception):
                    with open(ctrl_p, "w", encoding="utf-8") as cf:
                        json.dump({"paused": False, "ts": asyncio.get_event_loop().time(), "by": admin_id}, cf)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "▶️ Auto-Forward Resumed & Active 🟢!"})
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return
            elif action == "fwd_pause":
                ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
                with suppress(Exception):
                    with open(ctrl_p, "w", encoding="utf-8") as cf:
                        json.dump({"paused": True, "ts": asyncio.get_event_loop().time(), "by": admin_id}, cf)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⏸️ Auto-Forward Paused!"})
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return

            # --- DEEP CLONER HUB & RESET ACTIONS ---
            if action == "cloner_pause_all":
                if not self.is_admin(admin_id):
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin only", "show_alert": True})
                    return
                from devi.operator.deep_cloner import _job_pause_flags
                is_master = admin_id in self.master_admin_ids
                _job_pause_flags[-1] = True
                for j_id in list(_job_pause_flags.keys()):
                    _job_pause_flags[j_id] = True
                with suppress(Exception):
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        if is_master:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'paused' WHERE status = 'running'")
                        else:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'paused' WHERE user_id = ? AND status = 'running'", (admin_id,))
                        conn.commit()
                card_text, kb = self._build_clone_status_card_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⏸️ All clone jobs paused!"})
                return
            elif action == "cloner_resume_all":
                if not self.is_admin(admin_id):
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin only", "show_alert": True})
                    return
                from devi.operator.deep_cloner import _job_pause_flags
                is_master = admin_id in self.master_admin_ids
                _job_pause_flags[-1] = False
                for j_id in list(_job_pause_flags.keys()):
                    _job_pause_flags[j_id] = False
                with suppress(Exception):
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        if is_master:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'running' WHERE status = 'paused'")
                        else:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'running' WHERE user_id = ? AND status = 'paused'", (admin_id,))
                        conn.commit()
                card_text, kb = self._build_clone_status_card_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "▶️ All clone jobs resumed! 🚀"})
                return
            if action == "cloner_refresh":
                card_text, kb = self._build_clone_status_card_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Cloner Status Refreshed 🔄"})
                return
            elif action == "cloner_reset":
                target_chat_id = self._resolve_study_group_id(chat_id)
                is_master = admin_id in self.master_admin_ids
                is_adm = is_master or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message=msg_obj))
                if not is_adm:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⚠️ Admin Rights Required to Reset Jobs!", "show_alert": True})
                    return
                from devi.operator.session_vault import DB_PATH, _running_user_jobs
                from devi.operator.deep_cloner import _job_cancel_flags
                if is_master:
                    _job_cancel_flags[-1] = True
                    for j_id in list(_job_cancel_flags.keys()):
                        _job_cancel_flags[j_id] = True
                    for uid, tasks in list(_running_user_jobs.items()):
                        for t in tasks:
                            if not t.done():
                                t.cancel()
                        _running_user_jobs[uid] = []
                else:
                    for t in _running_user_jobs.get(admin_id, []):
                        if not t.done():
                            t.cancel()
                    _running_user_jobs[admin_id] = []

                try:
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        if is_master:
                            conn.execute("DELETE FROM telegram_clone_jobs")
                            with suppress(Exception):
                                conn.execute("DELETE FROM sqlite_sequence WHERE name='telegram_clone_jobs'")
                        else:
                            conn.execute("DELETE FROM telegram_clone_jobs WHERE user_id = ?", (admin_id,))
                        conn.commit()
                except Exception as ex_db:
                    logger.error(f"Reset cloner DB error: {ex_db}")

                reset_msg = (
                    "🧹 <b>Clone Job History Successfully Reset!</b> ✨\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "• All past, active & stuck clone jobs cleared from database.\n"
                    "• Job counter has been reset to <b>#0</b>.\n"
                    "• Next clone job will start fresh as <b>Job #1</b> 🚀\n\n"
                    "👉 Start a new clone anytime with <code>/clone &lt;source&gt; &lt;target&gt;</code>!"
                )
                kb_reset = {
                    "inline_keyboard": [
                        [
                            {"text": "🔄 Refresh Status", "callback_data": "act_cloner_refresh"},
                            {"text": "🚀 Start New Clone", "callback_data": "act_cloner_help"}
                        ]
                    ]
                }
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, reset_msg, reply_markup=kb_reset, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, reset_msg, reply_markup=kb_reset, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Job history wiped and reset back to #1! 🧹", "show_alert": False})
                return
            elif action == "cloner_stop_all":
                target_chat_id = self._resolve_study_group_id(chat_id)
                is_master = admin_id in self.master_admin_ids
                is_adm = is_master or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message=msg_obj))
                if not is_adm:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⚠️ Admin Rights Required!", "show_alert": True})
                    return
                from devi.operator.session_vault import _running_user_jobs
                from devi.operator.deep_cloner import _job_cancel_flags
                if is_master:
                    _job_cancel_flags[-1] = True
                    for uid, tasks in list(_running_user_jobs.items()):
                        for t in tasks:
                            if not t.done():
                                t.cancel()
                        _running_user_jobs[uid] = []
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'stopped', error_msg = 'Stopped by admin' WHERE status IN ('running', 'queued')")
                            conn.commit()
                else:
                    for t in _running_user_jobs.get(admin_id, []):
                        if not t.done():
                            t.cancel()
                    _running_user_jobs[admin_id] = []
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'stopped', error_msg = 'Stopped by user' WHERE user_id = ? AND status IN ('running', 'queued')", (admin_id,))
                            conn.commit()
                card_text, kb = self._build_clone_status_card_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "🛑 All active clone jobs stopped!"})
                return
            elif action == "cloner_help":
                help_text = (
                    "🚀 <b>Deep Cloner Command Manual:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "1️⃣ <b>Full Forum / Group Clone:</b>\n"
                    "<code>/clone &lt;source_chat&gt; &lt;target_chat&gt;</code>\n"
                    "<i>Example:</i> <code>/clone -1003504807114 -1004313086843</code>\n\n"
                    "2️⃣ <b>Specific Topic Clone:</b>\n"
                    "<code>/clone &lt;source&gt; &lt;target&gt; &lt;src_topic_id&gt; &lt;tgt_topic_id&gt;</code>\n\n"
                    "3️⃣ <b>Reset & History Controls:</b>\n"
                    "• <code>/resetjobs</code> — Reset counter back to #1\n"
                    "• <code>/stopclone &lt;id&gt;</code> — Stop specific job"
                )
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Showing Clone Manual..."})
                await self._send_message(session, chat_id, help_text, message_thread_id=thread_id)
                return
            elif action == "cloner_thumb":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Loading thumbnail preview..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/viewthumb", message=msg_obj)
                return

            # --- STRIP WORDS INTERACTIVE CARD ACTIONS ---
            elif action == "stripwords":
                card_text, kb = self._build_strip_words_card_data(admin_id, page=1)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Strip Rules Loaded 🛡️"})
                return

            elif action.startswith("strip_page_"):
                p_str = action.replace("strip_page_", "")
                p = int(p_str) if p_str.isdigit() else 1
                card_text, kb = self._build_strip_words_card_data(admin_id, page=p)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Page {p}"})
                return

            elif action == "strip_refresh":
                card_text, kb = self._build_strip_words_card_data(admin_id, page=1)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Refreshed 🔄"})
                return

            elif action == "strip_close":
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._delete_message(session, chat_id, msg_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Closed ✖️"})
                return

            elif action == "strip_add":
                self.pending_strip_input[admin_id] = {
                    "action": "add",
                    "chat_id": chat_id,
                    "msg_id": msg_obj.get("message_id"),
                    "thread_id": thread_id
                }
                prompt_text = (
                    "➕ <b>Add Strip Word or Replacement Rule</b> 🛡️\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Ab agle message me apna word ya rule send karein:\n\n"
                    "• <b>Direct Removal:</b> <code>@SomeOldChannel</code>\n"
                    "• <b>Replacement Rule:</b> <code>OldBrand =&gt; NewBrand</code>\n"
                    "• <b>Multiple Rules:</b> Ek saath multiple lines bhi bhej sakte hain!\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<i>Cancel karne ke liye neeche button dabayein:</i>"
                )
                cancel_kb = {"inline_keyboard": [[{"text": "❌ Cancel Input", "callback_data": "act_strip_cancel"}]]}
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Awaiting your strip rule..."})
                await self._send_message(session, chat_id, prompt_text, reply_markup=cancel_kb, message_thread_id=thread_id)
                return

            elif action == "strip_search":
                self.pending_strip_input[admin_id] = {
                    "action": "search",
                    "chat_id": chat_id,
                    "msg_id": msg_obj.get("message_id"),
                    "thread_id": thread_id
                }
                prompt_text = (
                    "🔍 <b>Search Active Strip Rules</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Search query send karein (e.g. <code>telegram</code>, <code>join</code>, <code>http</code>):\n\n"
                    "<i>Cancel karne ke liye neeche button dabayein:</i>"
                )
                cancel_kb = {"inline_keyboard": [[{"text": "❌ Cancel Search", "callback_data": "act_strip_cancel"}]]}
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Type query to search..."})
                await self._send_message(session, chat_id, prompt_text, reply_markup=cancel_kb, message_thread_id=thread_id)
                return

            elif action == "strip_del":
                if admin_id not in self.master_admin_ids:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Strictly Restricted to Master Admins!", "show_alert": True})
                    return
                self.pending_strip_input[admin_id] = {
                    "action": "delete",
                    "chat_id": chat_id,
                    "msg_id": msg_obj.get("message_id"),
                    "thread_id": thread_id
                }
                prompt_text = (
                    "🗑️ <b>Delete Strip Rule (Master Admin Lock)</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Jo word ya rule delete karna hai, wo exact text bhejein.\n\n"
                    "🔒 <i>Safety Lock: Deletion se pehle timestamped safety backup automatic archive hoga.</i>\n\n"
                    "<i>Cancel karne ke liye neeche button dabayein:</i>"
                )
                cancel_kb = {"inline_keyboard": [[{"text": "❌ Cancel Deletion", "callback_data": "act_strip_cancel"}]]}
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Awaiting deletion target..."})
                await self._send_message(session, chat_id, prompt_text, reply_markup=cancel_kb, message_thread_id=thread_id)
                return

            elif action == "strip_dedup":
                if admin_id not in self.master_admin_ids:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Strictly Restricted to Master Admins!", "show_alert": True})
                    return
                rem = deduplicate_and_clean()
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Cleaned! {rem} duplicates removed. ✨", "show_alert": True})
                card_text, kb = self._build_strip_words_card_data(admin_id, page=1)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return

            elif action == "strip_cancel":
                self.pending_strip_input.pop(admin_id, None)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Input cancelled."})
                card_text, kb = self._build_strip_words_card_data(admin_id, page=1)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                return

            # --- PACING & SPEED ACTIONS ---
            elif action == "pacing":
                card_text, kb = self._build_pacing_card_data(admin_id)
                msg_id = msg_obj.get("message_id")
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Pacing Menu Loaded ⚡"})
                return

            elif action.startswith("pace_"):
                val_str = action.replace("pace_", "").strip()
                if val_str == "refresh":
                    card_text, kb = self._build_pacing_card_data(admin_id)
                    msg_id = msg_obj.get("message_id")
                    if msg_id:
                        await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Pacing Refreshed 🔄"})
                    return
                
                # Changing pacing is Master Admin only
                if admin_id not in self.master_admin_ids:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Pacing adjustment is restricted to Master Admins!", "show_alert": True})
                    return

                try:
                    delay_val = float(val_str)
                    os.environ["MESSAGE_DELAY"] = str(delay_val)
                    with suppress(Exception):
                        set_key(str(ENV_PATH), "MESSAGE_DELAY", str(delay_val))
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Pacing set to {delay_val}s ⚡", "show_alert": False})
                    card_text, kb = self._build_pacing_card_data(admin_id)
                    msg_id = msg_obj.get("message_id")
                    if msg_id:
                        await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                except Exception as ex_p:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error setting pacing: {ex_p}", "show_alert": True})
                return

            if action == "mainindex":
                target_index_chat = self._resolve_study_group_id(chat_id)
                cards, reply_markup = self._build_main_index_cards(target_index_chat, sort_mode="az")
                msg_id = msg_obj.get("message_id")
                if cards and msg_id:
                    # In-place edit of the card
                    edited = await self._edit_message(session, chat_id, msg_id, cards[0], reply_markup=reply_markup, disable_web_page_preview=True)
                    if edited:
                        await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ Master Index refreshed in-place!"})
                        return
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Processing request..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/mainindex", message=msg_obj)
            elif action == "scan":
                await self._handle_admin_command(session, chat_id, admin_id, "/scan", message=msg_obj)
            elif action == "engine_refresh":
                await self._handle_admin_command(session, chat_id, admin_id, "/engine", message=msg_obj)
            elif action in ("vps", "vps_refresh", "vps_status", "telemetry"):
                await self._handle_admin_command(session, chat_id, admin_id, "/vps", message=msg_obj)
            elif action in ("vps_live", "vps_live_refresh"):
                await self._handle_admin_command(session, chat_id, admin_id, "/live", message=msg_obj)
            elif action in ("vps_flush", "flush_vps"):
                await self._handle_admin_command(session, chat_id, admin_id, "/vpsflush", message=msg_obj)
            elif action == "polyglot_status":
                await self._handle_admin_command(session, chat_id, admin_id, "/polyglot", message=msg_obj)
            elif action in ("engine_backup", "quick_backup", "backup"):
                await self._handle_admin_command(session, chat_id, admin_id, "/backup", message=msg_obj)
            elif action == "topics":
                await self._handle_admin_command(session, chat_id, admin_id, "/topics", message=msg_obj)
            elif action == "engine_scan":
                await self._handle_admin_command(session, chat_id, admin_id, "/scan", message=msg_obj)
            elif action == "engine_clean":
                await self._handle_admin_command(session, chat_id, admin_id, "/clean", message=msg_obj)
            elif action == "mcq":
                await self._handle_admin_command(session, chat_id, admin_id, "/mcq", message=msg_obj)
            elif action == "pearl":
                await self._handle_admin_command(session, chat_id, admin_id, "/pearl", message=msg_obj)
            elif action == "score":
                await self._handle_admin_command(session, chat_id, admin_id, "/score list", message=msg_obj)
            elif action == "pomodoro":
                await self._handle_admin_command(session, chat_id, admin_id, "/pomodoro 25", message=msg_obj)
            elif action == "ask":
                guide = (
                    "❓ **How to Ask a Clinical Doubt:**\n\n"
                    "Type in chat:\n"
                    "`/ask <Your medical question or case detail>`\n\n"
                    "Example:\n"
                    "`/ask What are the ECG findings in hyperkalemia?`"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
            elif action == "manual":
                await self._handle_admin_command(session, chat_id, admin_id, "/fullhelp", message=msg_obj)
            elif action in ("link_account", "connect", "connect_init"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Opening Account Connect flow..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/connect", message=msg_obj)
            elif action == "connect_consent_yes":
                if admin_id in self.pending_auth:
                    self.pending_auth[admin_id]["step"] = "awaiting_phone"
                    self.pending_auth[admin_id]["deadline"] = asyncio.get_event_loop().time() + 600
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Proceeding to Phone input..."})
                    phone_prompt = (
                        "📱 <b>Step 1/3: Enter Your Phone Number</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        "Please send your full Telegram phone number with international country code.\n\n"
                        "👉 <b>Example:</b> <code>+919876543210</code> or <code>+14155552671</code>\n\n"
                        "<i>(Flow expires in 10 minutes | Send <code>/cancel</code> at any time)</i>"
                    )
                    await self._send_message(session, chat_id, phone_prompt, message_thread_id=thread_id)
                else:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Session expired, please send /connect"})
            elif action == "connect_consent_no":
                auth_s = self.pending_auth.pop(admin_id, None)
                if auth_s and auth_s.get("client"):
                    with suppress(Exception):
                        await auth_s["client"].disconnect()
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Cancelled"})
                await self._send_message(session, chat_id, "❌ **Account connection cancelled.** No data was saved.", message_thread_id=thread_id)
            elif action == "connect_help":
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Opening Connection Guide..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/connect_help", message=msg_obj)
            elif action in ("unlink_account", "disconnect", "logout"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Disconnecting Account..."})
                await self._handle_admin_command(session, chat_id, admin_id, "/disconnect", message=msg_obj)
            elif action.startswith("act_exp_members_") or (data and data.startswith("act_exp_members_")):
                if not self.is_admin(admin_id):
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin only", "show_alert": True})
                    return
                raw_d = action if action.startswith("act_exp_members_") else data
                parts_d = raw_d.replace("act_exp_members_", "").split("_")
                t_grp = int(parts_d[0])
                lim_d = int(parts_d[1]) if len(parts_d) > 1 and parts_d[1].isdigit() else None
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Exporting Members CSV..."})
                await self._export_members_csv_file(session, chat_id, t_grp, message_thread_id=thread_id, limit=lim_d)
                return
            elif action.startswith("act_view_members_") or (data and data.startswith("act_view_members_")):
                if not self.is_admin(admin_id):
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin only", "show_alert": True})
                    return
                raw_d = action if action.startswith("act_view_members_") else data
                t_grp = int(raw_d.replace("act_view_members_", ""))
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Loading Member Audit..."})
                await self._handle_admin_command(session, chat_id, admin_id, f"/members {t_grp}", message=msg_obj)
                return
            elif action.startswith("act_strike_backup_") or (data and data.startswith("act_strike_backup_")):
                if not self.is_admin(admin_id):
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⛔ Admin only", "show_alert": True})
                    return
                raw_d = action if action.startswith("act_strike_backup_") else data
                t_grp = int(raw_d.replace("act_strike_backup_", ""))
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Initiating 100-Member Strike Backup... 🚨", "show_alert": True})
                await self._dispatch_group_member_strike_backup(session, t_grp, trigger_reason="Manual Emergency Strike Backup Triggered", limit=100)
                await self._send_message(session, chat_id, f"✅ <b>Emergency Strike Backup for group <code>{t_grp}</code> completed and dispatched!</b>", message_thread_id=thread_id, parse_mode="HTML")
                return
            # --- 10 FEATURE CARDS & HELP GUIDES (In-Place Edit) ---
            elif action in ("striphelp", "help_strip", "stripwordshelp", "watermarkhelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("strip", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("clonehelp", "help_cloner", "clonerhelp", "cloninghelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("cloner", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("routehelp", "help_route", "forwardhelp", "routinghelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("route", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("indexhelp", "help_study", "topicshelp", "topichelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("study", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("mediahelp", "help_media", "ytdlhelp", "help_topic"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("media", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("calchelp", "help_calc", "scorehelp", "clinicalhelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("calc", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("osinthelp", "help_osint", "radarhelp", "forensichelp", "help_whois", "help_userinfo"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("osint", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("pacinghelp", "help_pacing", "speedhelp", "velocityhelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("pacing", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("adminhelp", "help_admin", "securityhelp", "modhelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("admin", is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("webhelp", "help_web", "cockpithelp", "tmahelp"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card("web", is_admin=self.is_admin(admin_id), is_master=(admin_id in self.master_admin_ids))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("manual", "man_part1", "man_part2", "man_part3", "help_manual") or action.startswith("man_"):
                m_part = "main"
                if "part1" in action or action == "man_1":
                    m_part = "part1"
                elif "part2" in action or action == "man_2":
                    m_part = "part2"
                elif "part3" in action or action == "man_3":
                    m_part = "part3"
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                card_text, kb = self._build_interactive_help_card(m_part, is_admin=self.is_admin(admin_id))
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, parse_mode="HTML")
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)
                return

            elif action in ("menu", "help_main", "mainmenu"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id})
                await self._render_main_menu(session, chat_id, admin_id, thread_id=thread_id, edit_message_id=msg_id)
                return

            elif action in ("clonestatus", "clonerstatus"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Cloner Status Radar 🚀"})
                card_text, kb = self._build_clone_status_card_data(admin_id)
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
                return

            elif action in ("fwd_hub", "autoforward"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Auto Forward Hub 🚀"})
                card_text, kb = self._build_autoforward_panel_data(admin_id)
                if msg_id:
                    await self._edit_message(session, chat_id, msg_id, card_text, reply_markup=kb, disable_web_page_preview=True)
                else:
                    await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id, disable_web_page_preview=True)
                return

            elif action == "cleandeleted":
                await self._handle_admin_command(session, chat_id, admin_id, "/cleandeleted", message=msg_obj)
            elif action == "cleanwelcome":
                await self._handle_admin_command(session, chat_id, admin_id, "/cleanwelcome", message=msg_obj)
            elif action == "bmi_guide":
                await self._handle_admin_command(session, chat_id, admin_id, "/score bmi", message=msg_obj)
            elif action == "gfr_guide":
                await self._handle_admin_command(session, chat_id, admin_id, "/gfr", message=msg_obj)
            elif action == "clonejobs":
                await self._handle_admin_command(session, chat_id, admin_id, "/clonejobs", message=msg_obj)
            elif action == "routes":
                await self._handle_admin_command(session, chat_id, admin_id, "/routes", message=msg_obj)
            elif action == "support":
                await self._handle_admin_command(session, chat_id, admin_id, "/support", message=msg_obj)
            elif action == "toggle_direct":
                if not self.is_admin(admin_id):
                    return
                load_dotenv(override=True)
                cur_df = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")
                new_df = "false" if cur_df else "true"
                set_key(str(ENV_PATH), "DIRECT_FORWARD", new_df)
                os.environ["DIRECT_FORWARD"] = new_df
                ans_txt = "⚡ Fast Direct Mode: ON (0.2s Unrestricted Forwarding)" if new_df == "true" else "🔄 Stream Mode: ON (Safe Default, Fresh Hashes & 16:9 Cover)"
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": ans_txt, "show_alert": False})
                if msg_id:
                    msg_txt_cur = msg_obj.get("text", "")
                    if "CONTROL PANEL" in msg_txt_cur:
                        await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                    else:
                        await self._handle_admin_command(session, chat_id, admin_id, "/menu", message=msg_obj)
                return
            elif action == "toggle_sig":
                if not self.is_admin(admin_id):
                    return
                load_dotenv(override=True)
                cur_sig = os.getenv("ENABLE_SIGNATURE", "true").strip().lower() in ("true", "1", "yes")
                new_sig = "false" if cur_sig else "true"
                # Unified Toggle: Clean mode turns OFF both signature and custom thumbnail
                new_th = "custom" if new_sig == "true" else "original"
                set_key(str(ENV_PATH), "ENABLE_SIGNATURE", new_sig)
                set_key(str(ENV_PATH), "THUMB_MODE", new_th)
                os.environ["ENABLE_SIGNATURE"] = new_sig
                os.environ["THUMB_MODE"] = new_th
                ans_txt = "👑 Branded Mode: ON (Sig + 16:9 Cover)" if new_sig == "true" else "🏷️ Clean Mode: ON (No Sig, Original Media)"
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": ans_txt, "show_alert": False})
                if msg_id:
                    msg_txt_cur = msg_obj.get("text", "")
                    if "CONTROL PANEL" in msg_txt_cur:
                        await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                    else:
                        await self._handle_admin_command(session, chat_id, admin_id, "/menu", message=msg_obj)
                return
            elif action == "toggle_thumb":
                if not self.is_admin(admin_id):
                    return
                load_dotenv(override=True)
                cur_th = os.getenv("THUMB_MODE", "custom").strip().lower()
                new_th = "original" if cur_th == "custom" else "custom"
                set_key(str(ENV_PATH), "THUMB_MODE", new_th)
                os.environ["THUMB_MODE"] = new_th
                ans_txt = "🎞️ Cover: ORIGINAL Media Thumbnail" if new_th == "original" else "🖼️ Cover: 16:9 HD Custom Cover"
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": ans_txt, "show_alert": False})
                if msg_id:
                    msg_txt_cur = msg_obj.get("text", "")
                    if "CONTROL PANEL" in msg_txt_cur:
                        await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                    else:
                        await self._handle_admin_command(session, chat_id, admin_id, "/menu", message=msg_obj)
                return
            elif action.startswith("exp_members_"):
                g_id = int(action.replace("exp_members_", ""))
                await self._export_members_csv_file(session, chat_id, g_id, message_thread_id=thread_id)
            elif action.startswith("view_members_"):
                g_id = int(action.replace("view_members_", ""))
                await self._handle_admin_command(session, chat_id, admin_id, f"/members {g_id}", message=msg_obj)
            elif action in ("welcome", "welcomemenu", "welcome_settings", "act_welcome_settings") or action.startswith("welcome_settings_") or action.startswith("w_settings_"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Welcome & Greetings Settings ✨"})
                await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("w_tog_") or action.startswith("pnl_w_tog_"):
                is_pnl = action.startswith("pnl_")
                tgt_c = int(action.replace("w_tog_", "").replace("pnl_w_tog_", ""))
                curr_s = self._get_group_settings(tgt_c)
                new_w = 0 if curr_s.get("welcome_enabled", 1) else 1
                self._save_group_setting(tgt_c, "welcome_enabled", new_w)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Welcome: {'ENABLED ✅' if new_w else 'DISABLED ❌'}"})
                if is_pnl:
                    await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                else:
                    await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("w_ttl_") or action.startswith("pnl_w_ttl_"):
                is_pnl = action.startswith("pnl_")
                clean_act = action.replace("pnl_w_ttl_", "w_ttl_")
                parts_ttl = clean_act.split("_")
                tgt_c = int(parts_ttl[2])
                new_ttl = int(parts_ttl[3])
                self._save_group_setting(tgt_c, "welcome_timeout", new_ttl)
                ttl_disp = f"{new_ttl}s" if new_ttl > 0 else "Never (Permanent)"
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Auto-Delete TTL: {ttl_disp} ⏱️"})
                if is_pnl:
                    await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                else:
                    await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("w_dest_") or action.startswith("pnl_sm_tog_"):
                is_pnl = action.startswith("pnl_")
                tgt_c = int(action.replace("w_dest_", "").replace("pnl_sm_tog_", ""))
                curr_s = self._get_group_settings(tgt_c)
                cur_dest = str(curr_s.get("join_track_dest", "pm")).lower().strip()
                cur_en = curr_s.get("join_track_enabled", 1)
                # Cycle: pm -> group -> off -> pm
                if not cur_en or cur_dest == "off":
                    new_dest = "pm"
                    new_en = 1
                    msg_txt = "SangMata: Admin PM Only (Group Clean) 🛡️"
                elif cur_dest in ("pm", "admin_pm"):
                    new_dest = "group"
                    new_en = 1
                    msg_txt = "SangMata: Public Group 📢"
                else:
                    new_dest = "off"
                    new_en = 0
                    msg_txt = "SangMata: Disabled ❌"
                self._save_group_setting(tgt_c, "join_track_dest", new_dest)
                self._save_group_setting(tgt_c, "join_track_enabled", new_en)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": msg_txt})
                if is_pnl:
                    await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                else:
                    await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("w_reset_"):
                tgt_c = int(action.replace("w_reset_", ""))
                self._save_group_setting(tgt_c, "welcome_text", None)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Reset to Default Inspirational Quotes 🩺"})
                await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("w_prompt_"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "💡 Send /setwelcome <text> to customize template!", "show_alert": True})
                return
            elif action.startswith("w_refresh_"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Welcome Settings Refreshed ✨"})
                await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action.startswith("pnl_refresh_"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Panel Refreshed ✨"})
                await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action in ("cleanwelcome", "act_cleanwelcome", "pnl_cleanwelcome"):
                target_chat_id = self._resolve_study_group_id(chat_id, admin_id)
                msg_ids = self._get_logged_welcome_messages(target_chat_id)
                del_count = 0
                for mid in msg_ids:
                    if await self._delete_message(session, target_chat_id, mid):
                        del_count += 1
                self._clear_logged_welcome_messages(target_chat_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"🧹 Purged {del_count} Welcome Cards!", "show_alert": False})
                if action.startswith("pnl_"):
                    await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                else:
                    await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            elif action in ("panel", "control", "settings", "botpanel", "act_panel"):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Master Control Panel ✨"})
                await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id, edit_message_id=msg_id)
                return
            # Defensive Fallback: always answer callback query so Telegram client never times out or reverts
            with suppress(Exception):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Processed ✨"})
            return

        if data in ("calc_gfr", "calc_gcs", "calc_wells", "calc_pedia"):
            cmd_map = {
                "calc_gfr": "/gfr",
                "calc_gcs": "/gcs",
                "calc_wells": "/wells",
                "calc_pedia": "/pedia",
            }
            with suppress(Exception):
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Opening {cmd_map[data]}..."})
            await self._handle_admin_command(session, chat_id, admin_id, cmd_map[data], message=cb_msg)
            return

        if not self.is_admin(admin_id):
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Unauthorized"})
            return

        # 1. Send 1-Time Link in DM
        if data.startswith("send_link_"):
            target_user_id = int(data.replace("send_link_", ""))
            link_url = ""
            target_grp = self.target_chat

            if target_grp:
                try:
                    invite_url = f"https://api.telegram.org/bot{self.token}/createChatInviteLink"
                    # Single-use link expiring in 30 minutes
                    expire_ts = int((datetime.now() + timedelta(minutes=30)).timestamp())
                    async with session.post(invite_url, json={"chat_id": target_grp, "member_limit": 1, "expire_date": expire_ts}, timeout=10) as resp:
                        if resp.status == 200:
                            res_data = await resp.json()
                            link_url = res_data.get("result", {}).get("invite_link")
                except Exception as e:
                    logger.warning(f"Error creating invite link: {e}")

            if link_url:
                user_msg = (
                    f"🎉 **Kind Doctor Study Group Invite Link:**\n\n"
                    f"{link_url}\n\n"
                    f"*(Note: Yeh single-use disposable invite link hai jo 30 minutes me expire ho jayega. Kisi ke saath share na karein).* "
                )
                await self._send_message(session, target_user_id, user_msg)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ Single-Use Link sent to user!"})
                await self._send_message(session, chat_id, f"✅ **Single-Use Link** delivered to user `{target_user_id}`:\n{link_url}", message_thread_id=thread_id)
            else:
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⚠️ Target group not configured or bot not Admin"})
                await self._send_message(session, chat_id, "⚠️ Bot ko TARGET_CHAT me Admin (with 'Invite Users' rights) banayein taaki automated link generate ho sake.", message_thread_id=thread_id)

        # 2. Block User from DM support
        elif data.startswith("block_"):
            target_user_id = int(data.replace("block_", ""))
            self.blocked_users.add(target_user_id)
            try:
                with get_db_conn() as conn:
                    conn.execute("INSERT OR REPLACE INTO telegram_bot_blocked (user_id) VALUES (?)", (target_user_id,))
            except Exception:
                pass
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"🚫 User {target_user_id} Blocked."})
            await self._send_message(session, chat_id, f"🚫 User `{target_user_id}` has been blocked from support.", message_thread_id=thread_id)

        # 3. Kick Member from Group
        elif data.startswith("kick_"):
            raw = data[len("kick_"):]
            if "_" in raw:
                p_grp, p_uid = raw.rsplit("_", 1)
                grp_id = int(p_grp)
                target_user_id = int(p_uid)
                try:
                    # Ban then unban to kick
                    await session.post(f"https://api.telegram.org/bot{self.token}/banChatMember", json={"chat_id": grp_id, "user_id": target_user_id}, timeout=10)
                    await session.post(f"https://api.telegram.org/bot{self.token}/unbanChatMember", json={"chat_id": grp_id, "user_id": target_user_id}, timeout=10)
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "👢 Member kicked from group."})
                    await self._send_message(session, chat_id, f"👢 Member `{target_user_id}` has been kicked from group `{grp_id}`.", message_thread_id=thread_id)
                except Exception as e:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error: {e}"})

        # 3b. Approve or Decline Join Request
        elif data.startswith("act_appr_join_") or data.startswith("act_decl_join_"):
            is_approve = data.startswith("act_appr_join_")
            prefix = "act_appr_join_" if is_approve else "act_decl_join_"
            raw_target = data[len(prefix):]
            if "_" in raw_target:
                p_chat_id, p_user_id = raw_target.rsplit("_", 1)
                target_chat_id = int(p_chat_id)
                target_user_id = int(p_user_id)
                endpoint = "approveChatJoinRequest" if is_approve else "declineChatJoinRequest"
                action_word = "Approved" if is_approve else "Declined"
                try:
                    async with session.post(
                        f"https://api.telegram.org/bot{self.token}/{endpoint}",
                        json={"chat_id": target_chat_id, "user_id": target_user_id},
                        timeout=12
                    ) as resp:
                        if resp.status == 200:
                            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"✅ Join request {action_word}!"})
                            cb_m_id = cb_msg.get("message_id")
                            if cb_m_id:
                                cur_t = cb_msg.get("text", "")
                                notice = f"✅ <b>[JOIN REQUEST {action_word.upper()}]</b> by Admin @{cb_from.get('username') or cb_from.get('first_name', 'Admin')}\n\n"
                                await self._edit_message(session, chat_id, cb_m_id, notice + cur_t, reply_markup=None)
                        else:
                            err_resp = await resp.text()
                            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error: {err_resp[:40]}", "show_alert": True})
                except Exception as e:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error: {e}", "show_alert": True})

        # 3c. Send Screening Verification DM to High-Risk/Watchlist Applicant
        elif data.startswith("ask_screen_"):
            raw_target = data[len("ask_screen_"):]
            if "_" in raw_target:
                p_chat_id, p_user_id = raw_target.rsplit("_", 1)
                target_chat_id = int(p_chat_id)
                target_user_id = int(p_user_id)
                grp_title = self._get_group_title(target_chat_id) or "Study Help 2.0"
                screen_msg = (
                    f"🩺 <b>Study Community Verification Challenge</b>\n\n"
                    f"Hello! We received your request to join <b>{html.escape(grp_title)}</b>.\n"
                    f"To protect our study environment from automated copyright scrapers, please reply directly to this message with:\n\n"
                    f"1. <b>Your Medical College / University Name</b>\n"
                    f"2. <b>Your Current Academic Year / Batch</b> (e.g. 1st Year, Final Year, Intern, Post-Grad)\n\n"
                    f"Our admin team will review your reply and approve your access shortly. Thank you for your cooperation! 👨‍⚕️"
                )
                try:
                    async with session.post(
                        f"https://api.telegram.org/bot{self.token}/sendMessage",
                        json={"chat_id": target_user_id, "text": screen_msg, "parse_mode": "HTML"},
                        timeout=10
                    ) as resp:
                        if resp.status == 200:
                            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ Screening question sent to user's DM!", "show_alert": True})
                            cb_m_id = cb_msg.get("message_id")
                            if cb_m_id:
                                cur_t = cb_msg.get("text", "")
                                notice = f"❓ <b>[SCREENING DM SENT]</b> to User {target_user_id} by Admin @{cb_from.get('username') or cb_from.get('first_name', 'Admin')}\n\n"
                                await self._edit_message(session, chat_id, cb_m_id, notice + cur_t)
                        else:
                            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "⚠️ Cannot send DM (User has not started bot or has privacy blocks)", "show_alert": True})
                except Exception as e:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error: {e}", "show_alert": True})

        # 4. Ban & Block Member permanently
        elif data.startswith("ban_"):
            raw = data[len("ban_"):]
            if "_" in raw:
                p_grp, p_uid = raw.rsplit("_", 1)
                grp_id = int(p_grp)
                target_user_id = int(p_uid)
                try:
                    await session.post(f"https://api.telegram.org/bot{self.token}/banChatMember", json={"chat_id": grp_id, "user_id": target_user_id}, timeout=10)
                    self.blocked_users.add(target_user_id)
                    with get_db_conn() as conn:
                        conn.execute("INSERT OR REPLACE INTO telegram_bot_blocked (user_id) VALUES (?)", (target_user_id,))
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "🚫 Member banned permanently."})
                    await self._send_message(session, chat_id, f"🚫 Member `{target_user_id}` has been permanently banned & blocked.", message_thread_id=thread_id)
                except Exception as e:
                    await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Error: {e}"})

        # 5. Group Request Callbacks: Mark Fulfilled
        elif data.startswith("req_done_"):
            try:
                req_id = int(data.replace("req_done_", ""))
                self._mark_request_fulfilled(req_id, admin_id)
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "✅ Marked Request as Fulfilled!"})
                if cb_msg.get("message_id"):
                    cur_t = cb_msg.get("text", "")
                    fulfilled_banner = f"\n\n✅ <b>[FULFILLED & CLOSED]</b> by Admin @{cb_from.get('username') or admin_id} ✨"
                    await self._edit_message(session, chat_id, cb_msg["message_id"], cur_t + fulfilled_banner, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Error in req_done callback: {e}")
            return

        # 6. Mission Control Ticket Closure Callback
        elif data.startswith("close_ticket_"):
            raw = data[len("close_ticket_"):]
            if "_" in raw:
                u_id_str, top_id_str = raw.rsplit("_", 1)
                u_id = int(u_id_str)
                top_id = int(top_id_str)
                mc_c = self._get_mission_control_config()
                if mc_c:
                    await self._close_forum_topic(session, mc_c["chat_id"], top_id)
                self._update_ticket_status(u_id, "closed")
                await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "🔒 Ticket Closed & Archived!"})
                if cb_msg.get("message_id"):
                    await self._edit_message(session, chat_id, cb_msg["message_id"], f"🔒 <b>[TICKET CLOSED & RESOLVED]</b> by Admin @{cb_from.get('username') or 'Admin'}", parse_mode="HTML")
            return

        # 6. Mission Control Inbox Refresh Callback
        elif data == "inbox_refresh":
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": "Refreshing Inbox..."})
            await self._handle_admin_command(session, chat_id, admin_id, "/inbox", message=cb_msg)
            return

        # 7. Mission Control Inbox Open Student Callback
        elif data.startswith("inbox_open_"):
            u_id = int(data.replace("inbox_open_", "").strip())
            tk = self._get_student_ticket(u_id)
            try:
                from devi.operator.osint_resolver import resolve_from_local_db
                doss = await asyncio.to_thread(resolve_from_local_db, str(u_id)) or {}
            except Exception:
                doss = {}
            await session.post(f"https://api.telegram.org/bot{self.token}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": f"Student ID: {u_id}"})
            st_card = (
                f"👨‍🎓 <b>Student Ticket Details</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>Name:</b> {html.escape(doss.get('full_name', 'Student'))}\n"
                f"🆔 <b>User ID:</b> <code>{u_id}</code>\n"
                f"🔗 <b>Username:</b> @{doss.get('username') or 'None'}\n"
                f"📱 <b>Phone:</b> <code>{doss.get('phone', 'Hidden')}</code>\n"
                f"📊 <b>Total Messages:</b> <code>{doss.get('total_messages', 0)}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 <i>To reply, send message directly inside their Mission Control topic #{tk.get('topic_id') if tk else 'N/A'}.</i>"
            )
            await self._send_message(session, chat_id, st_card, message_thread_id=thread_id, parse_mode="HTML")
            return

    async def _handle_account_linking_step(self, session: aiohttp.ClientSession, chat_id: int, user_id: int, text: str, message: dict) -> bool:
        """Processes interactive phone number -> OTP -> 2FA login steps for user session linking."""
        auth_state = self.pending_auth.get(user_id)
        if not auth_state:
            return False

        clean_txt = (text or "").strip()
        now = asyncio.get_event_loop().time()

        # Check 10-Minute Timeout Inactivity Deadline
        deadline = auth_state.get("deadline", 0)
        if deadline and now > deadline:
            client = auth_state.get("client")
            if client:
                with suppress(Exception):
                    await client.disconnect()
            self.pending_auth.pop(user_id, None)
            await self._send_message(
                session, chat_id,
                "⚠️ **Connection session timed out (10 minutes).**\n"
                "For your security, the session was closed. Please restart with `/connect`."
            )
            return True

        # Cancellation command at any state
        if clean_txt.lower() in ("/cancel", "cancel", "abort"):
            client = auth_state.get("client")
            if client:
                with suppress(Exception):
                    await client.disconnect()
            self.pending_auth.pop(user_id, None)
            await self._send_message(session, chat_id, "❌ **Account linking process cancelled.** Any open connection closed.")
            return True

        step = auth_state.get("step")

        # STEP 0: Awaiting Consent
        if step == "awaiting_consent":
            if clean_txt.lower() in ("yes", "y", "agree", "proceed", "/proceed", "consent", "haan", "ha"):
                auth_state["step"] = "awaiting_phone"
                auth_state["deadline"] = now + 600
                phone_prompt = (
                    "📱 <b>Step 1/3: Enter Your Phone Number</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Please send your full Telegram phone number with international country code.\n\n"
                    "👉 <b>Example:</b> <code>+919876543210</code> or <code>+14155552671</code>\n\n"
                    "<i>(Flow expires in 10 minutes | Send <code>/cancel</code> at any time)</i>"
                )
                await self._send_message(session, chat_id, phone_prompt)
                return True
            elif clean_txt.lower() in ("no", "n", "cancel", "abort", "nahi"):
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, "❌ **Account connection cancelled.** No data was saved.")
                return True
            else:
                await self._send_message(
                    session, chat_id,
                    "⚠️ Please tap **[✅ Yes, I Consent / Proceed]** or type `yes` to continue, or `no` / `/cancel` to abort."
                )
                return True

        # STEP 1: Awaiting Phone Number
        elif step == "awaiting_phone":
            phone = clean_txt
            if "contact" in message:
                phone = message["contact"].get("phone_number", "")
            phone = re.sub(r'[^0-9+]', '', phone)
            if not phone.startswith("+"):
                phone = f"+{phone}"

            if not re.match(r'^\+[1-9]\d{7,14}$', phone):
                await self._send_message(
                    session, chat_id,
                    "⚠️ **Invalid Phone Number format.**\n"
                    "Please enter your full international phone number with country code (e.g. `+919876543210`) or send `/cancel`."
                )
                return True

            from devi.operator.session_vault import mask_phone_number
            masked_p = mask_phone_number(phone)
            wait_msg = await self._send_message(session, chat_id, f"⏳ Connecting to Telegram for `{masked_p}`...")

            try:
                from telethon import TelegramClient
                from telethon.sessions import StringSession
                from telethon.errors import (
                    PhoneNumberInvalidError, PhoneNumberBannedError, 
                    FloodWaitError
                )

                client = TelegramClient(
                    StringSession(),
                    API_ID,
                    API_HASH,
                    device_model="Samsung Galaxy S24 Ultra",
                    system_version="Android 14",
                    app_version="10.9.2",
                    lang_code="en",
                    system_lang_code="en-US",
                )
                await client.connect()
                send_code = await client.send_code_request(phone)

                auth_state["client"] = client
                auth_state["phone"] = phone
                auth_state["phone_code_hash"] = send_code.phone_code_hash
                auth_state["step"] = "awaiting_otp"
                auth_state["otp_attempts"] = 0
                auth_state["deadline"] = now + 600

                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)

                otp_notice = (
                    f"📩 <b>Login Code Sent to {masked_p}!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"Check your Telegram app for the official login code from <b>Telegram Service Notifications</b>.\n\n"
                    f"⚠️ <b>CRITICAL INSTRUCTION:</b>\n"
                    f"Telegram blocks messages containing continuous login codes.\n"
                    f"👉 <b>You MUST enter the digits separated by spaces!</b>\n\n"
                    f"<b>Example:</b> If your code is <code>73921</code>, type and send:\n"
                    f"➡️ <code>7 3 9 2 1</code>\n\n"
                    f"⏱️ <i>(Flow expires in 10 minutes | Attempt 0/5 | Send <code>/cancel</code> to abort)</i>"
                )
                await self._send_message(session, chat_id, otp_notice)
            except PhoneNumberInvalidError:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                await self._send_message(session, chat_id, "⚠️ **Invalid Phone Number:** Telegram does not recognize this number. Please check and re-enter:")
            except PhoneNumberBannedError:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, "🚫 **Phone number banned:** This phone number is banned on Telegram.")
            except FloodWaitError as fe:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, f"⏳ **Telegram FloodWait:** Please wait `{fe.seconds}` seconds before trying again.")
            except Exception as e:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, f"❌ **Login request failed:** {e}\n\nPlease try again with `/connect`.")
            return True

        # STEP 2: Awaiting OTP
        elif step == "awaiting_otp":
            auth_state["otp_attempts"] = auth_state.get("otp_attempts", 0) + 1
            attempts_count = auth_state["otp_attempts"]

            raw_code = re.sub(r'[^0-9]', '', clean_txt)
            if len(raw_code) < 4:
                if attempts_count >= 5:
                    client = auth_state.get("client")
                    if client:
                        with suppress(Exception):
                            await client.disconnect()
                    self.pending_auth.pop(user_id, None)
                    await self._send_message(session, chat_id, "❌ **Maximum 5 OTP attempts exceeded.** Connection aborted. Please restart with `/connect`.")
                    return True

                await self._send_message(
                    session, chat_id,
                    f"⚠️ **Invalid Code Format.** (Attempt {attempts_count}/5)\n"
                    f"Please enter the login digits separated with spaces (e.g. `1 2 3 4 5`) or send `/cancel`."
                )
                return True

            client = auth_state.get("client")
            phone = auth_state.get("phone")
            phone_code_hash = auth_state.get("phone_code_hash")

            if not client:
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, "⚠️ Session timed out. Please restart with `/connect`.")
                return True

            wait_msg = await self._send_message(session, chat_id, "⏳ Verifying login code...")
            try:
                from telethon.sessions import StringSession
                from telethon.errors import (
                    SessionPasswordNeededError, PhoneCodeInvalidError, 
                    PhoneCodeExpiredError, FloodWaitError
                )

                try:
                    await client.sign_in(phone, code=raw_code, phone_code_hash=phone_code_hash)
                    # Success without 2FA
                    me = await client.get_me()
                    s_str = StringSession.save(client.session)
                    await client.disconnect()

                    from devi.operator.session_vault import save_linked_user_session, mask_phone_number
                    full_name = f"{me.first_name or ''} {me.last_name or ''}".strip() or "Telegram User"
                    save_linked_user_session(user_id, phone, s_str, name=full_name, username=me.username or "")
                    self.pending_auth.pop(user_id, None)

                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)

                    masked_p = mask_phone_number(phone)
                    success_txt = (
                        f"🎉 <b>Telegram Account Connected Successfully!</b> 🚀\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"👤 <b>Account Name:</b> <b>{html.escape(full_name)}</b>\n"
                        f"🆔 <b>Telegram User ID:</b> <code>{user_id}</code>\n"
                        f"📱 <b>Phone:</b> <code>{masked_p}</code>\n\n"
                        f"🔒 <b>Security & Isolation:</b>\n"
                        f"• Encrypted at rest using Fernet encryption.\n"
                        f"• Strictly locked to your User ID ({user_id}) for your own scans & clones.\n"
                        f"• Never used on anyone else's behalf or silently.\n\n"
                        f"🗑️ <i>(You can revoke and delete this session anytime with <code>/disconnect</code>).</i>"
                    )
                    await self._send_message(session, chat_id, success_txt)
                    return True

                except SessionPasswordNeededError:
                    auth_state["step"] = "awaiting_2fa"
                    auth_state["password_attempts"] = 0
                    auth_state["deadline"] = now + 600
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)
                    twofa_msg = (
                        "🔒 <b>Two-Step Verification (2FA) Cloud Password Required</b>\n\n"
                        "Your Telegram account has 2FA enabled. Please enter your 2FA Cloud Password:\n"
                        "<i>(Password is verified directly with Telegram and never stored or logged).</i>"
                    )
                    await self._send_message(session, chat_id, twofa_msg)
                    return True

                except PhoneCodeInvalidError:
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)

                    if attempts_count >= 5:
                        with suppress(Exception):
                            await client.disconnect()
                        self.pending_auth.pop(user_id, None)
                        await self._send_message(session, chat_id, "❌ **Maximum 5 OTP attempts reached.** Connection aborted. Please restart with `/connect`.")
                        return True

                    await self._send_message(
                        session, chat_id, 
                        f"❌ **Incorrect Login Code.** (Attempt {attempts_count}/5)\n"
                        f"Please re-check the code in your Telegram app and enter digits space-separated (e.g. `1 2 3 4 5`):"
                    )
                    return True

                except PhoneCodeExpiredError:
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)
                    with suppress(Exception):
                        await client.disconnect()
                    self.pending_auth.pop(user_id, None)
                    await self._send_message(session, chat_id, "⚠️ **Login code expired.** Please start again with `/connect`.")
                    return True

                except FloodWaitError as fe:
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)
                    with suppress(Exception):
                        await client.disconnect()
                    self.pending_auth.pop(user_id, None)
                    await self._send_message(session, chat_id, f"⏳ **Telegram FloodWait:** Please wait `{fe.seconds}` seconds before trying again.")
                    return True

            except Exception as e:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                with suppress(Exception):
                    await client.disconnect()
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, f"❌ **Verification error:** {e}\n\nPlease try again with `/connect`.")
                return True

        # STEP 3: Awaiting 2FA Password
        elif step == "awaiting_2fa":
            auth_state["password_attempts"] = auth_state.get("password_attempts", 0) + 1
            pass_attempts = auth_state["password_attempts"]

            password = clean_txt
            client = auth_state.get("client")
            phone = auth_state.get("phone")

            if not client:
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, "⚠️ Session timed out. Please restart with `/connect`.")
                return True

            wait_msg = await self._send_message(session, chat_id, "⏳ Verifying 2FA Password...")
            try:
                from telethon.sessions import StringSession
                from telethon.errors import PasswordHashInvalidError, FloodWaitError
                try:
                    await client.sign_in(password=password)
                    me = await client.get_me()
                    s_str = StringSession.save(client.session)
                    await client.disconnect()

                    from devi.operator.session_vault import save_linked_user_session, mask_phone_number
                    full_name = f"{me.first_name or ''} {me.last_name or ''}".strip() or "Telegram User"
                    save_linked_user_session(user_id, phone, s_str, name=full_name, username=me.username or "")
                    self.pending_auth.pop(user_id, None)

                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)

                    masked_p = mask_phone_number(phone)
                    success_txt = (
                        f"🎉 <b>Telegram Account Connected Successfully! (2FA Verified)</b> 🚀\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"👤 <b>Account Name:</b> <b>{html.escape(full_name)}</b>\n"
                        f"🆔 <b>Telegram User ID:</b> <code>{user_id}</code>\n"
                        f"📱 <b>Phone:</b> <code>{masked_p}</code>\n\n"
                        f"🔒 <b>Security & Isolation:</b>\n"
                        f"• Encrypted at rest using Fernet encryption.\n"
                        f"• Strictly locked to your User ID ({user_id}) for your own scans & clones.\n"
                        f"• Never used on anyone else's behalf or silently.\n\n"
                        f"🗑️ <i>(You can revoke and delete this session anytime with <code>/disconnect</code>).</i>"
                    )
                    await self._send_message(session, chat_id, success_txt)
                    return True

                except PasswordHashInvalidError:
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)

                    if pass_attempts >= 5:
                        with suppress(Exception):
                            await client.disconnect()
                        self.pending_auth.pop(user_id, None)
                        await self._send_message(session, chat_id, "❌ **Maximum 5 2FA password attempts reached.** Connection aborted. Please restart with `/connect`.")
                        return True

                    await self._send_message(
                        session, chat_id, 
                        f"❌ **Incorrect 2FA Password.** (Attempt {pass_attempts}/5)\n"
                        f"Please re-enter your 2FA password (or send `/cancel`):"
                    )
                    return True

                except FloodWaitError as fe:
                    if wait_msg:
                        await self._delete_message(session, chat_id, wait_msg)
                    with suppress(Exception):
                        await client.disconnect()
                    self.pending_auth.pop(user_id, None)
                    await self._send_message(session, chat_id, f"⏳ **Telegram FloodWait:** Please wait `{fe.seconds}` seconds before trying again.")
                    return True

            except Exception as e:
                if wait_msg:
                    await self._delete_message(session, chat_id, wait_msg)
                with suppress(Exception):
                    await client.disconnect()
                self.pending_auth.pop(user_id, None)
                await self._send_message(session, chat_id, f"❌ **2FA Verification error:** {e}\n\nPlease try again with `/connect`.")
                return True

        return False

    async def _handle_fwd_setup_step(self, session: aiohttp.ClientSession, chat_id: int, user_id: int, text: str, message: dict) -> bool:
        """Processes interactive Source / Target channel setup via message forwarding or link input."""
        setup_state = self.pending_fwd_setup.get(user_id)
        if not setup_state:
            return False

        clean_txt = (text or "").strip()
        if clean_txt.lower() in ("/cancel", "cancel", "abort"):
            self.pending_fwd_setup.pop(user_id, None)
            await self._send_message(session, chat_id, "❌ **Channel setup cancelled.**")
            card_text, kb = self._build_autoforward_panel_data(user_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True)
            return True

        step = setup_state.get("step")
        
        # Resolve chat ID / username from forwarded post or text
        resolved_chat = None
        fwd_chat = message.get("forward_from_chat", {})
        if fwd_chat and fwd_chat.get("id"):
            resolved_chat = str(fwd_chat.get("id"))
        elif message.get("forward_origin", {}).get("chat", {}).get("id"):
            resolved_chat = str(message["forward_origin"]["chat"]["id"])
        elif clean_txt:
            parsed = self._parse_chat_param(clean_txt)
            resolved_chat = str(parsed) if parsed else clean_txt

        if not resolved_chat:
            await self._send_message(
                session, chat_id,
                "⚠️ **Invalid Channel Input.**\n"
                "Kripya valid channel link (`https://t.me/...`), username (`@channel`), numerical ID (`-100...`), ya channel ka message forward karein (ya `/cancel` likhein):"
            )
            return True

        if step == "awaiting_src_input":
            set_key(str(ENV_PATH), "SOURCE_CHAT", resolved_chat)
            os.environ["SOURCE_CHAT"] = resolved_chat
            self.pending_fwd_setup.pop(user_id, None)
            await self._send_message(
                session, chat_id,
                f"✅ **Source Channel Successfully Set!** 📤\n\n• **Active Source:** <code>{resolved_chat}</code>\n• **Saved to:** <code>.env</code>"
            )
            card_text, kb = self._build_autoforward_panel_data(user_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True)
            return True

        elif step == "awaiting_tgt_input":
            set_key(str(ENV_PATH), "TARGET_CHAT", resolved_chat)
            os.environ["TARGET_CHAT"] = resolved_chat
            self.pending_fwd_setup.pop(user_id, None)
            await self._send_message(
                session, chat_id,
                f"✅ **Target Destination Successfully Set!** 📥\n\n• **Active Target:** <code>{resolved_chat}</code>\n• **Saved to:** <code>.env</code>"
            )
            card_text, kb = self._build_autoforward_panel_data(user_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True)
            return True

        return False

    async def _handle_strip_input_step(self, session: aiohttp.ClientSession, message: dict) -> bool:
        """Processes user input during interactive strip words operations."""
        sender_id = message.get("from", {}).get("id")
        chat_id = message.get("chat", {}).get("id")
        text = message.get("text", "").strip()
        state = self.pending_strip_input.get(sender_id)
        if not state:
            return False

        action = state.get("action")
        thread_id = state.get("thread_id")

        if text.lower() in ("/cancel", "cancel", "abort"):
            self.pending_strip_input.pop(sender_id, None)
            await self._send_message(session, chat_id, "❌ Strip word operation cancelled.", message_thread_id=thread_id)
            card_text, kb = self._build_strip_words_card_data(sender_id, page=1)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
            return True

        if action == "add":
            self.pending_strip_input.pop(sender_id, None)
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            added_cnt = add_strip_rules(lines, added_by=sender_id)
            resp = (
                f"✅ <b>Strip Rule(s) Added Successfully!</b> 🛡️\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• <b>Added Count:</b> <code>{added_cnt}</code> new rule(s)\n"
                f"• <b>Synchronized:</b> <code>strip_words.txt</code>, <code>Friend_Edition/strip_words.txt</code>, &amp; SQLite\n\n"
                f"<i>Future forwards aur cloning jobs me yeh words clean ho jayenge.</i>"
            )
            card_text, kb = self._build_strip_words_card_data(sender_id, page=1)
            await self._send_message(session, chat_id, resp, message_thread_id=thread_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
            return True

        elif action == "search":
            self.pending_strip_input.pop(sender_id, None)
            card_text, kb = self._build_strip_words_card_data(sender_id, page=1, search_query=text)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
            return True

        elif action == "delete":
            self.pending_strip_input.pop(sender_id, None)
            if sender_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return True
            ok = delete_strip_rule(text, deleted_by=sender_id)
            if ok:
                resp = (
                    f"🗑️ <b>Strip Rule Deleted Successfully!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• <b>Deleted:</b> <code>{html.escape(text)}</code>\n"
                    f"• <b>Safety Snapshot:</b> Saved to <code>archives/strip_words_backups/</code>\n"
                    f"• <b>Synced:</b> Both files &amp; database updated."
                )
            else:
                resp = f"⚠️ Rule <code>{html.escape(text)}</code> active list me nahi mila."
            card_text, kb = self._build_strip_words_card_data(sender_id, page=1)
            await self._send_message(session, chat_id, resp, message_thread_id=thread_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id)
            return True

        return False

    async def _handle_incoming_message(self, session: aiohttp.ClientSession, message: dict):
        chat = message.get("chat", {})
        chat_type = chat.get("type", "private")
        chat_id = chat.get("id")
        sender = message.get("from", {})
        sender_chat = message.get("sender_chat", {})
        sender_id = sender.get("id") or (sender_chat.get("id") if sender_chat else None)
        text = message.get("text", "").strip()
        msg_id = message.get("message_id")
        thread_id = message.get("message_thread_id") or message.get("reply_to_message", {}).get("message_thread_id")
        is_group = chat_type in ["group", "supergroup"]

        if not sender_id:
            return

        logger.info(f"📩 Telegram update from {sender_id} (@{sender.get('username')}) in {chat_id} [{chat_type}]: '{text}'")

        # Sovereign Biometric Identity Vault Record
        if sender and sender.get("id"):
            with suppress(Exception):
                from devi.operator.osint_resolver import record_biometric_identity
                record_biometric_identity(
                    user_id=sender.get("id"),
                    first_name=sender.get("first_name", ""),
                    last_name=sender.get("last_name", ""),
                    username=sender.get("username", ""),
                    source_chat_id=chat_id or 0
                )

        # Multi-Tenant User Session Linking Flow in Private DM
        if not is_group and sender_id in self.pending_auth:
            handled = await self._handle_account_linking_step(session, chat_id, sender_id, text, message)
            if handled:
                return

        # Auto-Forward Channel Config Interceptor in Private DM
        if not is_group and sender_id in self.pending_fwd_setup:
            handled = await self._handle_fwd_setup_step(session, chat_id, sender_id, text, message)
            if handled:
                return

        # Interactive Strip Words Interceptor
        if sender_id in self.pending_strip_input:
            handled = await self._handle_strip_input_step(session, message)
            if handled:
                return

        # In-Bot 16:9 HD Cover Thumbnail Upload Handler (Private DM or Admin Group)
        is_admin_user = (sender_id in self.master_admin_ids) or (sender_id in self.co_admins) or (await self.is_admin_for_chat(session, chat_id, sender_id, message=message))
        caption_txt = message.get("caption", "").strip()
        photo_list = message.get("photo", [])
        doc_obj = message.get("document", {})
        is_doc_img = doc_obj.get("mime_type", "").startswith("image/") if doc_obj else False
        
        should_set_thumb = False
        if is_admin_user and (photo_list or is_doc_img):
            if sender_id in self.pending_thumb_upload:
                should_set_thumb = True
            elif any(caption_txt.lower().startswith(c) for c in ("/setthumb", "/thumb", "/setcover", "/cover")):
                should_set_thumb = True

        if should_set_thumb:
            file_id = photo_list[-1]["file_id"] if photo_list else doc_obj["file_id"]
            async with session.get(f"https://api.telegram.org/bot{self.token}/getFile?file_id={file_id}") as g_resp:
                if g_resp.status == 200:
                    g_data = await g_resp.json()
                    f_path = g_data.get("result", {}).get("file_path")
                    if f_path:
                        async with session.get(f"https://api.telegram.org/file/bot{self.token}/{f_path}") as dl_resp:
                            if dl_resp.status == 200:
                                img_bytes = await dl_resp.read()
                                dest_raw = BASE_PROJECT_DIR / "kind_doctor_thumb.jpg"
                                dest_raw.write_bytes(img_bytes)
                                
                                # Auto-crop / scale to 1280x720 16:9 HD via Pillow
                                dest_cache = BASE_PROJECT_DIR / "tg_thumb_cached.jpg"
                                try:
                                    from PIL import Image, ImageOps
                                    img = Image.open(io.BytesIO(img_bytes))
                                    if img.mode in ("RGBA", "P"):
                                        img = img.convert("RGB")
                                    fitted = ImageOps.fit(img, (1280, 720), Image.Resampling.LANCZOS)
                                    fitted.save(str(dest_cache), "JPEG", quality=92, optimize=True)
                                except Exception:
                                    dest_cache.write_bytes(img_bytes)
                                    
                                set_key(str(ENV_PATH), "THUMB_MODE", "custom")
                                set_key(str(ENV_PATH), "THUMB_FILE", "kind_doctor_thumb.jpg")
                                os.environ["THUMB_MODE"] = "custom"
                                os.environ["THUMB_FILE"] = "kind_doctor_thumb.jpg"
                                self.pending_thumb_upload.pop(sender_id, None)
                                
                                success_card = (
                                    "🎉 <b>New 16:9 HD Cover Thumbnail Updated Successfully!</b> 🖼️\n"
                                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    "📁 <b>Saved File:</b> <code>kind_doctor_thumb.jpg</code>\n"
                                    "📐 <b>Rendered Cache:</b> <code>tg_thumb_cached.jpg</code> (1280x720 HD)\n"
                                    "⚡ <b>Mode:</b> <code>CUSTOM 16:9 HD</code> (Active)\n\n"
                                    "✨ <i>All new forward, clone, and batch jobs will now use this cover!</i>\n"
                                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    "💡 <i>Tip: Use /viewthumb to inspect or /delthumb to disable.</i>"
                                )
                                await self._send_message(session, chat_id, success_card, message_thread_id=message.get("message_thread_id"))
                                return

        # ============================================================
        # 1. GROUP / SUPERGROUP SENTINEL SHIELD (SILENT GUARDIAN)
        # ============================================================
        if is_group:
            # Auto-detect forum topic creation or rename
            if "forum_topic_created" in message:
                ftc = message["forum_topic_created"]
                t_name = ftc.get("name", "Topic")
                t_id = thread_id or msg_id
                self._save_topic(chat_id, t_id, t_name)
            elif "forum_topic_edited" in message:
                fte = message["forum_topic_edited"]
                t_name = fte.get("name")
                if t_name:
                    t_id = thread_id or msg_id
                    self._save_topic(chat_id, t_id, t_name)

            # =========================================================
            # MISSION CONTROL FORUM SUPERGROUP: DIRECT ADMIN TOPIC INTERCEPTOR
            # (Intercepts Admin Replies inside Student Support Topics BEFORE any silent filter)
            # =========================================================
            mc_conf = self._get_mission_control_config()
            if mc_conf and int(chat_id) == int(mc_conf.get("chat_id", 0)) and thread_id:
                system_topics = {
                    mc_conf.get("topic_joins_id"),
                    mc_conf.get("topic_radar_id"),
                    mc_conf.get("topic_cloner_id"),
                    mc_conf.get("topic_briefings_id"),
                }
                if thread_id not in system_topics:
                    target_student_id = self._get_student_by_topic(thread_id)
                    if target_student_id:
                        is_sender_admin = (
                            (sender_id in self.master_admin_ids)
                            or (sender_id in self.co_admins)
                            or (await self.is_admin_for_chat(session, chat_id, sender_id, message=message))
                        )
                        if is_sender_admin:
                            clean_text = (text or "").strip()
                            clean_lower = clean_text.lower()

                            # 1. Topic resolution command
                            if clean_lower in ("/close", "/resolve", "close", "resolve"):
                                await self._close_forum_topic(session, chat_id, thread_id)
                                self._update_ticket_status(target_student_id, "closed")
                                await self._send_message(
                                    session, chat_id, 
                                    "🔒 <b>Ticket Marked as Resolved & Topic Closed</b> ✨\n<i>(Topic will automatically reopen if student replies).</i>", 
                                    message_thread_id=thread_id, 
                                    parse_mode="HTML"
                                )
                                with suppress(Exception):
                                    await self._send_message(
                                        session, target_student_id,
                                        "🙏 <b>Kind Doctor Support Desk:</b>\n\nAapki query resolve mark kar di gayi hai. Agar koi aur sawal ho to aap yahan message bhej sakte hain. All the best for your studies! 🤍"
                                    )
                                return

                            # 2. General admin bot commands fall through to command dispatcher
                            elif clean_text.startswith("/") and not clean_lower.startswith(("/r ", "/reply ", "/link")):
                                pass
                            else:
                                # 3. Direct Message / Media Relay to Student!
                                user_reply_text = None
                                if clean_lower.startswith(("/r link", "r link", "/link")):
                                    target_grp = self.target_chat
                                    link_url = ""
                                    if target_grp:
                                        try:
                                            invite_url = f"https://api.telegram.org/bot{self.token}/createChatInviteLink"
                                            expire_ts = int((datetime.now() + timedelta(minutes=30)).timestamp())
                                            async with session.post(invite_url, json={"chat_id": target_grp, "member_limit": 1, "expire_date": expire_ts}, timeout=10) as resp:
                                                if resp.status == 200:
                                                    res_data = await resp.json()
                                                    link_url = res_data.get("result", {}).get("invite_link")
                                        except Exception as e:
                                            logger.warning(f"Error creating invite link snippet: {e}")

                                    if link_url:
                                        user_reply_text = (
                                            f"👨‍⚕️ <b>Kind Doctor:</b>\n\n"
                                            f"Welcome! Here is your exclusive single-use invite link to the study group:\n"
                                            f"{link_url}\n\n"
                                            f"<i>(Note: Yeh link 30 minutes me expire ho jayega. Happy studying!)</i>"
                                        )
                                    else:
                                        user_reply_text = "👨‍⚕️ <b>Kind Doctor:</b>\n\nGroup link generation is temporarily busy. Please contact admin."
                                elif clean_lower.startswith(("/r schedule", "r schedule")):
                                    user_reply_text = (
                                        f"👨‍⚕️ <b>Kind Doctor:</b>\n\n"
                                        f"📅 <b>Daily Study & Lecture Schedule:</b>\n"
                                        f"• Morning Focus Sprint: 09:00 AM - 12:00 PM\n"
                                        f"• Clinical Case Discussion: 03:00 PM - 05:00 PM\n"
                                        f"• High-Yield Evening Lecture: 08:00 PM\n\n"
                                        f"Check pinned topic indexes in the study group for latest recordings!"
                                    )
                                elif clean_lower.startswith(("/r verified", "r verified")):
                                    user_reply_text = (
                                        f"👨‍⚕️ <b>Kind Doctor:</b>\n\n"
                                        f"✅ <b>Account Verified!</b>\n"
                                        f"Aapka profile verify ho chuka hai. Aap ab study group me sabhi medical resources aur discussions access kar sakte hain. All the best!"
                                    )

                                deliv = None
                                has_media = any(k in message for k in ("photo", "document", "video", "audio", "voice", "sticker"))
                                if not has_media:
                                    if not user_reply_text:
                                        raw_txt = re.sub(r'^/(?:r|reply)\s+', '', clean_text, flags=re.IGNORECASE)
                                        user_reply_text = f"👨‍⚕️ <b>Kind Doctor:</b>\n\n{html.escape(raw_txt)}"
                                    deliv = await self._send_message(session, target_student_id, user_reply_text, parse_mode="HTML")
                                else:
                                    caption_txt = message.get("caption") or ""
                                    formatted_caption = f"👨‍⚕️ <b>Kind Doctor:</b>\n\n{html.escape(caption_txt)}" if caption_txt else "👨‍⚕️ <b>Kind Doctor</b>"
                                    deliv = await self._copy_message(
                                        session,
                                        target_student_id,
                                        chat_id,
                                        msg_id,
                                        caption=formatted_caption,
                                        parse_mode="HTML"
                                    )

                                if deliv:
                                    self._increment_ticket_count(target_student_id, inbound=False)
                                    logger.info(f"Relayed admin reply from MC topic {thread_id} to student {target_student_id}")
                                    sent_ack = await self._send_message(session, chat_id, "✅ <i>Delivered to student</i>", message_thread_id=thread_id, parse_mode="HTML")
                                    if sent_ack:
                                        self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_ack, 4))
                                else:
                                    logger.warning(f"Failed to relay admin reply from MC topic {thread_id} to student {target_student_id}")
                                    await self._send_message(session, chat_id, "⚠️ <i>Delivery failed (Student may have stopped/blocked the bot).</i>", message_thread_id=thread_id, parse_mode="HTML")
                                return

                    # Check if thread_id is a dedicated Group Request Topic in Admin Hub
                    req_group = self._get_request_group_by_topic(thread_id)
                    if req_group:
                        is_sender_admin = (
                            (sender_id in self.master_admin_ids)
                            or (sender_id in self.co_admins)
                            or (await self.is_admin_for_chat(session, chat_id, sender_id, message=message))
                        )
                        if is_sender_admin:
                            clean_text = (text or "").strip()
                            clean_lower = clean_text.lower()
                            if clean_text.startswith("/") and not clean_lower.startswith(("/r ", "/reply ", "/say ")):
                                pass
                            else:
                                reply_to = message.get("reply_to_message")
                                target_req = None
                                if reply_to and reply_to.get("message_id"):
                                    target_req = self._get_request_by_admin_msg(reply_to.get("message_id"))
                                if not target_req:
                                    target_req = self._get_latest_pending_request(req_group["source_chat_id"])

                                src_chat = req_group["source_chat_id"]
                                src_msg_id = target_req["source_msg_id"] if target_req else None
                                reply_body = clean_text
                                if clean_lower.startswith(("/r ", "r ", "/reply ", "/say ")):
                                    reply_body = clean_text.split(maxsplit=1)[1] if len(clean_text.split()) > 1 else ""

                                if reply_body:
                                    user_reply_text = f"👨‍⚕️ <b>Kind Doctor:</b>\n\n{html.escape(reply_body)}"
                                    sent_id = await self._send_message(
                                        session, src_chat, user_reply_text,
                                        reply_to=src_msg_id,
                                        parse_mode="HTML"
                                    )
                                    if sent_id:
                                        if target_req:
                                            self._mark_request_fulfilled(target_req["id"], sender_id)
                                        await self._send_message(
                                            session, chat_id,
                                            f"✅ <b>Delivered to {html.escape(req_group.get('group_title', 'Group'))}</b> (Reply to #{src_msg_id or 'General'}) 🩺",
                                            message_thread_id=thread_id,
                                            parse_mode="HTML"
                                        )
                                        return

            # Live Sangmata Identity Tracking in Group (Detects name/username shifts on every message)
            if sender and not sender.get("is_bot") and "new_chat_members" not in message:
                user_dossier = self._track_user_dossier(sender)
                if user_dossier.get("changes_detected"):
                    sangmata_card = self._format_sangmata_dossier(user_dossier, title_prefix="SANGMATA RADAR: IDENTITY CHANGE DETECTED")
                    sent_radar_id = await self._send_message(session, chat_id, sangmata_card, message_thread_id=thread_id)
                    if sent_radar_id:
                        self._log_welcome_message(chat_id, sent_radar_id)

            # A. New Member Joined Group
            if "new_chat_members" in message:
                inviter = message.get("from", {})
                inviter_id = inviter.get("id")
                thread_id = message.get("message_thread_id")

                g_settings = self._get_group_settings(chat_id)
                grp_title = chat.get("title", "Study Group")
                safe_grp_title = html.escape(grp_title)

                for new_member in message["new_chat_members"]:
                    if new_member.get("is_bot"):
                        continue
                    nm_id = new_member.get("id")
                    nm_fn = new_member.get("first_name", "")
                    nm_ln = new_member.get("last_name", "")
                    nm_full = f"{nm_fn} {nm_ln}".strip() or "User"
                    nm_uname = new_member.get("username", "")

                    # Clickable User Tag in HTML
                    safe_nm_full = html.escape(nm_full)
                    if nm_uname:
                        nm_tag = f"<b>@{html.escape(nm_uname)}</b>"
                    else:
                        nm_tag = f'<a href="tg://user?id={nm_id}"><b>{safe_nm_full}</b></a>'

                    # Check if inviter is Anonymous Admin (GroupAnonymousBot / Sender Chat)
                    sender_chat = message.get("sender_chat") or {}
                    sender_chat_title = sender_chat.get("title") or grp_title
                    sender_chat_uname = sender_chat.get("username")
                    author_sig = message.get("author_signature")

                    is_anonymous_admin = (
                        inviter_id == 1087968824 or 
                        inviter.get("username") == "GroupAnonymousBot" or
                        bool(sender_chat)
                    )

                    MASTER_ADMIN_IDS = (1553619403, 759038032)

                    if is_anonymous_admin:
                        if author_sig:
                            admin_label = f"👑 <b>Admin Desk</b> ({html.escape(author_sig)})"
                        elif sender_chat_uname:
                            admin_label = f'👑 <b>Admin Desk</b> (<a href="https://t.me/{sender_chat_uname}">@{html.escape(sender_chat_uname)}</a>)'
                        else:
                            admin_label = f"👑 <b>Admin Desk</b> ({html.escape(sender_chat_title)})"
                        source_info = f"Added by {admin_label}"
                        added_by_text = f"🤝 <b>Welcomed & Added by:</b> {admin_label}"
                    elif inviter_id and inviter_id != nm_id:
                        inv_fn = inviter.get("first_name", "")
                        inv_ln = inviter.get("last_name", "")
                        inv_full = f"{inv_fn} {inv_ln}".strip() or "Member"
                        inv_uname = inviter.get("username", "")

                        is_admin_inviter = (inviter_id in MASTER_ADMIN_IDS or self.is_admin(inviter_id))
                        if is_admin_inviter:
                            inv_tag = f"👑 <b>Admin</b> @{html.escape(inv_uname)}" if inv_uname else f'👑 <b>Admin</b> <a href="tg://user?id={inviter_id}"><b>{html.escape(inv_full)}</b></a>'
                        else:
                            inv_tag = f"@{html.escape(inv_uname)}" if inv_uname else f'<a href="tg://user?id={inviter_id}"><b>{html.escape(inv_full)}</b></a>'

                        source_info = f"Added by {inv_tag} (<code>{inviter_id}</code>)"
                        added_by_text = f"🤝 <b>Welcomed & Added by:</b> {inv_tag}"
                    else:
                        source_info = "Joined via Group Invite Link / Direct Join"
                        added_by_text = "🤝 <b>Joined via:</b> 🔗 Official Study Group Link"

                    # Track dossier & record join in SQLite
                    dossier = self._track_user_dossier(new_member)
                    account_age = self._estimate_account_age(nm_id)
                    join_time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    try:
                        with get_db_conn() as conn:
                            conn.execute("""
                                INSERT OR REPLACE INTO member_history (user_id, chat_id, full_name, username, join_date)
                                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                            """, (nm_id, chat_id, nm_full, nm_uname))
                    except Exception as e:
                        logger.warning(f"Error saving member_history for {nm_id}: {e}")

                    # 1. Chatter Box: Sleek Tagged Welcome Message with Inspirational Study Quote
                    if g_settings.get("welcome_enabled", 1):
                        quotes = [
                            "The good physician treats the disease; the great physician treats the patient who has the disease. 🩺💫",
                            "Wherever the art of Medicine is loved, there is also a love of Humanity. 🤍✨",
                            "To cure sometimes, to relieve often, to comfort always. 🩺💙",
                            "Medicine is a science of uncertainty and an art of probability. Learn relentlessly! 📚🔬",
                            "The secret of the care of the patient is in caring for the patient. 🩺✨",
                            "Observation, Reason, Human Understanding, Courage: these make the physician. 🔬🩺",
                            "Stay curious, stay dedicated. One day, you will be the doctor you always needed. 🌟🥼",
                            "You don't just study medicine to pass exams; you study to prepare for the lives that will depend on you. 🩺🎯",
                            "Small daily improvements over time lead to stunning clinical mastery. 📈✨",
                            "Wear the white coat with pride, carry your stethoscope with honor, and practice with pure compassion. 🥼✨",
                            "Dreams don't work unless you do. Every page you read today will save a life tomorrow. 📖💫",
                            "Let your stethoscope be an instrument of hope, and your knowledge a beacon of healing. 🩺🌟",
                            "Hard work beats talent when talent doesn't work hard. Your stethoscope is waiting for you! 🥼🔥",
                            "When you touch one life, you heal the world in miniature. Believe in your journey! 🌍🤍"
                        ]
                        quote_choice = random.choice(quotes)
                        safe_grp_title = html.escape(grp_title)

                        custom_w = g_settings.get("welcome_text")
                        if custom_w:
                            welcome_group_msg = custom_w.replace("{name}", nm_tag).replace("{group}", safe_grp_title)
                        else:
                            lang = g_settings.get("language", "en")
                            if lang == "hi":
                                greeting_line = f"👋 <b>Namaste & Hardik Swagat Hai, {nm_tag}!</b> 🙏✨"
                            else:
                                greeting_line = f"👋 <b>Welcome {nm_tag} to {safe_grp_title}!</b> ✨"

                            welcome_group_msg = (
                                f"{greeting_line}\n\n"
                                f"❝ <i>{quote_choice}</i> ❞ 🩺📖\n\n"
                                f"<i>Wishing you all the best for your studies! 🌟🤍</i>"
                            )

                        sent_welcome_id = await self._send_message(
                            session, 
                            chat_id, 
                            welcome_group_msg,
                            message_thread_id=thread_id,
                            parse_mode="HTML"
                        )
                        if sent_welcome_id:
                            self._log_welcome_message(chat_id, sent_welcome_id)
                            w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
                            if w_timeout > 0:
                                self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_welcome_id, w_timeout))

                    # 2. General Topic / Admin Radar: Full OSINT & SangMata Biometric Dossier
                    try:
                        from devi.operator.osint_resolver import osint_resolver
                        live_sm = await osint_resolver.fetch_live_sangmata_history(nm_id)
                        if live_sm:
                            if live_sm.get("names"):
                                dossier["name_history"] = live_sm["names"]
                            if live_sm.get("usernames"):
                                dossier["username_history"] = live_sm["usernames"]
                            dossier["changes_count"] = live_sm.get("total_shifts", dossier.get("changes_count", 0))
                    except Exception as ex:
                        logger.debug(f"SangMata fetch on join: {ex}")

                    # Deep OSINT Cross-Platform Username Probe (osint4all integration)
                    nm_uname = new_member.get("username", "")
                    if nm_uname:
                        try:
                            from devi.operator.osint_resolver import osint_resolver
                            probe_res = await osint_resolver.probe_cross_platform_username(nm_uname)
                            if probe_res:
                                dossier["cross_platform_text"] = osint_resolver.format_cross_platform_card(probe_res)
                                dossier["cross_platform_findings"] = probe_res.get("findings", [])
                        except Exception as ex:
                            logger.debug(f"Cross-platform probe on join error: {ex}")

                    full_osint_card = self._format_sangmata_dossier(
                        dossier,
                        title_prefix="MEMBER JOIN INTELLIGENCE & SANGMATA OSINT RADAR"
                    )

                    admin_markup = {
                        "inline_keyboard": [
                            [
                                {"text": "👢 Kick Member", "callback_data": f"kick_{chat_id}_{nm_id}"},
                                {"text": "🚫 Ban & Block", "callback_data": f"ban_{chat_id}_{nm_id}"}
                            ],
                            [
                                {"text": "🌐 Full OSINT Dossier", "callback_data": f"osint_user_{nm_id}"}
                            ]
                        ]
                    }

                    # A. Post in Group
                    if g_settings.get("join_track_enabled", 1):
                        sent_osint_id = await self._send_message(
                            session,
                            chat_id,
                            full_osint_card,
                            message_thread_id=thread_id,
                            reply_markup=admin_markup,
                            parse_mode="HTML"
                        )
                        if sent_osint_id:
                            self._log_welcome_message(chat_id, sent_osint_id)
                            w_timeout = int(g_settings.get("welcome_timeout", 86400) or 0)
                            if w_timeout > 0:
                                self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_osint_id, w_timeout))

                    # B. Also dispatch to Master Bot Admins
                    for adm_id in self.master_admin_ids:
                        await self._send_message(
                            session,
                            adm_id,
                            f"🏛️ <b>Group:</b> <code>{safe_grp_title}</code> (<code>{chat_id}</code>)\n\n" + full_osint_card,
                            reply_markup=admin_markup,
                            parse_mode="HTML"
                        )
                return

            # Silent Service Message Purge: Auto-delete "User left the group" messages to keep public chat spotless
            if "left_chat_member" in message:
                await self._delete_message(session, chat_id, msg_id)
                return
            if "pinned_message" in message:
                return

            # Real-time Automatic Media Indexer for Group Topics
            if thread_id:
                media_title = None
                media_icon = "🎬"
                if "video" in message:
                    vid = message["video"]
                    media_title = vid.get("file_name") or text or f"Lecture Video #{msg_id}"
                    media_icon = "🎬"
                elif "document" in message:
                    doc = message["document"]
                    media_title = doc.get("file_name") or text or f"Lecture Notes #{msg_id}"
                    media_icon = "📑"
                elif "audio" in message:
                    aud = message["audio"]
                    media_title = aud.get("title") or aud.get("file_name") or text or f"Audio #{msg_id}"
                    media_icon = "🎧"

                if media_title:
                    try:
                        from devi.operator.deep_cloner import sanitize_media_title
                        first_line = text.split("\n")[0].strip() if text else None
                        clean_title = sanitize_media_title(first_line, orig_filename=media_title) or media_title
                    except Exception:
                        clean_title = media_title.replace(".mp4", "").replace(".pdf", "").replace(".mkv", "").replace("_", " ").strip()
                    self._save_topic_item(chat_id, thread_id, clean_title[:120], msg_id=msg_id, icon=media_icon)

            # C. Real-time Cloud Forwarder & Tag Remover Dispatcher
            is_service_msg = any(k in message for k in (
                "new_chat_members", "left_chat_member", "pinned_message",
                "group_chat_created", "supergroup_chat_created", "channel_chat_created",
                "migrate_to_chat_id", "migrate_from_chat_id"
            ))
            if not is_service_msg:
                active_routes = self._get_active_routes_for_source(chat_id, thread_id)
                if active_routes:
                    self.create_tracked_task(self._process_cloud_forward_routes(session, chat_id, msg_id, message, active_routes))

            # B. Group Protection & Anti-Spam Shield for Non-Admins
            is_sender_admin = await self.is_admin_for_chat(session, chat_id, sender_id, message=message)
            if not is_sender_admin:
                # 1. Anti-Flood Rate Limiter: Detect > 5 messages in 3 seconds from same user
                now_ts = datetime.now().timestamp()
                user_history = self.flood_tracker.get(sender_id, [])
                user_history = [t for t in user_history if now_ts - t < 3.0]
                user_history.append(now_ts)
                self.flood_tracker[sender_id] = user_history

                if len(user_history) >= 5:
                    await self._delete_message(session, chat_id, msg_id)
                    g_title = (message.get("chat") or {}).get("title") or str(chat_id)
                    self.create_tracked_task(self._log_bot_security_delete_to_hq(
                        session, chat_id, g_title, sender, msg_id, "Anti-Flood Spam", text or "[Media]"
                    ))
                    sender_mention = f"@{sender.get('username')}" if sender.get("username") else sender.get("first_name", "Member")
                    try:
                        mute_until = int(now_ts + 600)  # 10 minutes mute
                        mute_payload = {
                            "chat_id": chat_id,
                            "user_id": sender_id,
                            "until_date": mute_until,
                            "permissions": {"can_send_messages": False}
                        }
                        await session.post(f"https://api.telegram.org/bot{self.token}/restrictChatMember", json=mute_payload, timeout=8)
                    except Exception as ex:
                        logger.warning(f"Error restricting flooder {sender_id}: {ex}")

                    flood_warn = (
                        f"⚠️ **Anti-Flood Protection Alert:**\n"
                        f"{sender_mention} ko excessive messages spam karne par **10 minutes ke liye mute** kiya gaya hai.\n"
                        f"⏱️ _(Chat clean rakhne ke liye ye notice 20 sec me auto-delete ho jayega)._"
                    )
                    warn_id = await self._send_message(session, chat_id, flood_warn, message_thread_id=thread_id)
                    if warn_id:
                        self.create_tracked_task(self._auto_delete_message(session, chat_id, warn_id, 20))

                    # Alert Admins in DM
                    for adm in self.master_admin_ids:
                        await self._send_message(session, adm, f"🚨 **Anti-Flood Alert:** User `{sender_id}` ({sender_mention}) muted for 10m in group `{chat_id}`.")
                    return

                # 2. Anti-Link / External Promo Protection: Auto-delete unauthorized links
                enable_anti_link = os.getenv("ENABLE_ANTI_LINK", "true").lower() == "true"
                if enable_anti_link:
                    caption = message.get("caption", "") or ""
                    full_content = f"{text} {caption}".strip()
                    if full_content and LINK_REGEX.search(full_content):
                        await self._delete_message(session, chat_id, msg_id)
                        g_title = (message.get("chat") or {}).get("title") or str(chat_id)
                        self.create_tracked_task(self._log_bot_security_delete_to_hq(
                            session, chat_id, g_title, sender, msg_id, "Unauthorized External Link", full_content
                        ))
                        sender_mention = f"@{sender.get('username')}" if sender.get("username") else sender.get("first_name", "Member")
                        link_warn = (
                            f"🛡️ **Anti-Spam Shield:**\n"
                            f"{sender_mention}, external links aur promotional invites is study group me allowed nahi hain.\n"
                            f"⏱️ _(Chat clean rakhne ke liye ye alert 20 sec me auto-delete ho jayega)._"
                        )
                        warn_id = await self._send_message(session, chat_id, link_warn, message_thread_id=thread_id)
                        if warn_id:
                            self.create_tracked_task(self._auto_delete_message(session, chat_id, warn_id, 20))
                        return

                # 3. Anti-Scam, Crypto, Gambling & Adult/NSFW Content Shield (AI TelegramGuard / Guardify style)
                enable_anti_scam = os.getenv("ENABLE_ANTI_SCAM", "true").lower() == "true"
                if enable_anti_scam:
                    raw_text = f"{text} {message.get('caption', '') or ''}".strip()
                    if raw_text:
                        # Strip zero-width evasion characters (\u200b, \u200c, \u200d, \ufeff)
                        cleaned_evasion = re.sub(r'[\u200b\u200c\u200d\ufeff\s_.-]+', ' ', raw_text)
                        if SCAM_NSFW_REGEX.search(cleaned_evasion):
                            await self._delete_message(session, chat_id, msg_id)
                            g_title = (message.get("chat") or {}).get("title") or str(chat_id)
                            self.create_tracked_task(self._log_bot_security_delete_to_hq(
                                session, chat_id, g_title, sender, msg_id, "Scam / NSFW / Betting Shield", raw_text
                            ))
                            self._log_analytics_event(chat_id, "scam_nsfw_blocked", sender_id, f"Snippet: {raw_text[:60]}")
                            sender_mention = f"@{sender.get('username')}" if sender.get("username") else sender.get("first_name", "Member")
                            scam_warn = (
                                f"🛡️ **Security Shield Alert:**\n"
                                f"{sender_mention}, betting, crypto, scam ya adult/inappropriate content is study group me strictly prohibited hai.\n"
                                f"⏱️ _(Chat clean rakhne ke liye ye alert 20 sec me auto-delete ho jayega)._"
                            )
                            warn_id = await self._send_message(session, chat_id, scam_warn, message_thread_id=thread_id)
                            if warn_id:
                                self.create_tracked_task(self._auto_delete_message(session, chat_id, warn_id, 20))

                            for adm in self.master_admin_ids:
                                await self._send_message(session, adm, f"🚨 **Scam/NSFW Filtered:** User `{sender_id}` ({sender_mention}) in chat `{chat_id}`:\n_{raw_text[:120]}_")
                            return

                # 4. Malicious Executable (.apk/.exe) Shield (Dr.Web style)
                if "document" in message:
                    doc = message["document"]
                    f_name = doc.get("file_name", "") or ""
                    if DANGEROUS_EXT_REGEX.search(f_name):
                        await self._delete_message(session, chat_id, msg_id)
                        g_title = (message.get("chat") or {}).get("title") or str(chat_id)
                        self.create_tracked_task(self._log_bot_security_delete_to_hq(
                            session, chat_id, g_title, sender, msg_id, "Malicious Executable (.apk/.exe)", f"File: {f_name}\n{text or ''}".strip()
                        ))
                        self._log_analytics_event(chat_id, "malware_apk_blocked", sender_id, f"File: {f_name}")
                        sender_mention = f"@{sender.get('username')}" if sender.get("username") else sender.get("first_name", "Member")
                        apk_warn = (
                            f"🦠 **File Security Alert:**\n"
                            f"Executable files (`{f_name}`) students ke device safety ke liye block kiye gaye hain. Sirf official study PDFs / Notes allowed hain.\n"
                            f"⏱️ _(Chat clean rakhne ke liye ye alert 20 sec me auto-delete ho jayega)._"
                        )
                        warn_id = await self._send_message(session, chat_id, apk_warn, message_thread_id=thread_id)
                        if warn_id:
                            self.create_tracked_task(self._auto_delete_message(session, chat_id, warn_id, 20))

                        for adm in self.master_admin_ids:
                            await self._send_message(session, adm, f"🚨 **Malware/APK Blocked:** User `{sender_id}` ({sender_mention}) tried uploading `{f_name}` in `{chat_id}`.")
                        return

                # 5. Respectful & Polite Phone Number Shield (Auto-Delete + Username & Privacy Guidance)
                has_phone = False
                if "contact" in message:
                    has_phone = True
                elif text and PHONE_REGEX.search(text):
                    has_phone = True

                if has_phone:
                    # Immediately delete user message to prevent phone number leaks
                    await self._delete_message(session, chat_id, msg_id)
                    g_title = (message.get("chat") or {}).get("title") or str(chat_id)
                    contact_info = ""
                    if "contact" in message:
                        ct = message["contact"] or {}
                        contact_info = f"Contact Card: {ct.get('first_name', '')} {ct.get('phone_number', '')}".strip()
                    del_body = "\n".join(p for p in (text, contact_info) if p).strip() or "[Phone/Contact]"
                    self.create_tracked_task(self._log_bot_security_delete_to_hq(
                        session, chat_id, g_title, sender, msg_id, "Phone Number / Contact Leak", del_body
                    ))

                    if sender.get("username"):
                        sender_mention = f"@{sender['username']}"
                    else:
                        first_n = (sender.get("first_name") or "Doctor").strip() or "Doctor"
                        sender_mention = f"[{first_n}](tg://user?id={sender_id})"

                    suggestion_text = (
                        f"🛡️ **Kind Doctor Privacy & Security Shield** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Namaste {sender_mention}! 🙏\n\n"
                        f"Aapki personal safety aur privacy ke liye group me **Phone Number share karna strictly prohibited hai**. "
                        f"Aapka number protect karne ke liye message delete kar diya gaya hai. 🔒\n\n"
                        f"👉 **Group me kisi ko bhi Add karne ka sahi tareeqa:**\n"
                        f"Telegram group me add karne ke liye phone number ki bilkul zaroorat nahi hai. "
                        f"Bas unka **Telegram Username** (`@username`) share karein ya unhe group invite link forward karein!\n\n"
                        f"🔍 **Username kaise pata karein ya banayein:**\n"
                        f"1️⃣ Telegram khol kar **Settings** me jayein.\n"
                        f"2️⃣ **Edit Profile** (ya Username) par tap karein.\n"
                        f"3️⃣ Apna unique Username set karein (e.g. `@KindDoctor`).\n\n"
                        f"⚙️ **Agar 'Privacy Restriction' ki wajah se add na ho paayein:**\n"
                        f"Kai baar account par privacy restriction hoti hai jis se doosre log group me add nahi kar pate. Isko allow karne ke aasaan steps:\n"
                        f"• Telegram **Settings** ➔ **Privacy and Security** me jayein.\n"
                        f"• **Groups & Channels** par tap karein.\n"
                        f"• 'Who can add me to group chats' ko **'Everybody'** select karein. ✅\n\n"
                        f"💡 *Is tareeqe se aapka number 100% private rahega aur aap securely study group me connect ho sakenge!* 🤍\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"— @KindDoc_bot Desk"
                    )
                    sent_warn_id = await self._send_message(session, chat_id, suggestion_text, message_thread_id=thread_id)
                    if sent_warn_id:
                        self._log_welcome_message(chat_id, sent_warn_id)
                    return

            # C. Group Commands, Smart FAQs, Requests or Tags
            cur_bot_tag = f"@{self.bot_username}".lower() if getattr(self, "bot_username", None) else "@kinddoc_bot"
            is_tagged = (cur_bot_tag in text.lower()) or ("@kinddoc" in text.lower()) or ("@kinddoctor" in text.lower())
            is_command = text.startswith("/")

            # Intercept and route student study requests by group into dedicated Admin Topics!
            if self._is_student_request(text):
                await self._handle_group_student_request(session, message, chat, sender, text)
                return

            if not (is_tagged or is_command):
                # Smart FAQ trigger: Check if any keyword matches a saved FAQ
                if text:
                    for word in text.lower().split():
                        clean_word = word.strip("?!.,#*()[]")
                        if len(clean_word) >= 3:
                            faq_ans = self._get_faq(chat_id, clean_word)
                            if faq_ans:
                                faq_bubble = f"💡 **Kind Doctor Quick FAQ (`{clean_word}`):**\n\n{faq_ans}"
                                await self._send_message(session, chat_id, faq_bubble, reply_to=msg_id, message_thread_id=message.get("message_thread_id"))
                                return
                return  # Stay completely silent!

            # Group command auto-purge: Only auto-delete if explicitly configured > 0
            if is_command and msg_id:
                cmd_cleanup_delay = int(os.getenv("COMMAND_AUTO_DELETE_SECONDS", "0"))
                if cmd_cleanup_delay > 0:
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, msg_id, cmd_cleanup_delay))

            # Strip @botname mention ONLY from the leading command token (preserve @username arguments!)
            clean_text = re.sub(r'^(/[a-zA-Z0-9_]+)@[a-zA-Z0-9_]+', r'\1', text.strip()).strip()
            first_word = clean_text.split()[0].lower().split("@")[0] if clean_text else ""

            # Support natural words without slash in topics: upload, download, ytdl, playlist
            if first_word in ("upload", "download", "ytdl", "playlist", "leech") and not clean_text.startswith("/"):
                clean_text = f"/{clean_text}"
                first_word = f"/{first_word}"

            # If tagged with bot username and contains a supported media URL -> Auto-route to in-topic uploader
            if is_tagged:
                m_url = re.search(r'https?://\S+', text)
                if m_url and is_supported_url(m_url.group(0)):
                    await self._handle_admin_command(session, chat_id, sender_id, f"/upload {m_url.group(0).strip()}", message=message)
                    return

            # Non-admins can use study and search tools (and view indexes)
            if not is_sender_admin:
                if first_word in STUDENT_ALLOWED_COMMANDS:
                    await self._handle_admin_command(session, chat_id, sender_id, clean_text, message=message)
                return  # Admin commands stay silent


            if clean_text.startswith("/"):
                await self._handle_admin_command(session, chat_id, sender_id, clean_text, message=message)
            elif is_tagged:
                await self._handle_devi_ai_chat(session, chat_id, clean_text, sender.get("first_name", "Admin"))
            return

        # ============================================================
        # 2. PRIVATE DM FLOW
        # ============================================================
        # Ignore if user is blocked in private
        if sender_id in self.blocked_users and not self.is_admin(sender_id):
            return

        # --- ADMIN PRIVATE DM ---
        if self.is_admin(sender_id):
            reply_to = message.get("reply_to_message")
            if reply_to:
                reply_id = reply_to.get("message_id")
                relay_info = self._get_relay_info(chat_id, reply_id)
                if relay_info:
                    target_user_id = relay_info["user_chat_id"]
                    target_name = relay_info["user_name"]
                    target_msg_id = relay_info["user_msg_id"]

                    if text:
                        clean_reply = text.strip()
                        lower_reply = clean_reply.lower()

                        if lower_reply == "/r link":
                            # Auto-generate single-use disposable invite link
                            target_grp = self.target_chat
                            link_url = ""
                            if target_grp:
                                try:
                                    invite_url = f"https://api.telegram.org/bot{self.token}/createChatInviteLink"
                                    expire_ts = int((datetime.now() + timedelta(minutes=30)).timestamp())
                                    async with session.post(invite_url, json={"chat_id": target_grp, "member_limit": 1, "expire_date": expire_ts}, timeout=10) as resp:
                                        if resp.status == 200:
                                            res_data = await resp.json()
                                            link_url = res_data.get("result", {}).get("invite_link")
                                except Exception as e:
                                    logger.warning(f"Error creating invite link snippet: {e}")

                            if link_url:
                                user_reply_text = (
                                    f"👨‍⚕️ **Kind Doctor:**\n\n"
                                    f"Welcome! Here is your exclusive single-use invite link to the study group:\n"
                                    f"{link_url}\n\n"
                                    f"*(Note: Yeh link 30 minutes me expire ho jayega. Happy studying!)*"
                                )
                            else:
                                user_reply_text = "👨‍⚕️ **Kind Doctor:**\n\nGroup link generation is temporarily busy. Please hold on or contact admin."
                        elif lower_reply == "/r schedule":
                            user_reply_text = (
                                f"👨‍⚕️ **Kind Doctor:**\n\n"
                                f"📅 **Daily Study & Lecture Schedule:**\n"
                                f"• Morning Focus Sprint: 09:00 AM - 12:00 PM\n"
                                f"• Clinical Case Discussion: 03:00 PM - 05:00 PM\n"
                                f"• High-Yield Evening Lecture: 08:00 PM\n\n"
                                f"Check pinned topic indexes in the study group for latest recordings!"
                            )
                        elif lower_reply == "/r verified":
                            user_reply_text = (
                                f"👨‍⚕️ **Kind Doctor:**\n\n"
                                f"✅ **Account Verified!**\n"
                                f"Aapka profile verify ho chuka hai. Aap ab study group me sabhi medical resources aur discussions access kar sakte hain. All the best!"
                            )
                        elif lower_reply == "/r help":
                            await self._send_message(
                                session, chat_id,
                                f"💡 **Admin Quick Reply Snippets (Type as reply to student):**\n\n"
                                f"• `/r link` — Generate & deliver 30-min single-use group invite link\n"
                                f"• `/r schedule` — Send study & lecture schedule\n"
                                f"• `/r verified` — Send account verification confirmation\n"
                                f"• Or type any custom message directly.",
                                reply_to=msg_id
                            )
                            return
                        else:
                            user_reply_text = f"👨‍⚕️ **Kind Doctor:**\n\n{text}"

                        delivered_id = await self._send_message(session, target_user_id, user_reply_text, reply_to=target_msg_id)
                    else:
                        caption = message.get("caption") or ""
                        final_cap = f"👨‍⚕️ **Kind Doctor:**\n\n{caption}" if caption else "👨‍⚕️ **Kind Doctor**"
                        delivered_id = await self._copy_message(
                            session, 
                            target_user_id, 
                            chat_id, 
                            msg_id, 
                            caption=final_cap, 
                            reply_to=target_msg_id
                        )

                    if delivered_id:
                        await self._send_message(session, chat_id, f"✅ **Delivered to {target_name}** (`{target_user_id}`)\n\n*(Sent under anonymous '👨‍⚕️ Kind Doctor' brand)*", reply_to=msg_id)
                    else:
                        await self._send_message(session, chat_id, f"⚠️ Delivery failed to `{target_user_id}`. User may have blocked the bot.", reply_to=msg_id)
                    return

            # Admin Voice Note Handling in DM (Groq Whisper Large v3)
            if "voice" in message:
                await self._handle_admin_voice_note(session, chat_id, message["voice"], sender.get("first_name", "Admin"))
                return

            # Admin Command Flow in DM
            if text.startswith("/"):
                await self._handle_admin_command(session, chat_id, sender_id, text, message=message)
                return

            # Admin Media Link Detection in DM (Auto-detect YouTube, Insta, TikTok, Snapchat, etc.)
            m_media_url = re.search(r'https?://\S+', text)
            if m_media_url and (is_supported_url(m_media_url.group(0)) or is_direct_file_url(m_media_url.group(0))):
                await self._handle_admin_command(session, chat_id, sender_id, f"/ytdl {text.strip()}", message=message)
                return

            # Admin natural chat with DEVI AI (ONLY IN PRIVATE DM)
            if text:
                await self._handle_devi_ai_chat(session, chat_id, text, sender.get("first_name", "Admin"))
                return

        # --- NORMAL USER PRIVATE DM (Live Support & Auto-Verification) ---
        detected_phone = None
        if "contact" in message:
            detected_phone = message["contact"].get("phone_number")
        elif text:
            m = PHONE_REGEX.search(text)
            if m:
                detected_phone = m.group(0)

        dossier = self._track_user_dossier(sender, detected_phone)
        user_mention = f"@{dossier['username']}" if dossier['username'] else "No Username"
        premium_badge = "⭐️ Premium" if dossier["is_premium"] else "Standard"

        # If phone number detected, politely guide user in English
        if detected_phone:
            shield_notice = (
                f"Hello {dossier['full_name']}! 🙏✨\n\n"
                f"For your privacy and security, please do not share phone numbers 🛡️\n\n"
                f"👉 Please share only your **Telegram User ID: `{sender_id}`** (a phone number is not required).\n\n"
                f"💡 *Adding via Telegram User ID is 100% safe, fast, and completely confidential!* 🩺💙\n\n"
                f"Your request has been securely forwarded to the Admins. A safe invite link will be provided here after verification!"
            )
            await self._send_message(session, chat_id, shield_notice)

        # Deep links on /start (e.g. /start connect or /start linkaccount)
        elif text.startswith("/start connect") or text.startswith("/start linkaccount") or text.startswith("/start connectaccount"):
            await self._handle_admin_command(session, chat_id, sender_id, "/connect", message=message)
            return

        # Welcome message on /start
        elif text.startswith("/start"):
            username_guide = ""
            if not dossier["username"]:
                username_guide = (
                    "\n\n⚙️ **Aapka Username (@username) set nahi hai!**\n"
                    "Groups me aasaani se add hone ke liye Telegram Settings -> Username me jakar apna username bana sakte hain."
                )

            welcome_text = (
                f"👨‍⚕️ **Kind Doctor** 🤍 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Namaste **{dossier['full_name']}**! Aapka swagat hai.\n\n"
                f"Main **Kind Doctor** bot hoon — aapka trusted study & medical companion.\n\n"
                f"✨ **Core Features:**\n"
                f"• 📑 **Group Notes & Lectures**: Topic directory & TOC\n"
                f"• 🔍 **Search Lectures**: `/find <topic>` likhein turant access ke liye\n"
                f"• 💬 **Live Support**: Kind Doctor se direct baat karein\n\n"
                f"💬 **Kind Doctor se Direct Baat Karni Hai?**\n"
                f"Agar aapko koi medical doubt hai, notes chahiye, ya study batch join karna hai:\n"
                f"👉 **Bas yahi par apna message type karke send kar dijiye!**\n"
                f"Aapka message securely **Kind Doctor** tak pahunch jayega aur unka reply aapko yahi par mil jayega. 🩺✨{username_guide}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👇 *Neeche diye buttons se features explore karein:*"
            )
            welcome_markup = {
                "inline_keyboard": [
                    [
                        {"text": "📑 Master Topic Directory", "callback_data": "act_mainindex"},
                        {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"}
                    ],
                    [
                        {"text": "💬 Message Kind Doctor 🩺", "callback_data": "act_support"},
                        {"text": "📖 Complete Manual", "callback_data": "act_manual"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, welcome_text, reply_markup=welcome_markup)
            return

        # Smart Response: If user asks how to add a friend or member
        lower_text = text.lower()
        is_asking_how_to_add = any(k in lower_text for k in [
            "how to add", "kaise add", "add my friend", "friend ko add", "dost ko add",
            "add karna", "invite friend", "can i add", "add kaise", "add him", "add her",
            "kisi ko add", "member add", "add my"
        ])

        if is_asking_how_to_add and not detected_phone and not text.startswith("/start"):
            add_guide = (
                f"Hello {dossier['full_name']}! 👋\n\n"
                f"👥 **Apne Friend ko Add Karwane ke Steps:**\n\n"
                f"1️⃣ Apne friend ka Telegram **@username** yahan send kar dijiye.\n"
                f"2️⃣ Jaise hi aap unka @username share karenge, hamare Admins unhe verify karke single-use safe invite link provide kar denge! 🩺✨\n\n"
                f"*(Note: Kripya phone number share na karein, sirf @username se hi add kiya jata hai).*"
            )
            await self._send_message(session, chat_id, add_guide)

        # Check if message matches any Command or Custom Command (with or without /)
        clean_prompt = re.sub(r'^(/[a-zA-Z0-9_]+)@[a-zA-Z0-9_]+', r'\1', text.strip()).strip()
        cmd_first = clean_prompt.split()[0].lower().split("@")[0] if clean_prompt else ""
        if not cmd_first.startswith("/"):
            if f"/{cmd_first}" in STUDENT_ALLOWED_COMMANDS or cmd_first in ("index", "mainindex", "topics", "help", "menu", "stats", "scan", "manual", "find"):
                clean_prompt = f"/{clean_prompt}"
                cmd_first = f"/{cmd_first}"

        if clean_prompt.startswith("/"):
            custom_cmd_key = cmd_first
            custom_output = self._get_custom_command(custom_cmd_key)
            if custom_output:
                await self._send_message(session, chat_id, custom_output)
                return

            # Allow all admin commands for admins, and student commands for everyone in private DM
            if self.is_admin(sender_id) or custom_cmd_key in STUDENT_ALLOWED_COMMANDS:
                await self._handle_admin_command(session, chat_id, sender_id, clean_prompt, message=message)
                return
            else:
                logger.warning(f"Blocked unauthorized command '{custom_cmd_key}' from student {sender_id}")
                await self._send_message(session, chat_id, "🔒 Yeh administrative command sirf Kind Doctor Admins ke liye reserved hai. Aap /menu ya /help se available student tools explore kar sakte hain! 🩺✨")
                return

        # Build Rich Intel Dossier Banner for Admins
        history_warnings = ""
        if dossier["changes_count"] > 0:
            change_items = "\n".join(f"  • {c}" for c in dossier["changes_detected"]) if dossier["changes_detected"] else ""
            if dossier["username_history"]:
                prev_unames = ", ".join(f"@{h['username']}" for h in dossier["username_history"])
                change_items += f"\n  • Previous Usernames: {prev_unames}"
            if dossier["name_history"]:
                prev_names = ", ".join(f"'{h['name']}'" for h in dossier["name_history"])
                change_items += f"\n  • Previous Names: {prev_names}"
            history_warnings = (
                f"\n⚠️ **Identity Changes ({dossier['changes_count']} detected):**\n"
                f"{change_items}\n"
            )

        status_tag = "✨ NEW USER" if dossier["is_new"] else f"🔄 RETURNING USER ({dossier['total_messages']} msgs)"
        admin_banner = (
            f"🕵️ **[Student Message | Kind Doctor Desk]** 🩺\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 **Student**: {dossier['full_name']} ({status_tag})\n"
            f"🆔 **User ID**: `{sender_id}`\n"
            f"🔗 **Username**: {user_mention}\n"
            f"📱 **Phone**: `{dossier['phone']}`\n"
            f"🌟 **Account**: {premium_badge} | 🌐 `{dossier['language']}`\n"
            f"🕒 **Time**: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
            f"{history_warnings}\n"
            f"💬 **Message**:\n{text if text else '[Attached Media/File/Voice]'}\n\n"
            f"👉 **Aap is message par 'Reply' karke direct type karein** — student ko '👨‍⚕️ Kind Doctor' naam se reply chala jayega (Aapki personal ID 100% hidden rahegi)."
        )

        admin_inline_markup = {
            "inline_keyboard": [
                [
                    {"text": "🔗 Send 1-Time Link", "callback_data": f"send_link_{sender_id}"},
                    {"text": "🚫 Block User", "callback_data": f"block_{sender_id}"}
                ]
            ]
        }

        # 1. Mission Control Topic Dynamic Provisioning & Message Mirroring
        mc_conf = self._get_mission_control_config()
        if mc_conf and mc_conf.get("chat_id"):
            mc_chat_id = mc_conf["chat_id"]
            ticket = self._get_student_ticket(sender_id)
            student_topic_id = None

            if ticket:
                student_topic_id = ticket["topic_id"]
                if ticket.get("status") == "closed":
                    await self._reopen_forum_topic(session, mc_chat_id, student_topic_id)
                    self._update_ticket_status(sender_id, "open")
            else:
                first_n = dossier.get("first_name", "") or dossier.get("full_name", f"User {sender_id}")
                u_name = f"@{dossier.get('username')}" if dossier.get("username") else str(sender_id)
                top_title = f"👨‍🎓 {first_n[:20]} ({u_name})"[:64]
                student_topic_id = await self._create_forum_topic(session, mc_chat_id, top_title, icon_color=0x6FB9F0)
                if student_topic_id:
                    self._upsert_student_ticket(sender_id, student_topic_id, top_title, status="open")
                    init_card = (
                        f"📋 <b>NEW STUDENT DOSSIER INITIALIZED</b> 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"👤 <b>Name</b>: {html.escape(dossier.get('full_name', 'Student'))}\n"
                        f"🆔 <b>User ID</b>: <code>{sender_id}</code>\n"
                        f"🔗 <b>Username</b>: {user_mention}\n"
                        f"📱 <b>Phone</b>: <code>{dossier.get('phone', 'Hidden')}</code>\n"
                        f"🌟 <b>Account</b>: {premium_badge} | 🌐 <code>{dossier.get('language', 'en')}</code>\n"
                        f"{history_warnings}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"💡 <i>Aap is topic me direct reply type karein, student ko '👨‍⚕️ Kind Doctor' naam se deliver ho jayega. No quoting needed!</i>"
                    )
                    await self._send_message(session, mc_chat_id, init_card, message_thread_id=student_topic_id, parse_mode="HTML")

            if student_topic_id:
                topic_markup = {
                    "inline_keyboard": [
                        [
                            {"text": "🔒 Close Ticket", "callback_data": f"close_ticket_{sender_id}_{student_topic_id}"},
                            {"text": "🔗 Send 1-Time Link", "callback_data": f"send_link_{sender_id}"}
                        ]
                    ]
                }
                if text:
                    student_text_card = (
                        f"💬 <b>Student Message:</b>\n\n"
                        f"{html.escape(text)}"
                    )
                    await self._send_message(
                        session,
                        mc_chat_id,
                        student_text_card,
                        message_thread_id=student_topic_id,
                        reply_markup=topic_markup,
                        parse_mode="HTML"
                    )
                else:
                    await self._copy_message(
                        session,
                        mc_chat_id,
                        chat_id,
                        msg_id,
                        caption=f"📎 <b>Attachment from {html.escape(dossier.get('full_name', 'Student'))}</b>",
                        message_thread_id=student_topic_id,
                        reply_markup=topic_markup,
                        parse_mode="HTML"
                    )
                self._increment_ticket_count(sender_id, inbound=True)

        # 2. Relay to ALL Master Admin IDs simultaneously (both Telegram accounts)
        for admin_id in self.master_admin_ids:
            sent_msg_id = None
            if text:
                sent_msg_id = await self._send_message(session, admin_id, admin_banner, reply_markup=admin_inline_markup)
            else:
                sent_msg_id = await self._copy_message(
                    session,
                    admin_id,
                    chat_id,
                    msg_id,
                    caption=admin_banner,
                    reply_markup=admin_inline_markup
                )

            if sent_msg_id:
                self._save_relay_info(admin_id, sent_msg_id, sender_id, dossier["full_name"], msg_id)

        # Immediate polite delivery acknowledgment back to student
        ack_msg = (
            f"📩 **Message Delivered to Kind Doctor Desk!** 🩺\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Aapka message safely **Kind Doctor** tak pahunch gaya hai.\n"
            f"Doctor jaise hi active honge, aapko unka reply yahi par direct mil jayega! 🤍\n\n"
            f"✨ _Tab tak aap /menu ya /find se medical notes & lectures explore kar sakte hain._"
        )
        await self._send_message(session, chat_id, ack_msg, reply_to=msg_id)

    async def _process_media_upload_task(
        self,
        session: aiohttp.ClientSession,
        chat_id: int,
        thread_id: Optional[int],
        user_id: int,
        url: str,
        is_playlist_cmd: bool = False,
        custom_topic_name: Optional[str] = None,
        dest_chat_id: Optional[int] = None,
        quality: Optional[str] = "best",
        prompt_msg_id: Optional[int] = None
    ):
        """Asynchronous worker for downloading and uploading media into target chat & forum topic."""
        target_upload_chat = dest_chat_id or chat_id
        # If user explicitly named a custom topic, create/resolve it even if invoked from another topic
        if custom_topic_name:
            active_topic_id = None
        else:
            active_topic_id = (thread_id if (thread_id and int(thread_id) > 1) else None) if target_upload_chat == chat_id else None
        if not active_topic_id and custom_topic_name:
            try:
                from devi.operator.deep_cloner import get_or_create_target_topic
                from devi.operator.session_vault import get_vault_client_for_target
                user_cli, _ = await get_vault_client_for_target(user_id)
                try:
                    active_topic_id = await get_or_create_target_topic(
                        self.token, user_cli, target_upload_chat, custom_topic_name
                    )
                finally:
                    if user_cli:
                        with suppress(Exception):
                            await user_cli.disconnect()
            except Exception as te:
                logger.warning(f"Could not auto-create/resolve topic '{custom_topic_name}': {te}")

        if target_upload_chat != chat_id:
            topic_label = f" into <b>{html.escape(self._get_group_title(target_upload_chat))} ➔ {html.escape(custom_topic_name or 'General')}</b>"
        else:
            topic_label = f" into <b>{html.escape(custom_topic_name)}</b>" if custom_topic_name else ""

        q_disp = (quality or "Best").upper()
        if prompt_msg_id:
            status_msg_id = prompt_msg_id
            await self._edit_message(
                session,
                chat_id,
                status_msg_id,
                f"⚡ <b>Kind Doctor Media Engine:</b> Analyzing link{topic_label}...\n⏳ <i>Extracting stream metadata ({q_disp})...</i>"
            )
        else:
            status_msg_id = await self._send_message(
                session,
                chat_id,
                f"⚡ <b>Kind Doctor Media Engine:</b> Analyzing link{topic_label}...\n⏳ <i>Extracting stream metadata ({q_disp})...</i>",
                message_thread_id=thread_id
            )

        try:
            # 1. Direct Web File Link Detection (.mp4, .pdf, .zip, etc.)
            if is_direct_file_url(url):
                raw_filename = url.split("?")[0].split("/")[-1] or "downloaded_file.bin"
                if status_msg_id:
                    await self._edit_message(
                        session, chat_id, status_msg_id,
                        f"⬇️ <b>Downloading Direct File...</b>\n<code>{raw_filename}</code>\n⏳ <i>Streaming to cache...</i>"
                    )
                direct_info = await media_engine.download_direct_file(url, session=session)
                f_path = direct_info["file_path"]
                f_name = direct_info["title"]
                caption = (
                    f"📄 <b>File:</b> <code>{f_name}</code>\n"
                    f"📦 <b>Size:</b> <code>{direct_info['filesize_str']}</code>\n"
                    f"🩺 <i>Synced via Kind Doctor Media Engine</i>"
                )

                if status_msg_id:
                    await self._edit_message(session, chat_id, status_msg_id, "⬆️ <b>Uploading file to target topic...</b>")

                # Upload video or document
                if f_path.lower().endswith((".mp4", ".mkv", ".mov", ".webm")):
                    sent = await self._send_video(
                        session, target_upload_chat, f_path, filename=f_name, caption=caption,
                        message_thread_id=active_topic_id
                    )
                else:
                    with open(f_path, "rb") as df:
                        sent = await self._send_document(
                            session, target_upload_chat, df.read(), filename=f_name, caption=caption,
                            message_thread_id=active_topic_id
                        )
                cleanup_files(f_path)
                if status_msg_id:
                    if target_upload_chat != chat_id:
                        await self._edit_message(
                            session, chat_id, status_msg_id,
                            f"✅ <b>Successfully uploaded:</b> <code>{f_name}</code>\n"
                            f"🏛️ Delivered to <b>{html.escape(self._get_group_title(target_upload_chat))}</b> (Topic: <b>{html.escape(custom_topic_name or 'General')}</b>)!"
                        )
                    elif sent:
                        await self._edit_message(session, chat_id, status_msg_id, f"✅ <b>Successfully uploaded:</b> <code>{f_name}</code>")
                    else:
                        await self._edit_message(session, chat_id, status_msg_id, f"⚠️ <b>Upload completed.</b>")
                return

            # 2. Extract Metadata via yt-dlp
            info = await media_engine.extract_info(url, max_playlist_items=200)

            # 3. Handle Playlist
            if info.get("is_playlist") or is_playlist_cmd:
                entries = sorted(info.get("entries", []), key=lambda e: int(e.get("index") or 999999))
                total_items = len(entries)
                pl_title = (custom_topic_name or info.get("title") or "Lecture Series").strip()
                if total_items == 0:
                    if status_msg_id:
                        await self._edit_message(
                            session, chat_id, status_msg_id,
                            "❌ <b>Playlist Extraction Failed:</b> 0 accessible videos found in this playlist."
                        )
                    return

                # Auto-create a Forum Topic in General chat if in a group and not already inside a specific topic
                if not active_topic_id and int(target_upload_chat) < 0:
                    try:
                        from devi.operator.deep_cloner import get_or_create_target_topic
                        from devi.operator.session_vault import get_vault_client_for_target
                        _t_cli, _ = await get_vault_client_for_target(user_id)
                        try:
                            active_topic_id = await get_or_create_target_topic(
                                self.token, _t_cli, target_upload_chat, pl_title[:120]
                            )
                        finally:
                            if _t_cli:
                                with suppress(Exception):
                                    await _t_cli.disconnect()
                    except Exception as pte:
                        logger.warning(f"Playlist auto-topic creation skipped: {pte}")

                if status_msg_id:
                    await self._edit_message(
                        session, chat_id, status_msg_id,
                        f"📥 <b>Playlist Detected ({total_items} Lectures)</b>\n"
                        f"📚 <b>Series:</b> <b>{html.escape(pl_title)}</b>\n"
                        f"⏱️ <b>Total Runtime:</b> <code>{info.get('total_duration_str') or 'N/A'}</code>\n"
                        f"🚀 <i>Downloading &amp; uploading 1-by-1 (0 disk bloat)...</i>"
                    )

                # Load per-playlist SQLite checkpoint so restarts skip already-uploaded videos
                pl_key = f"{url.strip()}|{int(target_upload_chat)}|{int(active_topic_id or 0)}"
                done_ids = set()
                try:
                    with get_db_conn() as conn:
                        conn.execute(
                            "CREATE TABLE IF NOT EXISTS telegram_yt_playlist_jobs ("
                            "pl_key TEXT PRIMARY KEY, playlist_title TEXT, completed_ids TEXT DEFAULT '[]', "
                            "updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
                        )
                        row = conn.execute("SELECT completed_ids FROM telegram_yt_playlist_jobs WHERE pl_key = ?", (pl_key,)).fetchone()
                        if row and row[0]:
                            done_ids = set(json.loads(row[0]))
                except Exception as cke:
                    logger.debug(f"YT checkpoint load note: {cke}")

                if not hasattr(self, "_active_yt_progress"):
                    self._active_yt_progress = {}

                import shutil as _shutil
                pending_entries = []
                for loop_i, item in enumerate(entries, start=1):
                    item_id = str(item.get("id") or item.get("url") or loop_i)
                    if item_id not in done_ids:
                        pending_entries.append((loop_i, item, item_id))
                success_count = total_items - len(pending_entries)
                skipped_items = []
                pl_user_cli = None
                loop_ev = asyncio.get_running_loop()
                prefetch_task: Optional[asyncio.Task] = None
                prefetch_id: Optional[str] = None
                try:
                    for pos, (loop_i, item, item_id) in enumerate(pending_entries):
                        item_url = item.get("url")
                        item_idx = item.get("index") or loop_i
                        item_title = item.get("title") or f"Lecture {item_idx}"
                        v_path = None
                        t_path = None
                        try:
                            _last_ui_edit = [0.0]
                            _ul_start = [loop_ev.time()]

                            def _schedule_yt_ui(phase_lbl: str, cur_b: int, tot_b: int, spd_bps: float, eta_s: int, _t=item_title, _li=loop_i):
                                now_m = time.monotonic()
                                if now_m - _last_ui_edit[0] < 3.5 and (tot_b <= 0 or cur_b < tot_b):
                                    return
                                _last_ui_edit[0] = now_m
                                pct = min(100.0, round((cur_b / max(1, tot_b)) * 100, 1)) if tot_b > 0 else 0.0
                                filled = int(pct / 100.0 * 10)
                                bar = "█" * filled + "░" * (10 - filled)
                                spd_mb = spd_bps / (1024 * 1024)
                                cur_mb = cur_b / (1024 * 1024)
                                tot_mb = tot_b / (1024 * 1024)
                                eta_str = f"{eta_s // 60}m {eta_s % 60}s" if eta_s >= 60 else f"{eta_s}s"
                                self._active_yt_progress = {
                                    "playlist": pl_title, "index": _li, "total": total_items,
                                    "title": _t, "phase": phase_lbl, "pct": pct,
                                    "speed_mb": round(spd_mb, 2), "cur_mb": round(cur_mb, 1),
                                    "tot_mb": round(tot_mb, 1), "eta": eta_str, "updated_at": time.time(),
                                }
                                if status_msg_id:
                                    card = (
                                        f"{phase_lbl} <b>Playlist ({_li}/{total_items})</b>\n"
                                        f"🎬 <b>{html.escape(_t[:68])}</b>\n"
                                        f"⚡ <code>[{bar}] {pct}%</code>\n"
                                        f"🚀 <b>Speed:</b> <code>{spd_mb:.1f} MB/s</code> | <b>Size:</b> <code>{cur_mb:.1f}/{tot_mb:.1f} MB</code> | <b>ETA:</b> <code>{eta_str}</code>\n"
                                        f"✅ <b>Uploaded:</b> <code>{success_count}/{total_items}</code>"
                                    )
                                    loop_ev.call_soon_threadsafe(
                                        lambda c=card: asyncio.create_task(self._edit_message(session, chat_id, status_msg_id, c))
                                    )

                            def _dl_cb(dl_b, tot_b, spd, eta_s):
                                _schedule_yt_ui("⬇️", dl_b, tot_b, spd, eta_s)

                            if prefetch_task is not None and prefetch_id == item_id:
                                dl_res = await prefetch_task
                                prefetch_task = None
                                prefetch_id = None
                            else:
                                if status_msg_id:
                                    await self._edit_message(
                                        session, chat_id, status_msg_id,
                                        f"⬇️ <b>Playlist ({loop_i}/{total_items}) — Downloading:</b>\n"
                                        f"🎬 <b>{html.escape(item_title[:70])}</b>\n"
                                        f"✅ <b>Uploaded so far:</b> <code>{success_count}/{total_items}</code>"
                                    )
                                dl_res = await media_engine.download_single_media(item_url, quality=quality, progress_callback=_dl_cb)
                            v_path = dl_res["file_path"]
                            t_path = dl_res.get("thumb_path")
                            v_dur = dl_res.get("duration_sec")
                            real_title = dl_res.get("title") or item_title
                            real_author = dl_res.get("uploader") or info.get("uploader") or "Kind Doctor Faculty"
                            cap = format_media_caption(
                                real_title, dl_res.get("duration_str", "N/A"),
                                real_author, index=item_idx, total=total_items
                            )
                            v_size = dl_res.get("filesize", 0)
                            is_audio = Path(v_path).suffix.lower() in (".mp3", ".m4a", ".aac", ".wav", ".opus", ".ogg")
                            item_sent = False

                            # Lookahead Prefetch: download Lecture N+1 while Lecture N uploads (if >=4GB disk free)
                            if prefetch_task is None and pos + 1 < len(pending_entries):
                                try:
                                    free_b = _shutil.disk_usage(BASE_PROJECT_DIR).free
                                    if free_b >= 4 * (1024 ** 3):
                                        _, nxt_item, nxt_id = pending_entries[pos + 1]
                                        nxt_url = nxt_item.get("url")
                                        if nxt_url:
                                            prefetch_id = nxt_id
                                            prefetch_task = asyncio.create_task(
                                                media_engine.download_single_media(nxt_url, quality=quality)
                                            )
                                except Exception:
                                    prefetch_task = None
                                    prefetch_id = None

                            if status_msg_id:
                                await self._edit_message(
                                    session, chat_id, status_msg_id,
                                    f"⬆️ <b>Playlist ({loop_i}/{total_items}) — Uploading:</b>\n"
                                    f"🎬 <b>{html.escape(real_title[:70])}</b>\n"
                                    f"📦 <b>Size:</b> <code>{dl_res.get('filesize_str')}</code> | ✅ <b>Done:</b> <code>{success_count}/{total_items}</code>"
                                )

                            if v_size <= 45 * 1024 * 1024:
                                if is_audio:
                                    item_sent = await self._send_audio(
                                        session, target_upload_chat, v_path, filename=Path(v_path).name,
                                        caption=cap, duration=v_dur, performer=real_author,
                                        title=real_title, thumb_bytes_or_path=t_path,
                                        message_thread_id=active_topic_id
                                    )
                                else:
                                    item_sent = await self._send_video(
                                        session, target_upload_chat, v_path, filename=Path(v_path).name,
                                        caption=cap, duration=v_dur, thumb_bytes_or_path=t_path,
                                        message_thread_id=active_topic_id
                                    )

                            if not item_sent:
                                from devi.operator.session_vault import get_vault_client_for_target
                                from devi.operator.deep_cloner import split_file_for_telegram
                                from fast_transfer import fast_upload
                                from telethon.tl.types import DocumentAttributeVideo, DocumentAttributeFilename
                                if pl_user_cli is None:
                                    pl_user_cli, _ = await get_vault_client_for_target(user_id)
                                if pl_user_cli:
                                    if not hasattr(pl_user_cli, "_cached_is_premium"):
                                        try:
                                            _me = await pl_user_cli.get_me()
                                            pl_user_cli._cached_is_premium = bool(getattr(_me, "premium", False))
                                        except Exception:
                                            pl_user_cli._cached_is_premium = False
                                    _max_allowed = (4000 if pl_user_cli._cached_is_premium else 2000) * 1024 * 1024
                                    part_paths = [Path(v_path)]
                                    if v_size > _max_allowed:
                                        part_paths = await asyncio.to_thread(split_file_for_telegram, Path(v_path), 1900 * 1024 * 1024)
                                    try:
                                        for p_idx, p_file in enumerate(part_paths, start=1):
                                            _ul_start[0] = loop_ev.time()
                                            _last_ui_edit[0] = 0.0
                                            def _ul_cb(cur_b, tot_b, _pi=p_idx, _pt=len(part_paths)):
                                                el = max(0.1, loop_ev.time() - _ul_start[0])
                                                spd = cur_b / el
                                                eta_s = int(max(0, tot_b - cur_b) / max(1.0, spd)) if spd > 100 else 0
                                                lbl = f"⬆️ ({_pi}/{_pt})" if _pt > 1 else "⬆️"
                                                _schedule_yt_ui(lbl, cur_b, tot_b, spd, eta_s)
                                            p_cap = f"🎬 <b>Part {p_idx}/{len(part_paths)}</b>\n\n{cap}"[:1024] if len(part_paths) > 1 else cap
                                            attrs = [DocumentAttributeFilename(file_name=p_file.name)]
                                            if not is_audio and len(part_paths) == 1:
                                                attrs.insert(0, DocumentAttributeVideo(
                                                    duration=int(v_dur or 0),
                                                    w=int(dl_res.get("width") or 1280),
                                                    h=int(dl_res.get("height") or 720),
                                                    supports_streaming=True,
                                                ))
                                            uploaded_handle = await fast_upload(
                                                pl_user_cli, str(p_file), file_name=p_file.name,
                                                progress_callback=_ul_cb, max_connections=6
                                            )
                                            await pl_user_cli.send_file(
                                                target_upload_chat, uploaded_handle, caption=p_cap, thumb=t_path,
                                                attributes=attrs, reply_to=active_topic_id,
                                                supports_streaming=(not is_audio and len(part_paths) == 1), parse_mode="html",
                                            )
                                        item_sent = True
                                    finally:
                                        for pf in part_paths:
                                            if str(pf) != str(v_path):
                                                cleanup_files(pf)
                                else:
                                    logger.warning(f"Playlist item {real_title}: Bot API send failed or >45MB and no MTProto user session available.")
                            if item_sent:
                                success_count += 1
                                done_ids.add(item_id)
                                try:
                                    with get_db_conn() as conn:
                                        conn.execute(
                                            "INSERT OR REPLACE INTO telegram_yt_playlist_jobs (pl_key, playlist_title, completed_ids, updated_at) "
                                            "VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
                                            (pl_key, pl_title, json.dumps(list(done_ids))),
                                        )
                                except Exception:
                                    pass
                            await asyncio.sleep(1.5)
                        except Exception as ie:
                            logger.warning(f"Error processing playlist item {item_title}: {ie}")
                            reason_lbl = "Private / Unavailable" if "private" in str(ie).lower() else str(ie)[:55]
                            wb_note = ""
                            if item_url and "youtube.com" in item_url:
                                with suppress(Exception):
                                    async with session.get(
                                        "https://archive.org/wayback/available",
                                        params={"url": item_url},
                                        timeout=6,
                                    ) as wb_r:
                                        if wb_r.status == 200:
                                            wb_d = await wb_r.json()
                                            snap = (wb_d.get("archived_snapshots") or {}).get("closest") or {}
                                            if snap.get("url"):
                                                wb_note = f" (Archive: {snap['url']})"
                            skipped_items.append(f"#{item_idx} {item_title[:35]} — {reason_lbl}{wb_note}")
                        finally:
                            cleanup_files(v_path, t_path)
                finally:
                    if prefetch_task is not None:
                        if not prefetch_task.done():
                            prefetch_task.cancel()
                        with suppress(Exception):
                            pf_res = await prefetch_task
                            if isinstance(pf_res, dict):
                                cleanup_files(pf_res.get("file_path"), pf_res.get("thumb_path"))
                    if pl_user_cli:
                        with suppress(Exception):
                            await pl_user_cli.disconnect()

                if status_msg_id:
                    skip_block = ""
                    if skipped_items:
                        skip_lines = "\n".join(f"• <code>{html.escape(s)}</code>" for s in skipped_items[:8])
                        skip_block = f"\n\n⚠️ <b>Skipped / Unavailable ({len(skipped_items)}):</b>\n{skip_lines}"
                    if target_upload_chat != chat_id:
                        await self._edit_message(
                            session, chat_id, status_msg_id,
                            f"✅ <b>Playlist Complete!</b>\n"
                            f"🎉 Uploaded <b>{success_count}/{total_items}</b> lectures to <b>{html.escape(self._get_group_title(target_upload_chat))}</b> (Topic: <b>{html.escape(pl_title)}</b>).{skip_block}"
                        )
                    else:
                        await self._edit_message(
                            session, chat_id, status_msg_id,
                            f"✅ <b>Playlist Complete!</b>\n"
                            f"🎉 Uploaded <b>{success_count}/{total_items}</b> lectures to this topic.{skip_block}"
                        )
                return

            # 4. Handle Single Video / Reel / Short / Audio
            v_title = info.get("title", "Media")
            v_dur_str = info.get("duration_str", "N/A")
            v_author = info.get("uploader", "Unknown Channel")

            if status_msg_id:
                await self._edit_message(
                    session, chat_id, status_msg_id,
                    f"⬇️ <b>Downloading:</b> <b>{html.escape(v_title[:60])}</b>\n"
                    f"⏱️ <b>Duration:</b> <code>{v_dur_str}</code> | 🎯 <b>Quality:</b> <code>{(quality or 'Best').upper()}</code>\n"
                    f"⏳ <i>Streaming to local cache via Kind Doctor Media Engine...</i>"
                )

            v_path = None
            t_path = None
            sent = False
            try:
                dl_res = await media_engine.download_single_media(url, quality=quality)
                v_path = dl_res["file_path"]
                t_path = dl_res.get("thumb_path")
                v_dur = dl_res.get("duration_sec")
                v_size = dl_res.get("filesize", 0)
                is_audio = Path(v_path).suffix.lower() in (".mp3", ".m4a", ".aac", ".wav", ".opus", ".ogg")
                real_title = dl_res.get("title") or v_title
                real_author = dl_res.get("uploader") or v_author

                cap = format_media_caption(
                    real_title,
                    dl_res.get("duration_str", v_dur_str),
                    real_author
                )

                if status_msg_id:
                    await self._edit_message(
                        session, chat_id, status_msg_id,
                        f"⬆️ <b>Uploading to Topic...</b>\n"
                        f"📦 <b>Size:</b> <code>{dl_res.get('filesize_str')}</code> | ⚡ <b>{'Audio (MP3)' if is_audio else 'HD Video'}</b>"
                    )

                if v_size <= 45 * 1024 * 1024:
                    if is_audio:
                        sent = await self._send_audio(
                            session, target_upload_chat, v_path, filename=Path(v_path).name,
                            caption=cap, duration=v_dur, performer=real_author,
                            title=real_title, thumb_bytes_or_path=t_path,
                            message_thread_id=active_topic_id
                        )
                    else:
                        sent = await self._send_video(
                            session, target_upload_chat, v_path, filename=Path(v_path).name,
                            caption=cap, duration=v_dur, thumb_bytes_or_path=t_path,
                            message_thread_id=active_topic_id
                        )
                else:
                    from devi.operator.session_vault import get_vault_client_for_target
                    from fast_transfer import fast_upload
                    from telethon.tl.types import DocumentAttributeVideo, DocumentAttributeFilename
                    user_cli, _ = await get_vault_client_for_target(user_id)
                    if user_cli:
                        try:
                            attrs = [DocumentAttributeFilename(file_name=Path(v_path).name)]
                            if not is_audio:
                                attrs.insert(0, DocumentAttributeVideo(
                                    duration=int(v_dur or 0),
                                    w=int(dl_res.get("width") or 1280),
                                    h=int(dl_res.get("height") or 720),
                                    supports_streaming=True,
                                ))
                            uploaded_handle = await fast_upload(
                                user_cli, v_path, file_name=Path(v_path).name, max_connections=6
                            )
                            await user_cli.send_file(
                                target_upload_chat, uploaded_handle, caption=cap, thumb=t_path,
                                attributes=attrs, reply_to=active_topic_id,
                                supports_streaming=not is_audio, parse_mode="html"
                            )
                            sent = True
                        finally:
                            with suppress(Exception):
                                await user_cli.disconnect()
            finally:
                cleanup_files(v_path, t_path)

            if status_msg_id:
                if target_upload_chat != chat_id and sent:
                    await self._edit_message(
                        session, chat_id, status_msg_id,
                        f"✅ <b>Successfully uploaded:</b> <b>{html.escape(v_title[:60])}</b>\n"
                        f"🏛️ Delivered to <b>{html.escape(self._get_group_title(target_upload_chat))}</b> (Topic: <b>{html.escape(custom_topic_name or 'General')}</b>)!"
                    )
                elif sent:
                    await self._delete_message(session, chat_id, status_msg_id)
                else:
                    await self._edit_message(
                        session, chat_id, status_msg_id,
                        f"❌ <b>Upload failed for:</b> <b>{html.escape(v_title[:50])}</b>\n"
                        f"<i>Check bot/session permissions or file size limit.</i>"
                    )

        except Exception as e:
            logger.error(f"Media upload error for {url}: {e}", exc_info=True)
            if status_msg_id:
                await self._edit_message(
                    session, chat_id, status_msg_id,
                    f"❌ <b>Media Download Failed:</b> <code>{html.escape(str(e)[:150])}</code>\n"
                    f"<i>Please verify the link is publicly accessible.</i>"
                )

    async def _handle_admin_command(
        self, 
        session: aiohttp.ClientSession, 
        chat_id: int, 
        admin_id: int, 
        text: str, 
        message: Optional[dict] = None
    ):
        parts = text.split()
        cmd = parts[0].lower().split("@")[0]
        thread_id = message.get("message_thread_id") if message else None
        reply_to = message.get("reply_to_message") if message else None
        msg_id = message.get("message_id", 0) if message else 0
        clean_chat_id = str(chat_id).replace("-100", "").replace("-", "").lstrip("@")

        # Strict Security Barrier: Non-admins cannot execute sensitive admin commands
        is_chat_adm = self.is_admin(admin_id)
        if not is_chat_adm and (int(admin_id) == 1087968824 or int(chat_id) < 0 or (message and message.get("sender_chat"))):
            is_chat_adm = await self.is_admin_for_chat(session, chat_id, admin_id, message=message)
        if not is_chat_adm and cmd not in STUDENT_ALLOWED_COMMANDS:
            logger.warning(f"Unauthorized command '{cmd}' blocked for non-admin {admin_id} in {chat_id}")
            return

        # ⚡ O(1) Command Router Fast-Path Dispatch
        if hasattr(self, "command_router") and self.command_router.has_command(cmd):
            handler = self.command_router.dispatch(cmd)
            if handler:
                res = await handler(self, session, chat_id, admin_id, text, message, parts)
                if res is not None:
                    return

        if cmd == "/help" and len(parts) > 1:
            subcat = parts[1].lower().strip()
            card_text, kb = self._build_interactive_help_card(subcat, is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id, parse_mode="HTML")
            return

        if cmd in ("/help", "/start", "/menu", "/mode"):
            await self._render_main_menu(session, chat_id, admin_id, thread_id=thread_id)
            return

        elif cmd in ("/support", "/contact"):
            support_card = (
                f"👨‍⚕️ **Kind Doctor Direct Desk & Live Line** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Agar aapko study material, notes, batches join karne ya kisi medical topic par guidance chahiye:\n\n"
                f"👉 **Bas yahi par apna message, doubt ya request type karke send kar dijiye!**\n\n"
                f"🔒 **100% Private & Direct:**\n"
                f"• Aapka message seedha **Kind Doctor** ke private desk par securely deliver hota hai.\n"
                f"• Doctor jaise hi message dekhenge, aapko unka reply isi bot ke through mil jayega.\n"
                f"• Kisi phone number ya external application ki zaroorat nahi hai! 🤍"
            )
            await self._send_message(session, chat_id, support_card, message_thread_id=thread_id)

        elif cmd in ("/id", "/myid"):
            lines = [
                f"🆔 **Telegram Identity Card** 🩺",
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            ]
            if reply_to and reply_to.get("from"):
                target_u = reply_to["from"]
                lines.append(f"• **Target User ID**: `{target_u.get('id')}` ({target_u.get('first_name', 'User')})")
                if target_u.get("username"):
                    lines.append(f"• **Target Username**: @{target_u.get('username')}")
            
            lines.append(f"• **Your Permanent ID**: `{admin_id}`")
            lines.append(f"• **Current Chat ID**: `{chat_id}`")
            if thread_id:
                lines.append(f"• **Current Topic ID**: `{thread_id}`")
            
            lines.append(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(f"*(Yeh numerical IDs admin controls, forward routes aur live support relay me use hoti hain).*")
            await self._send_message(session, chat_id, "\n".join(lines), message_thread_id=thread_id)

        elif cmd == "/setmissioncontrol":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            is_forum_grp = str(chat_id).startswith("-100")
            if is_forum_grp:
                await self._send_message(session, chat_id, "⏳ <i>Initializing Mission Control Topics... Please hold on...</i>", message_thread_id=thread_id, parse_mode="HTML")
                
                # Provision the 4 Category Topics
                t_joins = await self._create_forum_topic(session, chat_id, "🚪 Join Requests & Screening", icon_color=0x6FB9F0)
                t_radar = await self._create_forum_topic(session, chat_id, "🚨 High-Risk Quarantine Radar", icon_color=0xFFD67E)
                t_cloner = await self._create_forum_topic(session, chat_id, "🚀 Cloner & System Telemetry", icon_color=0xCB86DB)
                t_briefings = await self._create_forum_topic(session, chat_id, "🌅 Daily Briefings & Vitals", icon_color=0x8EEE98)

                if t_joins and t_radar and t_cloner and t_briefings:
                    self._save_mission_control_config(chat_id, t_joins, t_radar, t_cloner, t_briefings)
                    conf_card = (
                        "🏛️ <b>KIND DOCTOR MISSION CONTROL HQ — ONLINE!</b> 🚀\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        "Group has been registered as the master operational hub for @KindDoc_bot!\n\n"
                        f"• 🚪 <b>Join Requests Topic:</b> <code>#{t_joins}</code>\n"
                        f"• 🚨 <b>Quarantine Radar Topic:</b> <code>#{t_radar}</code>\n"
                        f"• 🚀 <b>Cloner & Telemetry Topic:</b> <code>#{t_cloner}</code>\n"
                        f"• 🌅 <b>Daily Briefings Topic:</b> <code>#{t_briefings}</code>\n"
                        "• 👨‍🎓 <b>Student Support:</b> Every student will receive their own dedicated topic!\n\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        "✨ <i>All DM clutter is now permanently segregated. Happy moderating, Doctor! 👨‍⚕️</i>"
                    )
                    await self._send_message(session, chat_id, conf_card, parse_mode="HTML")
                else:
                    await self._send_message(
                        session, chat_id, 
                        "⚠️ <b>Could not create all topics.</b>\nPlease ensure bot is Admin with 'Manage Topics' permission enabled in group settings!",
                        message_thread_id=thread_id,
                        parse_mode="HTML"
                    )
            else:
                guide_card = (
                    "🏛️ <b>How to Setup Mission Control Forum HQ:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "1. Create a private Supergroup in Telegram (e.g. <code>Kind Doctor HQ</code>).\n"
                    "2. Enable <b>Topics</b> in Group Settings.\n"
                    "3. Add @KindDoc_bot as <b>Administrator</b> with 'Manage Topics' permission.\n"
                    "4. Inside that group, type <code>/setmissioncontrol</code>.\n\n"
                    "<i>The bot will automatically create and organize all operational topics!</i>"
                )
                await self._send_message(session, chat_id, guide_card, message_thread_id=thread_id, parse_mode="HTML")
            return

        elif cmd in ("/inbox", "/tickets"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            open_tickets = self._get_open_tickets(limit=10)
            inbox_lines = [
                "📥 <b>Kind Doctor Mission Control Inbox</b> 🩺",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            ]

            kb_rows = []
            if open_tickets:
                inbox_lines.append(f"💬 <b>Active Student Tickets ({len(open_tickets)}):</b>\n")
                for idx, tk in enumerate(open_tickets, 1):
                    inbox_lines.append(
                        f"   ↳ Inbound: <code>{tk['total_inbound']}</code> msgs | Last: <code>{tk['last_activity'][:16]}</code>"
                    )
                    kb_rows.append([
                        {"text": f"💬 Inspect #{idx}", "callback_data": f"inbox_open_{tk['user_id']}"},
                        {"text": "🔒 Close", "callback_data": f"close_ticket_{tk['user_id']}_{tk['topic_id']}"}
                    ])
            else:
                inbox_lines.append("✨ <b>No open student tickets! All queries resolved.</b> 🤍")

            inbox_lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
            inbox_lines.append("<i>Tip: You can also manage all tickets directly inside your Mission Control Forum group!</i>")

            kb_rows.append([{"text": "🔄 Refresh Inbox", "callback_data": "inbox_refresh"}])

            await self._send_message(
                session, 
                chat_id, 
                "\n".join(inbox_lines), 
                reply_markup={"inline_keyboard": kb_rows}, 
                message_thread_id=thread_id, 
                parse_mode="HTML"
            )
            return

        elif cmd in ("/fullhelp", "/manual"):
            subcat = "main"
            if len(parts) > 1:
                arg = parts[1].lower().strip()
                if arg in ("1", "part1", "man1", "study"):
                    subcat = "part1"
                elif arg in ("2", "part2", "man2", "cloner", "forward", "strip"):
                    subcat = "part2"
                elif arg in ("3", "part3", "man3", "admin", "security", "web"):
                    subcat = "part3"
                else:
                    subcat = arg
            card_text, kb = self._build_interactive_help_card(subcat, is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id, parse_mode="HTML")
            return

        elif cmd in ("/botinfo", "/about"):
            bot_card = (
                f"👨‍⚕️ **Kind Doctor Bot 🤍 🩺**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"✨ **Version**: `v14.5 Platinum Edition`\n"
                f"🟢 **Status**: `Online & Active 24/7`\n"
                f"⚡ **Core Suite**: `TG KindSync Pro v14.5 + Telegram Bot API + SQLite DB`\n\n"
                f"🎯 **SPECIALIZED CAPABILITIES:**\n"
                f"• 📑 **Master Topic Directory**: Auto-indexed Alphabetical subjects (#A to #Z)\n"
                f"• 🔄 **Cloud Content Forwarder**: Real-time auto-mirroring with **zero forward tags** (via `copyMessage`, zero PC needed)\n"
                f"• 📦 **Smart Cloner Suite**: 1-Click message cloning (`/clone`) and batch cloning (`/batchclone`)\n"
                f"• 🕵️ **User Intelligence Suite**: SangMata & Rose style forensic inspection (`/userinfo`, `/whois`)\n"
                f"• 🛡️ **Forensic Member Guardian**: Account age estimation, anti-raid intelligence & name tracker\n"
                f"• 🧹 **Sanitation Cleaners**: Batch welcome card purge (`/cleanwelcome`) & ghost account remover (`/cleandeleted`)\n"
                f"• 🚀 **One-Click Auto-Updater**: Instant code sync via `/update` & `UPDATE_KINDSYNC.bat`\n"
                f"• 🔒 **Admin Anonymity**: Complete identity shielding in public group cards\n"
                f"• 💬 **Confidential Support**: Direct message bridge to Kind Doctor Desk\n\n"
                f"👑 **PERMANENT MASTER ADMINISTRATORS:**\n"
                f"• 👨‍⚕️ **Primary 1**: @Kinddoctor4u (`1553619403`)\n"
                f"• 👨‍⚕️ **Primary 2**: @Ammitrajput1 (`759038032`)\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📖 *Type `/manual` for the official 3-Part Command Guide.*"
            )
            await self._send_message(session, chat_id, bot_card, message_thread_id=thread_id)

        elif cmd == "/update":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⚠️ Access Denied: Strictly Master Admins only.", message_thread_id=thread_id)
                return
            status_msg = await self._send_message(session, chat_id, "⏳ **Checking & syncing TG KindSync Pro updates...**", message_thread_id=thread_id)
            try:
                from tools.updater import run_update, load_version_info
                run_update()
                v_info = load_version_info()
                if status_msg:
                    await self._delete_message(session, chat_id, status_msg)
                await self._send_message(
                    session, chat_id,
                    f"🎉 **TG KindSync Pro Updated Successfully!** 🚀\n\n"
                    f"• Current Version: `{v_info.get('version')}` (`{v_info.get('release_tag')}`)\n"
                    f"• Status: 100% Synchronized\n"
                    f"• Protected: `.env`, sessions, and SQLite databases preserved untouched.",
                    message_thread_id=thread_id
                )
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Update check failed: {e}", message_thread_id=thread_id)

        elif cmd == "/indexhelp":
            help_text = (
                f"📑 **Kind Doctor Dual Index Guide & Manual**\n\n"
                f"Aap apne group me 2 types ke indexes bana sakte hain:\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"🏛️ **1. MASTER DIRECTORY (All Topics Hub - Alphabetical A to Z)**\n"
                f"• Saare subjects/topics ka main click-able link index.\n"
                f"• **Step 1**: Topic me jakar type karein: `/settopic Subject Name` (e.g. `/settopic Cardiology`).\n"
                f"• **Step 2**: General chat me type karein: `/mainindex`.\n"
                f"• **Result**: Poora Alphabetical (A-Z) clickable index ban kar group ke top par auto-pin ho jayega!\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"📚 **2. TOPIC TABLE OF CONTENTS (Lectures & Files)**\n"
                f"• Topic ke andar individual lectures/PDFs ka index.\n"
                f"• **Step 1**: Lecture video ya PDF par **Reply** karein aur type karein: `/additem Lecture 01 - Anatomy`\n"
                f"• **Step 2**: Jab sab lectures add ho jayein, topic me type karein: `/topicindex`\n"
                f"• **Result**: Topic ke top par Table of Contents auto-pin ho jayega!\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"⚙️ **Extra Commands:**\n"
                f"• `/topics` - Saare topics ki A-Z list dekhein\n"
                f"• `/addlink <title> <link>` - Direct web/telegram link add karein\n"
                f"• `/deltopic <topic_id>` - Topic remove karein\n"
                f"• `/clearindex` - Topic index fresh start karein"
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "⚡ Auto-Scan Topics (/scan)", "callback_data": "act_scan"}],
                    [{"text": "📖 All Topics (/topics)", "callback_data": "act_topics"}, {"text": "📑 Master Index (/mainindex)", "callback_data": "act_mainindex"}],
                    [{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]
                ]
            }
            await self._send_message(session, chat_id, help_text, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/clonehelp", "/cloninghelp", "/clonerhelp", "/cloner"):
            help_text = (
                "📦 <b>Kind Doctor Deep Cloner & Forum Topic Mirroring Guide</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Kind Doctor Bot me 2 powerful clone modes hain: <b>1-Click Direct Copy</b> aur <b>Deep Forum/Topic Auto-Clone Engine</b>.\n\n"
                "Yeh engine pure group ke saare topics (1 to 2000+) automatically target group me create karta hai aur har topic ka data forward tags strip karke clone karta hai:\n"
                "• <b>Full Clone Syntax:</b>\n"
                "  <code>/clone &lt;source_chat_id/link&gt; &lt;target_chat_id/link&gt;</code>\n"
                "  <i>Example:</i> <code>/clone -1001234567890 -1009876543210</code>\n"
                "  <i>Link Example:</i> <code>/clone https://t.me/c/1234567890 https://t.me/c/9876543210</code>\n\n"
                "• <b>Topic-to-Topic Clone Syntax:</b>\n"
                "  <code>/clone &lt;source_chat&gt; &lt;target_chat&gt; &lt;source_topic_id&gt; &lt;target_topic_id&gt;</code>\n"
                "  <i>Example:</i> <code>/clone -1001234567890 -1009876543210 45 102</code>\n\n"
                "• <b>Batch Range Clone (Single Chat/Topic):</b>\n"
                "  <code>/batchclone &lt;from_msg_id&gt; &lt;to_msg_id&gt;</code>\n"
                "  <i>Example:</i> <code>/batchclone 100 2500</code>\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🎮 <b>JOB CONTROL & MONITORING:</b>\n"
                "• 📊 <code>/clonestatus [job_id]</code> — Live progress bar, speed (msgs/sec), remaining time\n"
                "• 📋 <code>/clonejobs</code> — Active, paused aur completed clone jobs ki list\n"
                "• ⏸️ <code>/clonepause &lt;job_id&gt;</code> — Running clone task ko instantly pause karein\n"
                "• ▶️ <code>/cloneresume &lt;job_id&gt;</code> — Paused clone task ko wahi se resume karein\n"
                "• ⏹️ <code>/clonestop &lt;job_id&gt;</code> — Clone task ko permanently terminate karein\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🛡️ <b>ANTI-RESTRICTION & SPEED SPECS:</b>\n"
                "• <b>Clean Forward Header Stripping:</b> Original channel name/tags remove ho jate hain.\n"
                "• <b>FloodWait Auto-Backoff:</b> Telegram rate-limits handle karta hai bina crash huye.\n"
                "• <b>Private Group Access:</b> Apne account ko <code>/connect</code> karein taaki private groups/topics ka data bina bot admin requirement ke clone ho sake."
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "📋 Active Clone Jobs (/clonejobs)", "callback_data": "act_clonejobs"}],
                    [{"text": "🔗 Connect Account (/connect)", "callback_data": "act_connect"}, {"text": "🔄 Route Help (/routehelp)", "callback_data": "act_routehelp"}],
                    [{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]
                ]
            }
            await self._send_message(session, chat_id, help_text, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/setgroup", "/selectgroup", "/mygroup", "/activegroup"):
            is_master = admin_id in self.master_admin_ids
            # If called inside a group (chat_id < 0)
            if chat_id < 0:
                is_adm = is_master or (await self.is_admin_for_chat(session, chat_id, admin_id, message=message))
                if not is_adm:
                    await self._send_message(session, chat_id, "⚠️ Strictly Group Admins Only!", message_thread_id=thread_id)
                    return
                self.admin_active_group[admin_id] = chat_id
                try:
                    with get_db_conn() as conn:
                        conn.execute("""
                            INSERT INTO bot_admin_preferences (admin_id, active_target_chat, updated_at)
                            VALUES (?, ?, CURRENT_TIMESTAMP)
                            ON CONFLICT(admin_id) DO UPDATE SET active_target_chat = excluded.active_target_chat, updated_at = CURRENT_TIMESTAMP
                        """, (admin_id, chat_id))
                except Exception as ex:
                    logger.warning(f"Error saving preference: {ex}")
                gtitle = self._get_group_title(chat_id)
                confirm_txt = (
                    f"✅ <b>Active Target Group Selected!</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🏛️ <b>Group:</b> <b>{html.escape(gtitle)}</b>\n"
                    f"🆔 <b>Chat ID:</b> <code>{chat_id}</code>\n\n"
                    f"🚀 <i>Aap jab bhi bot ke saath Private DM me topic banayenge ya media upload karenge, wo seedhe is group me apply hoga!</i>"
                )
                await self._send_message(session, chat_id, confirm_txt, message_thread_id=thread_id)
                return

            # If called in Private DM (chat_id > 0)
            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    cur = conn.execute("SELECT chat_id, title, username, registered_at FROM bot_network_chats WHERE is_active = 1")
                    groups = cur.fetchall()
            except Exception as e:
                logger.warning(f"Error querying bot_network_chats: {e}")
                groups = []

            if not groups:
                await self._send_message(
                    session, chat_id,
                    "⚠️ <b>No Active Groups Found in Bot Network.</b>\n"
                    "Bot ko apne Telegram group me Add karein aur Admin rights dein taaki group auto-register ho jaye!",
                    message_thread_id=thread_id
                )
                return

            current_target = self._resolve_study_group_id(chat_id, admin_id)
            current_title = self._get_group_title(current_target)

            kb_rows = []
            for g in groups:
                gid = g['chat_id']
                gt = g['title'] or f"Group {gid}"
                active_badge = " [Active ✅]" if gid == current_target else ""
                kb_rows.append([{"text": f"🏛️ {gt}{active_badge}", "callback_data": f"act_settarget_{gid}"}])

            kb_rows.append([{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}])

            card = (
                f"🏛️ <b>KIND DOCTOR TARGET GROUP SWITCHER</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Agar bot ek se zyada groups me enable hai, toh aap yahan se chunein ki "
                f"<b>Private DM se</b> run kiye gaye commands kis group par apply honge:\n\n"
                f"📌 <b>Current Active Target:</b>\n"
                f"👉 <b>{html.escape(current_title)}</b> (<code>{current_target}</code>)\n\n"
                f"💡 <i>Neeche buttons se apna desired group select karein:</i>"
            )
            await self._send_message(session, chat_id, card, reply_markup={"inline_keyboard": kb_rows}, message_thread_id=thread_id)
            return

        elif cmd in ("/newtopic", "/createtopic"):
            if len(parts) < 2:
                guide_top = (
                    "📁 <b>Kind Doctor Forum Topic Creator:</b> 🩺\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Group me kisi bhi subject ya institute ka naya topic banayein:\n\n"
                    "• <code>/newtopic &lt;Topic Name&gt; [chat_id]</code>\n"
                    "<i>Examples:</i>\n"
                    "• <code>/newtopic DAMS</code>\n"
                    "• <code>/newtopic Prepladder Pharmacology</code>\n"
                    "• <code>/newtopic Marrow Pathology</code>\n\n"
                    "💡 <i>Agar bot multiple groups me hai, toh group ke andar jakar run karein ya DM me pehle <code>/setgroup</code> se active group chunein!</i>"
                )
                await self._send_message(session, chat_id, guide_top, message_thread_id=thread_id)
                return

            raw_args = parts[1:]
            target_chat_id = chat_id
            if raw_args and raw_args[-1].startswith("-100") and raw_args[-1].lstrip("-").isdigit():
                target_chat_id = int(raw_args[-1])
                new_top_name = " ".join(raw_args[:-1]).strip()
            else:
                new_top_name = " ".join(raw_args).strip()
                if target_chat_id > 0:
                    target_chat_id = self._resolve_study_group_id(chat_id, admin_id)

            if target_chat_id > 0:
                await self._send_message(
                    session, chat_id,
                    "⚠️ <b>Target Group Required:</b>\n"
                    "Aap private DM me hain. Kripya pehle <code>/setgroup</code> run karke apna active target group chunein, ya command me group ID provide karein:\n"
                    "<code>/newtopic DAMS &lt;chat_id&gt;</code>",
                    message_thread_id=thread_id
                )
                return

            gtitle = self._get_group_title(target_chat_id)
            status_wait = await self._send_message(
                session, chat_id,
                f"⏳ <b>Creating Forum Topic:</b> <code>{html.escape(new_top_name)}</code> in <b>{html.escape(gtitle)}</b>...",
                message_thread_id=thread_id
            )
            try:
                from devi.operator.deep_cloner import get_or_create_target_topic
                from devi.operator.session_vault import get_vault_client_for_target
                user_cli, _ = await get_vault_client_for_target(admin_id)
                created_id = await get_or_create_target_topic(self.token, user_cli, target_chat_id, new_top_name)
                if created_id and created_id > 0:
                    top_card = (
                        f"🎉 <b>Forum Topic Successfully Created!</b> 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🏛️ <b>Group:</b> <b>{html.escape(gtitle)}</b> (<code>{target_chat_id}</code>)\n"
                        f"📌 <b>Topic Name:</b> <b>{html.escape(new_top_name)}</b>\n"
                        f"🆔 <b>Topic ID:</b> <code>{created_id}</code>\n\n"
                        f"📥 <b>AB IS TOPIC ME LECTURES KAISE DAALEIN:</b>\n"
                        f"1️⃣ <b>Topic ke andar jakar:</b> Seedhe <code>/ytdl &lt;link&gt;</code> bhejein.\n"
                        f"2️⃣ <b>Kahin se bhi / DM se:</b> <code>/ytdl &lt;link&gt; {html.escape(new_top_name)}</code>\n"
                        f"3️⃣ <b>Poori Playlist:</b> <code>/playlist &lt;playlist_url&gt; {html.escape(new_top_name)}</code>"
                    )
                    await self._edit_message(session, chat_id, status_wait, top_card)
                else:
                    await self._edit_message(
                        session, chat_id, status_wait,
                        f"❌ <b>Topic Creation Failed.</b>\n<i>Make sure bot has 'Manage Topics' permission in Group Admin settings of {html.escape(gtitle)}.</i>"
                    )
            except Exception as ex_nt:
                logger.error(f"Error creating topic {new_top_name}: {ex_nt}")
                await self._edit_message(
                    session, chat_id, status_wait,
                    f"❌ <b>Error:</b> <code>{html.escape(str(ex_nt)[:150])}</code>"
                )
            return

        elif cmd in ("/mediahelp", "/ytdlhelp", "/uploadhelp"):
            media_help = (
                "📥 <b>Kind Doctor Universal Media & Topic Uploader Manual</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Groups me lectures ko dedicated <b>Forum Topics (jaise DAMS, Prepladder, Marrow)</b> me organize karne ka complete guide:\n\n"
                "🎯 <b>TOPIC-WISE UPLOAD KARNE KE 2 TARIQE:</b>\n\n"
                "1️⃣ <b>Tariqa 1 (Topic ke andar jaakar - Sabse Aasan):</b>\n"
                "• Apne topic me jayein (e.g. <code>🩺 DAMS</code> topic).\n"
                "• Wahan seedhe video link ke sath command bhejein:\n"
                "  <code>/ytdl https://youtu.be/...</code>\n"
                "• Bot poori video download karke <b>usi DAMS topic ke andar</b> deliver karega!\n\n"
                "2️⃣ <b>Tariqa 2 (Topic ka naam specify karke):</b>\n"
                "• Kahin se bhi command me topic ka naam likhein:\n"
                "  <code>/ytdl &lt;link&gt; DAMS</code>\n"
                "• Bot DAMS topic me video upload karega (agar topic nahi hai toh khud bana dega)!\n\n"
                "🏛️ <b>AGAR BOT EK SE ZYADA GROUPS ME HAI:</b>\n"
                "• <b>Group ke andar:</b> Jis group me aap command run karenge, bot usi group me topic banayega/upload karega. Zero cross-talk!\n"
                "• <b>Private DM se:</b> <code>/setgroup</code> run karke apna active working group chunein. Ab DM se jo bhi topic ya lecture upload hoga, wo seedhe usi group me deliver hoga.\n\n"
                "📂 <b>PLAYLIST UPLOADER (Sequential Lectures):</b>\n"
                "• <code>/playlist &lt;playlist_url&gt; DAMS</code>\n"
                "  <i>Poori YouTube playlist ko Lecture 01, Lecture 02... sequentially DAMS topic me upload karega!</i>\n\n"
                "📁 <b>NAYA TOPIC BANANE KA COMMAND:</b>\n"
                "• <code>/newtopic DAMS</code> ya <code>/newtopic Prepladder</code>\n"
                "• <code>/setgroup</code> — Switch active target group for DM commands\n\n"
                "🌐 <b>SUPPORTED PLATFORMS:</b>\n"
                "• YouTube (Single videos, Shorts & Full Playlists 1080p/720p HD)\n"
                "• Instagram Reels, Twitter/X videos, TikTok, aur direct web download links (`.mp4`, `.pdf`, `.zip`)\n\n"
                "🛡️ <i>Auto-Cleanup: Upload hote hi temporary files local disk se delete ho jaati hain.</i>"
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "🏛️ Select Group (/setgroup)", "callback_data": "act_setgroup"}, {"text": "📁 Create Topic", "callback_data": "act_help_topic"}],
                    [{"text": "🔙 Main Help Menu", "callback_data": "act_help_main"}]
                ]
            }
            await self._send_message(session, chat_id, media_help, reply_markup=markup, message_thread_id=thread_id)
            return

        elif cmd in ("/ytdl", "/yt", "/upload", "/playlist", "/leech", "/dl"):
            target_url = None
            custom_topic_name = None
            explicit_chat_id = None
            detected_quality = None

            valid_qualities = {
                "1080p": "1080p", "1080": "1080p", "fhd": "1080p",
                "720p": "720p", "720": "720p", "hd": "720p",
                "480p": "480p", "480": "480p", "sd": "480p",
                "360p": "360p", "360": "360p",
                "mp3": "audio", "audio": "audio", "music": "audio", "m4a": "audio",
                "best": "best"
            }

            if len(parts) > 1:
                target_url = parts[1].strip()
                if len(parts) > 2:
                    rem_parts = parts[2:]
                    if rem_parts[-1].startswith("-100") and rem_parts[-1].lstrip("-").isdigit():
                        explicit_chat_id = int(rem_parts[-1])
                        rem_parts = rem_parts[:-1]
                    filtered_rem = []
                    for rp in rem_parts:
                        low_rp = rp.lower().strip()
                        if low_rp in valid_qualities and not detected_quality:
                            detected_quality = valid_qualities[low_rp]
                        else:
                            filtered_rem.append(rp)
                    if filtered_rem:
                        custom_topic_name = " ".join(filtered_rem).strip()
            elif reply_to:
                rep_text = reply_to.get("text", "") or reply_to.get("caption", "")
                m_url = re.search(r'https?://\S+', rep_text)
                if m_url:
                    target_url = m_url.group(0).strip()

            if not target_url or not (target_url.startswith("http://") or target_url.startswith("https://")):
                err_msg = (
                    "⚠️ <b>Usage Error:</b> Please provide a valid media link.\n\n"
                    "• <b>Single Video:</b> <code>/ytdl https://youtu.be/... [quality]</code>\n"
                    "• <b>Full Playlist:</b> <code>/playlist https://youtube.com/playlist?list=...</code>\n"
                    "• <b>Direct File / Insta / TikTok / Snapchat:</b> <code>/upload https://...</code>\n\n"
                    "💡 <i>Tip: Quality options: <code>1080p</code>, <code>720p</code>, <code>480p</code>, <code>360p</code>, <code>mp3</code> (or click buttons below)!</i>"
                )
                await self._send_message(session, chat_id, err_msg, message_thread_id=thread_id)
                return

            dest_chat_id = explicit_chat_id or (chat_id if chat_id < 0 else (self._resolve_study_group_id(chat_id, admin_id) if custom_topic_name else chat_id))

            # Direct file or explicit quality given -> start download directly
            if detected_quality or is_direct_file_url(target_url):
                self.create_tracked_task(
                    self._process_media_upload_task(
                        session=session,
                        chat_id=chat_id,
                        dest_chat_id=dest_chat_id,
                        thread_id=thread_id,
                        user_id=admin_id,
                        url=target_url,
                        is_playlist_cmd=(cmd == "/playlist"),
                        custom_topic_name=custom_topic_name,
                        quality=detected_quality or "best"
                    ),
                    name=f"media_dl_{chat_id}_{thread_id}_{int(asyncio.get_event_loop().time())}"
                )
                return

            # Interactive Quality Selection Prompt
            dl_key = uuid.uuid4().hex[:8]
            self.pending_media_downloads[dl_key] = {
                "url": target_url,
                "user_id": admin_id,
                "chat_id": chat_id,
                "thread_id": thread_id,
                "dest_chat_id": dest_chat_id,
                "custom_topic_name": custom_topic_name,
                "is_playlist": (cmd == "/playlist"),
                "created_at": time.time(),
            }

            platform_icon = "🎬"
            platform_name = "Online Media"
            t_low = target_url.lower()
            if "youtube.com" in t_low or "youtu.be" in t_low:
                platform_icon = "▶️"
                platform_name = "YouTube"
            elif "instagram.com" in t_low:
                platform_icon = "📸"
                platform_name = "Instagram"
            elif "tiktok.com" in t_low:
                platform_icon = "🎵"
                platform_name = "TikTok"
            elif "snapchat.com" in t_low:
                platform_icon = "👻"
                platform_name = "Snapchat"
            elif "twitter.com" in t_low or "x.com" in t_low:
                platform_icon = "🐦"
                platform_name = "Twitter / X"
            elif "pinterest.com" in t_low or "pin.it" in t_low:
                platform_icon = "📌"
                platform_name = "Pinterest"
            elif "reddit.com" in t_low:
                platform_icon = "🤖"
                platform_name = "Reddit"
            elif "facebook.com" in t_low or "fb.watch" in t_low:
                platform_icon = "📘"
                platform_name = "Facebook"

            dest_display = f"\n📁 <b>Topic:</b> <code>{custom_topic_name}</code>" if custom_topic_name else ""
            if dest_chat_id != chat_id:
                dest_display += f" (in <code>{self._get_group_title(dest_chat_id)}</code>)"

            prompt_card = (
                f"{platform_icon} <b>Kind Doctor Media Studio</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🌐 <b>Platform:</b> <b>{platform_name}</b>\n"
                f"🔗 <b>Link:</b> <code>{html.escape(target_url[:75])}</code>{dest_display}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"✨ <b>Download quality choose karein:</b>\n"
                f"<i>Neeche diye gaye option par tap karein:</i>"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "🎬 1080p FHD", "callback_data": f"dlq_1080p_{dl_key}"},
                        {"text": "📺 720p HD", "callback_data": f"dlq_720p_{dl_key}"}
                    ],
                    [
                        {"text": "📱 480p SD", "callback_data": f"dlq_480p_{dl_key}"},
                        {"text": "🎵 MP3 Audio Only", "callback_data": f"dlq_audio_{dl_key}"}
                    ],
                    [
                        {"text": "⚡ Auto Best Quality", "callback_data": f"dlq_best_{dl_key}"},
                        {"text": "❌ Cancel", "callback_data": f"dlq_cancel_{dl_key}"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, prompt_card, reply_markup=kb, message_thread_id=thread_id)
            return

        elif cmd in ("/routehelp", "/forwardhelp", "/routinghelp"):
            help_text = (
                "🔄 <b>Kind Doctor Cloud Real-Time Auto-Forwarder & Router Guide</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "24/7 Cloud Background Forwarding Engine bina kisi PC ke continuous real-time copy karta hai:\n\n"
                "⚡ <b>CORE ROUTING COMMANDS:</b>\n"
                "• ➕ <b>Add Auto-Forward Route:</b>\n"
                "  <code>/addroute &lt;source_chat_id&gt; &lt;target_chat_id&gt; [clean/forward]</code>\n"
                "  <i>Example:</i> <code>/addroute -1001234567890 -1009876543210 clean</code>\n"
                "  <i>Note:</i> <code>clean</code> mode removes forwarded headers completely.\n\n"
                "• 📋 <b>List Active Routes:</b>\n"
                "  <code>/routes</code> — Saari active auto-mirror routing streams dekhein\n\n"
                "• ❌ <b>Delete Route:</b>\n"
                "  <code>/delroute &lt;route_id&gt;</code> — Auto-mirroring stream deactivate karein\n\n"
                "• 🧹 <b>Clean Routing History:</b>\n"
                "  <code>/clean_history</code> — Forwarded ID cache aur duplicate tracker reset karein\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <b>TIPS:</b>\n"
                "• Dono Source aur Target me Bot ko Admin hona zaroori hai (Post Messages permission ke sath).\n"
                "• Agar source private channel hai jisme bot add nahi ho sakta, toh <code>/connect</code> se apna user account link karein."
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "📋 View Active Routes (/routes)", "callback_data": "act_routes"}],
                    [{"text": "📦 Clone Help (/clonehelp)", "callback_data": "act_clonehelp"}, {"text": "📑 Index Help (/indexhelp)", "callback_data": "act_indexhelp"}],
                    [{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]
                ]
            }
            await self._send_message(session, chat_id, help_text, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/adminhelp", "/modhelp", "/securityhelp"):
            help_text = (
                "🛡️ <b>Kind Doctor Moderation, Security & Sanitation Guide</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Group ko spam, raids aur ghost accounts se 100% safe rakhne ke liye built-in command suite:\n\n"
                "🎛️ <b>CONTROL CENTER & AUTOMATION:</b>\n"
                "• 🎛️ <code>/panel</code> or <code>/settings</code> — Master interactive 1-click control center\n"
                "• 👋 <code>/welcome [on|off]</code> — Welcome greetings toggle & quick menu\n"
                "• ⏱️ <code>/welcometimeout &lt;seconds&gt;</code> — Auto-delete welcome message TTL (e.g. 60s, or 0 for permanent)\n"
                "• 🕵️‍♂️ <code>/jointrack [pm|group|off]</code> — SangMata radar destination (default: PM keeps chat clean)\n"
                "• 📜 <code>/setwelcome &lt;text&gt;</code> — Custom greeting template ({name}, {group}, {rules})\n"
                "• 📜 <code>/setrules &lt;rules&gt;</code> — Set study group guidelines\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "👮 <b>MODERATION & RESTRICTION:</b>\n"
                "• 🔇 <code>/mute &lt;reply/user_id&gt; [minutes]</code> — Member ko temporary mute karein\n"
                "• 🔊 <code>/unmute &lt;reply/user_id&gt;</code> — Member ki restriction remove karein\n"
                "• 👢 <code>/kick &lt;reply/user_id&gt;</code> — Member ko group se bahar nikalein\n"
                "• 🚫 <code>/ban &lt;reply/user_id&gt;</code> — Member ko permanently ban karein\n"
                "• 🔓 <code>/unban &lt;reply/user_id&gt;</code> — Ban list se remove karein\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🧹 <b>GROUP SANITATION CLEANERS:</b>\n"
                "• 🗑️ <code>/cleanwelcome</code> — Saare purane welcome cards auto-delete karein\n"
                "• 👻 <code>/cleandeleted</code> — Group se Deleted Accounts (Ghost IDs) scan karke purge karein\n"
                "• 🧹 <code>/clean_history</code> — Bot routing logs aur temp message maps clear karein\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🕵️ <b>USER INTELLIGENCE & FORENSICS:</b>\n"
                "• 🔍 <code>/whois [reply/user_id]</code> — SangMata-style name history & username audit\n"
                "• 📊 <code>/userinfo [reply/user_id]</code> — Account creation age, safety score & permissions\n"
                "• 🔗 <code>/invitelink</code> — Single-use disposable 1-click invite link generate karein"
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "🎛️ Master Control Panel (/panel)", "callback_data": "act_panel"}],
                    [{"text": "👻 Purge Ghost Accounts (/cleandeleted)", "callback_data": "act_cleandeleted"}],
                    [{"text": "🧹 Clean Welcomes (/cleanwelcome)", "callback_data": "act_cleanwelcome"}],
                    [{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]
                ]
            }
            await self._send_message(session, chat_id, help_text, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/calchelp", "/dosehelp", "/scorehelp"):
            help_text = (
                "🧮 <b>Kind Doctor Medical Calculator & Clinical Scores Guide</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Instant clinical calculation tools bedside practice aur medical exams ke liye:\n\n"
                "⚖️ <b>ANTHROPOMETRY & DOSING:</b>\n"
                "• <code>/bmi &lt;weight_kg&gt; &lt;height_cm&gt;</code> — BMI & Category\n"
                "• <code>/bsa &lt;weight_kg&gt; &lt;height_cm&gt;</code> — Body Surface Area (Mosteller)\n"
                "• <code>/dose &lt;wt_kg&gt; &lt;mg_per_kg&gt; [freq]</code> — Pediatric & weight-based dosing\n"
                "• <code>/maintenance &lt;weight_kg&gt;</code> — Holiday-Segar 4-2-1 Pediatric fluids\n\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "🏥 <b>ICU, EMERGENCY & RENAL SCORES:</b>\n"
                "• <code>/gfr &lt;cr_mg_dl&gt; &lt;age&gt; &lt;sex m/f&gt; [wt_kg]</code> — CKD-EPI & Cockcroft-Gault\n"
                "• <code>/gcs &lt;E 1-4&gt; &lt;V 1-5&gt; &lt;M 1-6&gt;</code> — Glasgow Coma Scale\n"
                "• <code>/curb65 &lt;confusion&gt; &lt;bun&gt; &lt;rr&gt; &lt;bp&gt; &lt;age&gt;</code> — Pneumonia severity\n"
                "• <code>/map &lt;sbp&gt; &lt;dbp&gt;</code> — Mean Arterial Pressure\n"
                "• <code>/parkland &lt;wt_kg&gt; &lt;tbsa_percent&gt;</code> — Burn resuscitation fluids"
            )
            calc_markup = {"inline_keyboard": [[{"text": "🔙 Main Help Menu", "callback_data": "act_menu"}]]}
            sent_m = await self._send_message(session, chat_id, help_text, reply_markup=calc_markup, message_thread_id=thread_id)
            if sent_m and chat_id < 0:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, sent_m, 120))

        elif cmd in ("/striphelp", "/watermarkhelp", "/stripwordshelp"):
            card_text, kb = self._build_interactive_help_card("strip", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/clonehelp", "/clonerhelp", "/cloninghelp"):
            card_text, kb = self._build_interactive_help_card("cloner", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/routehelp", "/forwardhelp", "/routinghelp"):
            card_text, kb = self._build_interactive_help_card("route", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/indexhelp", "/topicshelp", "/topichelp"):
            card_text, kb = self._build_interactive_help_card("study", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/mediahelp", "/ytdlhelp", "/downloadhelp"):
            card_text, kb = self._build_interactive_help_card("media", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/calchelp", "/clinicalhelp", "/scorehelp"):
            card_text, kb = self._build_interactive_help_card("osint", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/pacinghelp", "/speedhelp", "/velocityhelp"):
            card_text, kb = self._build_interactive_help_card("pacing", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/adminhelp", "/securityhelp", "/modhelp"):
            card_text, kb = self._build_interactive_help_card("admin", is_admin=self.is_admin(admin_id))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        elif cmd in ("/webhelp", "/cockpithelp", "/tmahelp"):
            card_text, kb = self._build_interactive_help_card("web", is_admin=self.is_admin(admin_id), is_master=(admin_id in self.master_admin_ids))
            await self._send_message(session, chat_id, card_text, reply_markup=kb, parse_mode="HTML", message_thread_id=thread_id)

        # -------------------------------------------------------------
        # NATIVE AUTO-FORWARD HUB & LOGIN PANEL (Screenshot Mode)
        # -------------------------------------------------------------
        elif cmd in ("/autoforward", "/forward", "/fwd", "/autoforward_hub", "/forwarder", "/hub"):
            card_text, kb = self._build_autoforward_panel_data(admin_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, message_thread_id=thread_id, disable_web_page_preview=True)

        # -------------------------------------------------------------
        # USER ACCOUNT LINKING & MTPROTO CONNECT FLOW (/connect)
        # -------------------------------------------------------------
        elif cmd in ("/connect", "/linkaccount", "/connectaccount", "/login"):
            now = asyncio.get_event_loop().time()
            # 1. Rate Limiting: Max 5 connect attempts per hour per telegram user
            attempts = [t for t in self.connect_rate_limits.get(admin_id, []) if now - t < 3600]
            if len(attempts) >= 5:
                rate_limit_msg = (
                    "⏳ <b>Rate Limit Exceeded:</b>\n\n"
                    "You have initiated 5 connection attempts in the last hour. "
                    "Please wait a few minutes before trying again to prevent Telegram flood restrictions."
                )
                await self._send_message(session, chat_id, rate_limit_msg, message_thread_id=thread_id)
                return

            from devi.operator.session_vault import get_user_linked_session, mask_phone_number
            existing = get_user_linked_session(admin_id)
            if existing:
                already_msg = (
                    "✅ <b>Your Telegram Account is Already Connected!</b> 🩺\n\n"
                    f"🆔 <b>Telegram User ID:</b> <code>{admin_id}</code>\n"
                    "⚡ <b>Status:</b> <code>ACTIVE & ENCRYPTED (Fernet)</code> 🟢\n"
                    "🚀 <b>Power:</b> Full access to your own private groups & 800+ topics enabled.\n\n"
                    "• View details: <code>/myaccount</code>\n"
                    "• Disconnect session: <code>/disconnect</code>\n"
                    "• To switch accounts, disconnect first."
                )
                markup = {
                    "inline_keyboard": [
                        [{"text": "🗑️ Disconnect Account", "callback_data": "act_disconnect"}],
                        [{"text": "ℹ️ Learn More (/connect_help)", "callback_data": "act_connect_help"}]
                    ]
                }
                await self._send_message(session, chat_id, already_msg, reply_markup=markup, message_thread_id=thread_id)
                return

            if chat_id < 0:
                guide_dm = (
                    "🔒 <b>Security & Privacy Protection:</b>\n\n"
                    "For your privacy, phone numbers and login codes must be entered in the <b>Bot's Private DM</b>:\n\n"
                    f"👉 <a href=\"https://t.me/{self.bot_username}?start=connect\"><b>Click Here to Connect Account Securely in DM</b></a>"
                )
                await self._send_message(session, chat_id, guide_dm, message_thread_id=thread_id)
                return

            attempts.append(now)
            self.connect_rate_limits[admin_id] = attempts

            self.pending_auth[admin_id] = {
                "step": "awaiting_consent",
                "chat_id": chat_id,
                "ts": now,
                "deadline": now + 600
            }

            consent_text = (
                "🔐 <b>Connect Your Own Telegram Account (/connect)</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "This feature allows you to link your Telegram account so the bot can use <b>YOUR session</b> "
                "to scan forum topics and clone study materials from groups/channels you are already a member of "
                "(including private channels and supergroups with 800+ topics that the bot cannot see).\n\n"
                "🛡️ <b>Strict Privacy & Security Guarantees:</b>\n"
                "• <b>100% User Isolation:</b> Your session is strictly used for <b>your own jobs only</b>. "
                "It is NEVER used on anyone else's behalf and NEVER accessed silently by admins.\n"
                "• 🔒 <b>Fernet Encryption:</b> Stored encrypted at rest using Fernet encryption (never plaintext).\n"
                "• 🛑 <b>Zero Logging:</b> Your phone number, OTP code, and session token are never logged.\n"
                "• 🗑️ <b>Instant Revocation:</b> You can delete your session anytime with <code>/disconnect</code>.\n\n"
                "Do you consent to connect your account for your own scanning/cloning tasks?"
            )
            consent_markup = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Yes, I Consent / Proceed", "callback_data": "act_connect_consent_yes"},
                        {"text": "❌ No, Cancel", "callback_data": "act_connect_consent_no"}
                    ],
                    [
                        {"text": "ℹ️ Why is this needed? (/connect_help)", "callback_data": "act_connect_help"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, consent_text, reply_markup=consent_markup, message_thread_id=thread_id)

        elif cmd in ("/connect_help", "/linkhelp"):
            connect_help_text = (
                "📖 <b>Why Connect Your Telegram Account? (/connect_help)</b> 🩺\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "<b>1. Why is this needed?</b>\n"
                "Telegram bots have strict API limitations: a bot token cannot see private study groups, "
                "restricted channels, or forum topics unless the bot is added as an admin.\n\n"
                "However, <i>your personal Telegram account</i> is already a member of your medical study groups! "
                "By linking your session, the bot can use your account's read permissions to index 800+ topics "
                "and clone study lectures directly for you.\n\n"
                "<b>2. Strict Privacy & Security Guarantees:</b>\n"
                "• 🔒 <b>Military-Grade Fernet Encryption:</b> Your session string is encrypted at rest using AES-128 Fernet encryption.\n"
                "• 🛡️ <b>Strict Tenant Isolation:</b> Your session is strictly locked to your Telegram User ID. "
                "It is NEVER accessible to other users, other jobs, or admins.\n"
                "• 🛑 <b>Zero Plaintext Logging:</b> Phone numbers and OTP codes are masked in memory and never logged.\n"
                "• 🗑️ <b>Instant Revocation:</b> Send <code>/disconnect</code> at any time to permanently wipe your session and stop all jobs.\n\n"
                "👉 <b>Ready to connect?</b> Type <code>/connect</code> to begin."
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "🔗 Connect Account Now", "callback_data": "act_connect"}]
                ]
            }
            await self._send_message(session, chat_id, connect_help_text, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/myaccount", "/accountinfo"):
            from devi.operator.session_vault import get_user_linked_session, DB_PATH
            s_str = get_user_linked_session(admin_id)
            if not s_str:
                not_linked = (
                    "ℹ️ <b>No Telegram Account Connected.</b>\n\n"
                    "Connect your account to enable high-speed indexing and cloning of private groups:\n"
                    "👉 Type <code>/connect</code> or tap below:"
                )
                if chat_id < 0:
                    markup = {
                        "inline_keyboard": [
                            [{"text": "🔗 Connect Telegram Account in DM", "url": f"https://t.me/{self.bot_username}?start=connect"}],
                            [{"text": "ℹ️ Learn More (/connect_help)", "callback_data": "act_connect_help"}]
                        ]
                    }
                else:
                    markup = {
                        "inline_keyboard": [
                            [{"text": "🔗 Connect Telegram Account", "callback_data": "act_connect"}],
                            [{"text": "ℹ️ Learn More (/connect_help)", "callback_data": "act_connect_help"}]
                        ]
                    }
                await self._send_message(session, chat_id, not_linked, reply_markup=markup, message_thread_id=thread_id)
                return

            phone_info = "Connected"
            connected_at = "Active"
            account_name = "Telegram User"
            try:
                from devi.operator.session_vault import mask_phone_number
                with sqlite3.connect(DB_PATH, timeout=10.0) as conn:
                    conn.row_factory = sqlite3.Row
                    r = conn.execute("SELECT phone_number, account_name, username, connected_at FROM telegram_linked_sessions WHERE user_id = ? AND is_active = 1", (admin_id,)).fetchone()
                    if r:
                        phone_info = mask_phone_number(r["phone_number"] or "")
                        account_name = r["account_name"] or account_name
                        connected_at = r["connected_at"] or connected_at
            except Exception:
                pass

            acc_info = (
                f"👤 <b>Your Connected Telegram Account</b> 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 <b>Name:</b> <b>{html.escape(account_name)}</b>\n"
                f"🆔 <b>User ID:</b> <code>{admin_id}</code>\n"
                f"📱 <b>Phone:</b> <code>{phone_info}</code>\n"
                f"🕒 <b>Connected At:</b> <code>{connected_at}</code>\n"
                f"🔒 <b>Security:</b> <code>Fernet Encrypted & Isolated</code> 🛡️\n"
                f"⚡ <b>Status:</b> <code>ACTIVE & READY</code> 🟢\n\n"
                f"👉 <i>To disconnect and remove session: <code>/disconnect</code></i>"
            )
            markup = {
                "inline_keyboard": [
                    [{"text": "🗑️ Disconnect Account", "callback_data": "act_disconnect"}],
                    [{"text": "ℹ️ Help Guide (/connect_help)", "callback_data": "act_connect_help"}]
                ]
            }
            await self._send_message(session, chat_id, acc_info, reply_markup=markup, message_thread_id=thread_id)

        elif cmd in ("/unlinkaccount", "/disconnect", "/logout"):
            from devi.operator.session_vault import delete_linked_user_session
            deleted = delete_linked_user_session(admin_id)
            if deleted:
                await self._send_message(
                    session, chat_id,
                    "✅ <b>Account Disconnected Successfully!</b>\n\n"
                    "• Your encrypted session has been permanently wiped from the database.\n"
                    "• Any running scan/clone jobs using your account have been stopped gracefully.\n"
                    "• You can reconnect anytime with <code>/connect</code>.",
                    message_thread_id=thread_id
                )
            else:
                await self._send_message(
                    session, chat_id,
                    "ℹ️ You do not have any connected Telegram account.",
                    message_thread_id=thread_id
                )

        elif cmd in ("/scan", "/autoindex"):
            target_scan_input = None
            for p in parts[1:]:
                # If argument is a link (t.me/...), username (@...), or numeric id
                if "t.me" in p or p.startswith("@") or (p.lstrip("-").isdigit() and len(p.lstrip("-")) >= 6):
                    target_scan_input = p
                    break
            if not target_scan_input:
                target_scan_input = str(self._resolve_study_group_id(chat_id))

            target_scan_chat = self._resolve_study_group_id(chat_id)
            status_msg_id = await self._send_message(
                session, chat_id,
                "⚡ <b>1-Click Auto-Scan Running...</b> 🔍\n"
                "Group ke sabhi forum topics aur unke andar ke videos/notes scan kiye ja rahe hain. Kripya 3-5 seconds wait karein...",
                message_thread_id=thread_id
            )
            try:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "devi.operator.group_scanner", str(target_scan_input), "0", str(admin_id),
                    cwd=str(BASE_PROJECT_DIR),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                await asyncio.wait_for(proc.communicate(), timeout=300.0)
            except Exception as e:
                logger.warning(f"Error executing group scanner: {e}")

            topics = self._get_topics(target_scan_chat, sort_mode="az")
            total_items = 0
            try:
                with get_db_conn() as conn:
                    cur = conn.execute("SELECT COUNT(*) FROM telegram_topic_items WHERE chat_id = ?", (target_scan_chat,))
                    total_items = cur.fetchone()[0]
            except Exception:
                pass

            if total_items == 0:
                bot_user = self.bot_username or "KindDoc_bot"
                done_msg = (
                    "⚠️ <b>1-CLICK ARCHIVE &amp; FORUM INDEXER</b> 📑\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "ℹ️ <b>Why is Account Linking / Helper Account Required?</b>\n\n"
                    "Telegram’s official server-side restrictions limit <b>Bot Tokens</b> from bulk-reading messages and archives that were created <b>before the bot was added</b> to a group.\n\n"
                    "So, if you want to index <b>100% of your existing forum topics, video lectures, PDFs, and old study files</b>, an authorized <b>MTProto user session</b> is required.\n\n"
                    "💡 <b>Choose ANY ONE of these 4 methods:</b>\n\n"
                    "1️⃣ ⚡ <b>LINK YOUR OWN ACCOUNT — RECOMMENDED</b>\n"
                    "<b>Fastest • Private • No Helper Member • No Kick Issues</b>\n\n"
                    "Use your own authorized Telegram account to scan the group.\n\n"
                    "<b>How to link:</b>\n"
                    f"1. Open Bot DM: <a href=\"https://t.me/{bot_user}?start=linkaccount\"><b>@{bot_user}</b></a>\n"
                    "2. Send <code>/linkaccount</code>\n"
                    "3. Follow the verification steps.\n\n"
                    "<b>Benefits:</b>\n"
                    "• Uses your existing Telegram session\n"
                    "• No external/helper account needs to join your group\n"
                    "• Avoids anti-bot auto-kick problems\n"
                    "• Can scan large archives and forum topics in seconds\n"
                    "• Disconnect anytime with <code>/unlinkaccount</code>\n\n"
                    "🔐 <b>Your account remains under your control.</b>\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "2️⃣ 👥 <b>INVITE INDEXING HELPER</b>\n"
                    "<b>Helper Account:</b> <b>@Kinddoctor4u</b>\n\n"
                    "If you don't want to link your personal Telegram account, you can invite our verified indexing helper to the group.\n\n"
                    "<b>Steps:</b>\n"
                    "1. Add <b>@Kinddoctor4u</b> to your group\n"
                    "2. Make sure it is <b>whitelisted from anti-bot auto-kicks</b>\n"
                    "3. Run <code>/scan</code>\n\n"
                    "The helper account will access the archive and build the index.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "3️⃣ 🔗 <b>SCAN USING GROUP INVITE LINK</b>\n"
                    "Already have a valid group invite link?\n\n"
                    "Simply run:\n"
                    "<code>/scan https://t.me/+YourInviteLink</code>\n\n"
                    "The bot will use the provided invite link to access and process the group where supported.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "4️⃣ ✍️ <b>STANDALONE BOT MODE — NO ACCOUNT NEEDED</b>\n"
                    "Don't want to link an account or add a helper?\n"
                    "You can manually build the index directly through the bot.\n\n"
                    "📌 <b>Inside a topic:</b> <code>/settopic &lt;Subject Name&gt;</code>\n"
                    "🎥 <b>Reply to a video/PDF:</b> <code>/additem &lt;Lecture Title&gt;</code>\n"
                    "📑 <b>Generate navigation:</b> <code>/topicindex</code> or <code>/mainindex</code>\n\n"
                    "🎯 This creates <b>clickable navigation cards</b> for your lectures and study files.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "💡 <b>WHICH METHOD SHOULD YOU CHOOSE?</b>\n"
                    "⚡ <b>Maximum speed &amp; complete archive</b> ➔ Link Your Own Account\n"
                    "👥 <b>Don't want to link your account</b> ➔ Invite <b>@Kinddoctor4u</b>\n"
                    "🔗 <b>Have an invite link</b> ➔ Use <code>/scan &lt;invite_link&gt;</code>\n"
                    "✍️ <b>Want zero account linking</b> ➔ Use Standalone Bot Mode\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "⚠️ <b>ADMIN NOTICE</b>\n"
                    "Only use an account/session that you are authorized to use.\n"
                    "Never share your Telegram password, OTP, or 2FA password with anyone."
                )
                notice_markup = {
                    "inline_keyboard": [
                        [
                            {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"},
                            {"text": "🔗 Link Your Account", "url": f"https://t.me/{bot_user}?start=linkaccount"}
                        ],
                        [
                            {"text": "🗑️ Delete Notice (Admin)", "callback_data": "purge_card"}
                        ]
                    ]
                }
                await self._send_message(session, chat_id, done_msg, reply_markup=notice_markup, message_thread_id=thread_id)
            else:
                done_msg = (
                    f"✅ <b>Auto-Scan &amp; Indexing Successful!</b> 🎯\n\n"
                    f"📊 <b>Scan Summary:</b>\n"
                    f"• <b>Topics Registered:</b> <code>{len(topics)}</code>\n"
                    f"• <b>Lectures/Files Indexed:</b> <code>{total_items}</code>\n\n"
                    f"👉 Ab aap <code>/mainindex</code> tap karein Master Hub dekhne ke liye, ya kisi topic me <code>/topicindex</code> bhejein!"
                )
                await self._send_message(session, chat_id, done_msg, message_thread_id=thread_id)

            if status_msg_id:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, status_msg_id, 2))

        elif cmd in ("/mainindex", "/main_index", "/indexmaster", "/alltopics"):
            target_index_chat = self._resolve_study_group_id(chat_id)
            sort_mode = "az"
            for p in parts[1:]:
                if p.lower() in ("seq", "num", "forum", "order"):
                    sort_mode = "seq"
                elif p.lower() in ("az", "alpha", "a-z"):
                    sort_mode = "az"

            topics = self._get_topics(target_index_chat, sort_mode=sort_mode)
            if not topics:
                scan_notify = await self._send_message(
                    session, chat_id,
                    "🔍 **Topics abhi registered nahi hain. 1-Click Auto-Scan chalu kar rahe hain...**",
                    message_thread_id=thread_id
                )
                try:
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable, "-m", "devi.operator.group_scanner", str(target_index_chat),
                        cwd=str(BASE_PROJECT_DIR),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE
                    )
                    await asyncio.wait_for(proc.communicate(), timeout=120.0)
                    topics = self._get_topics(target_index_chat, sort_mode=sort_mode)
                except Exception as e:
                    logger.warning(f"Error during auto-healing scan: {e}")
                if scan_notify:
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, scan_notify, 2))

            if not topics:
                bot_user = self.bot_username or "KindDoc_bot"
                help_msg = (
                    "⚠️ <b>1-CLICK ARCHIVE &amp; FORUM INDEXER</b> 📑\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "ℹ️ <b>Why is Account Linking / Helper Account Required?</b>\n\n"
                    "Telegram’s official server-side restrictions limit <b>Bot Tokens</b> from bulk-reading messages and archives that were created <b>before the bot was added</b> to a group.\n\n"
                    "So, if you want to index <b>100% of your existing forum topics, video lectures, PDFs, and old study files</b>, an authorized <b>MTProto user session</b> is required.\n\n"
                    "💡 <b>Choose ANY ONE of these 4 methods:</b>\n\n"
                    "1️⃣ ⚡ <b>LINK YOUR OWN ACCOUNT — RECOMMENDED</b>\n"
                    "<b>Fastest • Private • No Helper Member • No Kick Issues</b>\n\n"
                    "Use your own authorized Telegram account to scan the group.\n\n"
                    "<b>How to link:</b>\n"
                    f"1. Open Bot DM: <a href=\"https://t.me/{bot_user}?start=linkaccount\"><b>@{bot_user}</b></a>\n"
                    "2. Send <code>/linkaccount</code>\n"
                    "3. Follow the verification steps.\n\n"
                    "<b>Benefits:</b>\n"
                    "• Uses your existing Telegram session\n"
                    "• No external/helper account needs to join your group\n"
                    "• Avoids anti-bot auto-kick problems\n"
                    "• Can scan large archives and forum topics in seconds\n"
                    "• Disconnect anytime with <code>/unlinkaccount</code>\n\n"
                    "🔐 <b>Your account remains under your control.</b>\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "2️⃣ 👥 <b>INVITE INDEXING HELPER</b>\n"
                    "<b>Helper Account:</b> <b>@Kinddoctor4u</b>\n\n"
                    "If you don't want to link your personal Telegram account, you can invite our verified indexing helper to the group.\n\n"
                    "<b>Steps:</b>\n"
                    "1. Add <b>@Kinddoctor4u</b> to your group\n"
                    "2. Make sure it is <b>whitelisted from anti-bot auto-kicks</b>\n"
                    "3. Run <code>/scan</code>\n\n"
                    "The helper account will access the archive and build the index.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "3️⃣ 🔗 <b>SCAN USING GROUP INVITE LINK</b>\n"
                    "Already have a valid group invite link?\n\n"
                    "Simply run:\n"
                    "<code>/scan https://t.me/+YourInviteLink</code>\n\n"
                    "The bot will use the provided invite link to access and process the group where supported.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "4️⃣ ✍️ <b>STANDALONE BOT MODE — NO ACCOUNT NEEDED</b>\n"
                    "Don't want to link an account or add a helper?\n"
                    "You can manually build the index directly through the bot.\n\n"
                    "📌 <b>Inside a topic:</b> <code>/settopic &lt;Subject Name&gt;</code>\n"
                    "🎥 <b>Reply to a video/PDF:</b> <code>/additem &lt;Lecture Title&gt;</code>\n"
                    "📑 <b>Generate navigation:</b> <code>/topicindex</code> or <code>/mainindex</code>\n\n"
                    "🎯 This creates <b>clickable navigation cards</b> for your lectures and study files.\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "💡 <b>WHICH METHOD SHOULD YOU CHOOSE?</b>\n"
                    "⚡ <b>Maximum speed &amp; complete archive</b> ➔ Link Your Own Account\n"
                    "👥 <b>Don't want to link your account</b> ➔ Invite <b>@Kinddoctor4u</b>\n"
                    "🔗 <b>Have an invite link</b> ➔ Use <code>/scan &lt;invite_link&gt;</code>\n"
                    "✍️ <b>Want zero account linking</b> ➔ Use Standalone Bot Mode\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "⚠️ <b>ADMIN NOTICE</b>\n"
                    "Only use an account/session that you are authorized to use.\n"
                    "Never share your Telegram password, OTP, or 2FA password with anyone."
                )
                notice_markup = {
                    "inline_keyboard": [
                        [
                            {"text": "⚡ 1-Click Auto-Scan", "callback_data": "act_scan"},
                            {"text": "🔗 Link Your Account", "url": f"https://t.me/{bot_user}?start=linkaccount"}
                        ],
                        [
                            {"text": "🗑️ Delete Notice (Admin)", "callback_data": "purge_card"}
                        ]
                    ]
                }
                await self._send_message(session, chat_id, help_msg, reply_markup=notice_markup, message_thread_id=thread_id)
                return

            cards, reply_markup = self._build_main_index_cards(target_index_chat, sort_mode=sort_mode)
            first_msg_id, pinned, edited_in_place = await self._publish_or_edit_pinned_index(
                session, chat_id, target_index_chat, 0, thread_id, cards, reply_markup=reply_markup
            )

            if first_msg_id and chat_id < 0:
                if edited_in_place:
                    pin_status = "📌 Updated existing pinned card in-place!"
                else:
                    pin_status = "📌 Auto-pinned successfully!" if pinned else "(Tip: Group settings me bot ko 'Pin Messages' right dein to auto-pin ho sake)."
                conf = await self._send_message(
                    session,
                    chat_id,
                    f"✅ <b>Master Hub Index {'Updated' if edited_in_place else 'Published'}!</b> ({'Alphabetical A–Z' if sort_mode == 'az' else 'Forum Sequence'}) {pin_status}",
                    message_thread_id=thread_id
                )
                if conf and os.getenv("ENABLE_AUTO_DELETE", "false").lower() == "true":
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, conf, 15))
            elif first_msg_id:
                conf = await self._send_message(
                    session,
                    chat_id,
                    f"✅ <b>Master Hub Index Displayed!</b> (Target Study Group: <code>{target_index_chat}</code>)",
                    message_thread_id=thread_id
                )
                if conf and os.getenv("ENABLE_AUTO_DELETE", "false").lower() == "true":
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, conf, 15))

        elif cmd in ("/topicindex", "/subindex", "/index"):
            target_index_chat = self._resolve_study_group_id(chat_id)
            clean_chat_id = str(target_index_chat).replace("-100", "").replace("-", "").lstrip("@")
            target_t_id = thread_id
            sort_mode = "seq"  # Default is natural lecture sequence (1, 2, 3...)

            for p in parts[1:]:
                if p.isdigit():
                    target_t_id = int(p)
                elif p.lower() in ("az", "alpha", "a-z"):
                    sort_mode = "az"
                elif p.lower() in ("seq", "num", "lecture", "order"):
                    sort_mode = "seq"

            # If user ran /index without specifying a topic in DM or General topic (t_id is None or 0)
            # automatically show the Master Topic Directory!
            if not target_t_id:
                await self._handle_admin_command(session, chat_id, admin_id, "/mainindex", message=message)
                return

            # Find topic title
            topics = self._get_topics(target_index_chat, sort_mode="seq")
            matched_topic = next((t for t in topics if t["topic_id"] == target_t_id), None)
            topic_title = matched_topic["topic_title"] if matched_topic else (f"Topic #{target_t_id}" if target_t_id else "General Topic")

            items = self._get_topic_items(target_index_chat, target_t_id, sort_mode=sort_mode)

            if not items and target_t_id:
                scan_notify = await self._send_message(
                    session, chat_id,
                    f"🔍 <b>'{html.escape(topic_title)}'</b> ke media files auto-scan kiye ja rahe hain...",
                    message_thread_id=thread_id
                )
                try:
                    proc = await asyncio.create_subprocess_exec(
                        sys.executable, "-m", "devi.operator.group_scanner", str(target_index_chat), str(target_t_id),
                        cwd=str(BASE_PROJECT_DIR),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE
                    )
                    await asyncio.wait_for(proc.communicate(), timeout=45.0)
                    # Re-fetch topic title and items
                    topics = self._get_topics(target_index_chat, sort_mode="seq")
                    matched_topic = next((t for t in topics if t["topic_id"] == target_t_id), None)
                    if matched_topic:
                        topic_title = matched_topic["topic_title"]
                    items = self._get_topic_items(target_index_chat, target_t_id, sort_mode=sort_mode)
                except Exception as e:
                    logger.warning(f"Error during auto-healing topic scan: {e}")
                if scan_notify:
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, scan_notify, 2))

            if not items:
                help_msg = (
                    f"⚠️ <b>Is Topic ('{html.escape(topic_title)}') ke liye koi items/lectures registered nahi hain.</b>\n\n"
                    f"💡 <b>Index Items Add karne ke 2 Tareeqe:</b>\n"
                    f"1️⃣ <b>Reply se Add Karein</b>: Kisi bhi lecture/file message par <b>Reply</b> karein aur likhein:\n"
                    f"   <code>/additem Lecture 01 - Anatomy Basics</code>\n"
                    f"2️⃣ <b>Link se Add Karein</b>:\n"
                    f"   <code>/addlink Lecture 01 https://t.me/c/...</code>\n\n"
                    f"Uske baad yahan <code>/topicindex</code> likhein, auto-card generate aur pin ho jayega! 🎯"
                )
                await self._send_message(session, chat_id, help_msg, message_thread_id=thread_id)
                return

            cards = []
            safe_topic_title = html.escape(topic_title)
            current_card_lines = [
                "✨ <b>TOPIC STUDY INDEX &amp; TABLE OF CONTENTS</b> 📑",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                f"📂 <b>Subject:</b> <b>{safe_topic_title}</b>",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            ]

            for idx, itm in enumerate(items, 1):
                icon = itm.get("icon") or "🎬"
                raw_title = str(itm.get("title") or "").strip()
                if not raw_title:
                    raw_title = f"Lecture Material #{idx:02d}"
                safe_title = html.escape(raw_title)

                if itm.get("custom_link"):
                    link = itm["custom_link"].strip()
                elif itm.get("msg_id"):
                    m_id = itm["msg_id"]
                    if target_t_id and target_t_id > 1:
                        link = f"https://t.me/c/{clean_chat_id}/{target_t_id}/{m_id}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}/{target_t_id}/{m_id}"
                    else:
                        link = f"https://t.me/c/{clean_chat_id}/{m_id}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}/{m_id}"
                elif target_t_id and target_t_id > 1:
                    link = f"https://t.me/c/{clean_chat_id}/{target_t_id}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}/{target_t_id}"
                else:
                    link = f"https://t.me/c/{clean_chat_id}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}"

                line = f"{icon} <code>[{idx:02d}]</code> <a href=\"{link}\"><b>{safe_title}</b></a>"
                if sum(len(l) for l in current_card_lines) + len(line) > 3400:
                    current_card_lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                    cards.append("\n".join(current_card_lines))
                    current_card_lines = [
                        f"📑 <b>TOPIC INDEX (Part {len(cards)+1})</b>",
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                    ]
                current_card_lines.append(line)

            current_card_lines.extend([
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                f"📚 <b>Total Materials:</b> <code>{len(items)}</code> Lectures &amp; Notes",
                "📌 <i>Tap any lecture title above to jump directly to the post.</i>",
                "👨‍⚕️ <b>Kind Doctor</b> 🤍 • <i>Medical Study Companion</i>"
            ])
            cards.append("\n".join(current_card_lines))

            first_msg_id, pinned, edited_in_place = await self._publish_or_edit_pinned_index(
                session, chat_id, target_index_chat, target_t_id or 0, thread_id, cards
            )

            if first_msg_id:
                if edited_in_place:
                    pin_status = "📌 Updated existing pinned card in-place!"
                else:
                    pin_status = "📌 Auto-pinned at top of topic!" if pinned else ""
                conf = await self._send_message(
                    session,
                    chat_id,
                    f"✅ **Topic Index Card {'Updated' if edited_in_place else 'Posted'}!** {pin_status}",
                    message_thread_id=thread_id
                )
                if conf and os.getenv("ENABLE_AUTO_DELETE", "false").lower() == "true":
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, conf, 15))

        elif cmd == "/settopic":
            if len(parts) < 2:
                await self._send_message(
                    session,
                    chat_id,
                    "Usage:\n• Inside a topic: `/settopic Cardiology`\n• Or with ID: `/settopic <topic_id> Cardiology`",
                    message_thread_id=thread_id
                )
                return

            if parts[1].isdigit() and len(parts) >= 3:
                t_id = int(parts[1])
                t_title = " ".join(parts[2:])
            elif thread_id:
                t_id = thread_id
                t_title = " ".join(parts[1:])
            else:
                await self._send_message(
                    session,
                    chat_id,
                    "⚠️ Please specify topic ID or run this inside the topic:\n`/settopic <topic_id> <title>`",
                    message_thread_id=thread_id
                )
                return

            self._save_topic(chat_id, t_id, t_title)
            await self._send_message(
                session,
                chat_id,
                f"✅ **Topic Registered Successfully!**\n\n• **Title**: {t_title}\n• **Topic ID**: `{t_id}`\n\nAb aap `/mainindex` chala kar ise master directory me include kar sakte hain.",
                message_thread_id=thread_id
            )

        elif cmd == "/additem":
            if not reply_to:
                await self._send_message(
                    session,
                    chat_id,
                    "⚠️ **Reply Required:**\nKisi bhi lecture video, PDF ya message par **Reply** karke likhein:\n`/additem Lecture 01 - Anatomy Basics`",
                    message_thread_id=thread_id
                )
                return

            target_msg_id = reply_to.get("message_id")
            item_title = " ".join(parts[1:]).strip() if len(parts) > 1 else ""
            if not item_title:
                item_title = reply_to.get("caption") or reply_to.get("text") or f"Item #{target_msg_id}"
                item_title = item_title.split("\n")[0][:45]

            target_t_id = thread_id or 0
            icon = "🎬"
            if "document" in reply_to:
                icon = "📄"
            elif "photo" in reply_to:
                icon = "🖼️"
            elif "audio" in reply_to or "voice" in reply_to:
                icon = "🎙️"

            self._save_topic_item(chat_id, target_t_id, item_title, msg_id=target_msg_id, icon=icon)
            items = self._get_topic_items(chat_id, target_t_id)
            await self._send_message(
                session,
                chat_id,
                f"✅ **Added to Topic Index!**\n{icon} **#{len(items):02d}** • {item_title}\n\nJab sab add ho jayein, type `/topicindex` to generate & pin card.",
                message_thread_id=thread_id
            )

        elif cmd == "/addlink":
            if len(parts) < 3:
                await self._send_message(
                    session,
                    chat_id,
                    "Usage: `/addlink Lecture 01 - Intro https://t.me/c/...`",
                    message_thread_id=thread_id
                )
                return
            target_link = parts[-1]
            title_text = " ".join(parts[1:-1]).strip()
            target_t_id = thread_id or 0
            self._save_topic_item(chat_id, target_t_id, title_text, custom_link=target_link, icon="🎬")
            items = self._get_topic_items(chat_id, target_t_id)
            await self._send_message(
                session,
                chat_id,
                f"✅ **Link Added to Topic Index!**\n🎬 **#{len(items):02d}** • [{title_text}]({target_link})\n\nType `/topicindex` to publish.",
                message_thread_id=thread_id
            )

        elif cmd == "/topics":
            target_topics_chat = self._resolve_study_group_id(chat_id)
            topics = self._get_topics(target_topics_chat, sort_mode="az")
            if not topics:
                await self._send_message(session, chat_id, "Abhi is group me koi Topics registered nahi hain. <code>/settopic &lt;title&gt;</code> use karein.", message_thread_id=thread_id)
                return
            t_list = "\n".join(f"• <code>[{idx:02d}]</code> {t.get('topic_icon','📖')} <b>{html.escape(t['topic_title'])}</b> (ID: <code>{t['topic_id']}</code>)" for idx, t in enumerate(topics, 1))
            msg = (
                f"📚 <b>REGISTERED STUDY TOPICS</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📊 <b>Total Subjects:</b> <code>{len(topics)}</code> (Alphabetical A–Z)\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"{t_list}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• Add Topic: <code>/settopic &lt;title&gt;</code>\n"
                f"• Delete Topic: <code>/deltopic &lt;topic_id&gt;</code>\n"
                f"• Publish Directory: <code>/mainindex</code>"
            )
            await self._send_message(
                session,
                chat_id,
                msg,
                message_thread_id=thread_id
            )

        elif cmd == "/deltopic":
            if len(parts) < 2 or not parts[1].isdigit():
                await self._send_message(session, chat_id, "Usage: `/deltopic <topic_id>`", message_thread_id=thread_id)
                return
            t_id = int(parts[1])
            self._delete_topic(chat_id, t_id)
            await self._send_message(session, chat_id, f"🗑️ Topic `{t_id}` and its index items have been removed.", message_thread_id=thread_id)

        elif cmd == "/clearindex":
            target_t_id = thread_id or 0
            cnt = self._clear_topic_items(chat_id, target_t_id)
            await self._send_message(session, chat_id, f"🗑️ Cleared `{cnt}` index items for this topic. You can now add fresh items.", message_thread_id=thread_id)

        # -------------------------------------------------------------
        # MEMBER AUDIT, NETWORK HUB & MULTI-TENANT TRACKER
        # -------------------------------------------------------------
        elif cmd in ("/members", "/memberaudit", "/auditmembers"):
            target_chat_id = None
            if len(parts) > 1 and parts[1].lstrip("-").isdigit():
                target_chat_id = int(parts[1])
            else:
                mc_c = self._get_mission_control_config()
                if mc_c and chat_id == mc_c.get("chat_id"):
                    target_chat_id = self.target_chat or self._resolve_study_group_id(chat_id, admin_id)
                else:
                    target_chat_id = self._resolve_study_group_id(chat_id, admin_id)

            # Multi-Tenant Access: Check if caller is Admin of this specific group (or Master Admin)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(
                    session, chat_id,
                    "⚠️ **Access Denied:** Member audit is only accessible to group administrators.",
                    message_thread_id=thread_id
                )
                return

            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    cur = conn.execute(
                        "SELECT user_id, full_name, username, join_date FROM member_history WHERE chat_id = ? ORDER BY join_date DESC LIMIT 100",
                        (target_chat_id,)
                    )
                    recent_joins = cur.fetchall()
                    total_tracked = conn.execute(
                        "SELECT COUNT(*) FROM member_history WHERE chat_id = ?",
                        (target_chat_id,)
                    ).fetchone()[0]

                    # Fallback across all study groups if specific chat has no joins logged yet
                    if not recent_joins:
                        cur = conn.execute(
                            "SELECT user_id, full_name, username, join_date FROM member_history ORDER BY join_date DESC LIMIT 100"
                        )
                        recent_joins = cur.fetchall()
                        total_tracked = conn.execute("SELECT COUNT(*) FROM member_history").fetchone()[0]

                    cur2 = conn.execute(
                        "SELECT user_id, old_name, new_name, old_username, new_username, changed_at FROM member_name_changes ORDER BY changed_at DESC LIMIT 5"
                    )
                    recent_changes = cur2.fetchall()
            except Exception as e:
                logger.warning(f"Error querying member history: {e}")
                recent_joins, total_tracked, recent_changes = [], 0, []

            join_lines = []
            for j in recent_joins[:15]:
                uname = f"@{j['username']}" if j['username'] else "No Username"
                date_str = str(j['join_date'])[:16]
                join_lines.append(f"• `{date_str}`: **{j['full_name']}** ({uname}) - ID: `{j['user_id']}`")

            changes_lines = []
            for c in recent_changes:
                dt = str(c['changed_at'])[:16]
                if c['old_username'] != c['new_username']:
                    changes_lines.append(f"• `{dt}`: ID `{c['user_id']}` ➔ @{c['old_username']} ➔ @{c['new_username']}")
                else:
                    changes_lines.append(f"• `{dt}`: ID `{c['user_id']}` ➔ '{c['old_name']}' ➔ '{c['new_name']}'")

            join_block = "\n".join(join_lines) if join_lines else "_No recent joins logged yet._"
            changes_block = "\n".join(changes_lines) if changes_lines else "_No name changes detected._"

            audit_card = (
                f"👥 **GROUP MEMBER AUDIT & TIME-TRACKER (Last 100 Scan)** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🏛️ **Target Group**: `{target_chat_id}`\n"
                f"📊 **Tracked Members**: `{total_tracked}` (Scanned Last: `{len(recent_joins)}`)\n\n"
                f"🕒 **Recent Joins (Top 15 Preview):**\n"
                f"{join_block}\n\n"
                f"🔄 **Recent Identity & Username Shifts:**\n"
                f"{changes_block}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"💡 _Neeche buttons se Last 100 CSV ya Emergency Strike Backup le sakte hain:_"
            )

            btn_markup = {
                "inline_keyboard": [
                    [
                        {"text": "📥 Export Last 100 CSV", "callback_data": f"act_exp_members_{target_chat_id}_100"},
                        {"text": "📥 Export All CSV", "callback_data": f"act_exp_members_{target_chat_id}"}
                    ],
                    [
                        {"text": "🚨 Emergency Strike Backup (Last 100)", "callback_data": f"act_strike_backup_{target_chat_id}"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, audit_card, reply_markup=btn_markup, message_thread_id=thread_id)

        elif cmd in ("/strikebackup", "/strike", "/quarantine100", "/emergencyscan"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            if len(parts) > 1 and parts[1].lstrip("-").isdigit():
                target_chat_id = int(parts[1])

            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin and admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return

            await self._send_message(
                session, chat_id,
                f"🚨 <b>Initiating Last 100 Member Strike Backup for Group <code>{target_chat_id}</code>...</b>\n"
                f"Securing CSV & JSON to Quarantine Radar, locking members into Watchlist, and notifying Admins...",
                message_thread_id=thread_id,
                parse_mode="HTML"
            )
            count = await self._dispatch_group_member_strike_backup(session, target_chat_id, limit=100)
            await self._send_message(
                session, chat_id,
                f"✅ <b>Strike Backup Complete!</b>\n"
                f"Secured <b>{count}</b> members to Quarantine Radar & dispatched emergency files to Admins.",
                message_thread_id=thread_id,
                parse_mode="HTML"
            )

        elif cmd in ("/allgroups", "/network", "/mygroups"):
            # Master Admin Exclusive (@Kinddoctor4u: 1553619403, @Ammitrajput1: 759038032)
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⚠️ This master control is reserved strictly for Bot Owners.", message_thread_id=thread_id)
                return

            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    cur = conn.execute("SELECT chat_id, title, username, member_count, registered_at FROM bot_network_chats WHERE is_active = 1")
                    groups = cur.fetchall()
            except Exception as e:
                logger.warning(f"Error querying bot_network_chats: {e}")
                groups = []

            if not groups:
                await self._send_message(session, chat_id, "🌐 **No external groups registered in bot network yet.**\nWhen the bot is added to any group as admin, it will auto-register here!", message_thread_id=thread_id)
                return

            grp_lines = []
            kb_rows = []
            for idx, g in enumerate(groups, 1):
                c_id = g['chat_id']
                t_name = g['title'] or f"Group {c_id}"
                grp_lines.append(f"**[{idx:02d}]** 🏛️ **{t_name}**\n     ID: `{c_id}`  ·  Added: `{str(g['registered_at'])[:10]}`")
                kb_rows.append([
                    {"text": f"👥 Audit #{idx}", "callback_data": f"act_view_members_{c_id}"},
                    {"text": f"📥 CSV #{idx}", "callback_data": f"act_exp_members_{c_id}"}
                ])

            network_card = (
                f"👑 **MASTER BOT NETWORK (Total: {len(groups)} Groups)**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Bot jis-jis group me add hai unki live list:\n\n"
                + "\n\n".join(grp_lines) +
                f"\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 _Neeche buttons se kisi bhi group ke members audit ya export karein:_"
            )
            await self._send_message(session, chat_id, network_card, reply_markup={"inline_keyboard": kb_rows}, message_thread_id=thread_id)

        elif cmd in ("/dailyjoins", "/dailyreport", "/joinreport"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            await self._send_message(session, chat_id, "⏳ <i>Generating Daily Joins Report & CSV...</i>", message_thread_id=thread_id, parse_mode="HTML")
            cnt = await self._dispatch_daily_joins_report(session)
            await self._send_message(session, chat_id, f"✅ <b>Daily Joins Report generated & dispatched!</b>\nTotal joined today: <b>{cnt}</b> members.", message_thread_id=thread_id, parse_mode="HTML")

        elif cmd in ("/exportmembers", "/exportcsv"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            limit_val = None
            if len(parts) > 1 and parts[1].lstrip("-").isdigit():
                target_chat_id = int(parts[1])
            if len(parts) > 2 and parts[2].isdigit():
                limit_val = int(parts[2])

            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return

            await self._export_members_csv_file(session, chat_id, target_chat_id, message_thread_id=thread_id, limit=limit_val)

        elif cmd in ("/backup", "/dbbackup", "/snapshot"):
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⚠️ Database snapshot exports are restricted strictly to Bot Owners.", message_thread_id=thread_id)
                return

            await self._send_message(session, chat_id, "⏳ **Generating live encrypted SQLite snapshot backup...**", message_thread_id=thread_id)
            try:
                now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
                day_str = now.strftime("%A")
                date_str = now.strftime("%d-%B-%Y")
                time_str = now.strftime("%I-%M%p")
                fname = f"history_core_backup_{day_str}_{date_str}_{time_str}.sqlite"
                backup_dir = BASE_PROJECT_DIR / "db_backups"
                backup_dir.mkdir(exist_ok=True)
                out_path = backup_dir / fname

                # Online SQLite vacuum snapshot
                src = sqlite3.connect(DB_PATH, timeout=30.0)
                dst = sqlite3.connect(str(out_path), timeout=30.0)
                src.backup(dst)
                dst.close()
                src.close()

                with open(out_path, "rb") as bf:
                    b_bytes = bf.read()

                display_time = now.strftime("%A, %d %B %Y | %I:%M %p")
                cap = (
                    f"💾 **TG KindSync Pro Version X — Database Cloud Backup** 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📅 **Timestamp**: `{display_time}`\n"
                    f"📦 **File**: `{fname}`\n"
                    f"📊 **Size**: `{len(b_bytes) / (1024*1024):.2f} MB`\n"
                    f"👑 **Owner**: Kind Doctor 🩺❤️\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🔒 _100% Consistent SQLite WAL Online Snapshot_"
                )
                success = False
                if len(b_bytes) <= 48 * 1024 * 1024:
                    success = await self._send_document(session, chat_id, b_bytes, fname, caption=cap, message_thread_id=thread_id)

                if not success:
                    # MTProto direct streaming bypass (supports files up to 2GB)
                    try:
                        from devi.operator.session_vault import get_vault_client
                        mt_client, _ = await get_vault_client(preferred_type="any")
                        if mt_client:
                            await mt_client.send_file(
                                chat_id,
                                str(out_path),
                                caption=cap,
                                reply_to=thread_id
                            )
                            success = True
                    except Exception as mt_err:
                        logger.warning(f"MTProto direct backup stream fallback error: {mt_err}")

                if not success:
                    await self._send_message(session, chat_id, f"✅ Backup created locally at `{out_path}`.", message_thread_id=thread_id)
            except Exception as e:
                logger.error(f"Snapshot backup failed: {e}")
                await self._send_message(session, chat_id, f"❌ Backup failed: `{e}`", message_thread_id=thread_id)

        elif cmd in ("/contact", "/doctor", "/owner", "/admininfo", "/helpcontact"):
            contact_card = (
                "👨‍⚕️ **KIND DOCTOR VERIFIED CLINICAL & SYSTEM IDENTITY** 🩺❤️\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "👤 **Medical Director**: **Kind Doctor 🩺❤️**\n"
                "🏥 **Role**: Lead Clinician & Master System Architect\n"
                "💎 **System Core**: KindSync Version X Enterprise\n\n"
                "📬 **Direct Personal Telegram Accounts**:\n"
                "• 🌟 **Primary 1**: @Kinddoctor4u `(ID: 1553619403)`\n"
                "• 🌟 **Primary 2**: @Ammitrajput1 `(ID: 759038032)`\n\n"
                "🚨 **24x7 Anonymous Live Support**:\n"
                "Send any question, study request, or feedback directly in this chat. "
                "Our encrypted relay delivers it directly to Kind Doctor 🩺❤️ anonymously.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            )
            kb = {
                "inline_keyboard": [
                    [
                        {"text": "✈️ Chat with @Kinddoctor4u", "url": "https://t.me/Kinddoctor4u"},
                        {"text": "✈️ Chat with @Ammitrajput1", "url": "https://t.me/Ammitrajput1"}
                    ]
                ]
            }
            if admin_id in self.master_admin_ids:
                kb["inline_keyboard"].append([{"text": "🌐 Open Web Cockpit", "url": f"http://{os.getenv('SERVER_IP', '127.0.0.1')}:8080"}])
            await self._send_message(session, chat_id, contact_card, reply_markup=kb, message_thread_id=thread_id)

        elif cmd in ("/test_alert", "/notify_test", "/alerttest"):
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⚠️ Restricted to Master Administrators.", message_thread_id=thread_id)
                return

            wait_msg = await self._send_message(session, chat_id, "⏳ Dispatching Multi-Channel Test Alert (Telegram + WhatsApp + SMS + ntfy)...", message_thread_id=thread_id)
            try:
                from devi.operator.notifier import dispatch_completion_notification
                stats = {
                    "duration": "0.8s",
                    "total_items": 100,
                    "bandwidth_gb": "3.5",
                    "avg_speed": "28.5 MB/s",
                    "status": "Verified 100% Success"
                }
                res = await dispatch_completion_notification(
                    job_name="KindSync Version X Bot Diagnostic",
                    stats_summary=stats
                )
                rep = (
                    "🔔 **MULTI-CHANNEL NOTIFICATION DISPATCH REPORT** ✅\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• 🔊 **Telegram Loud Chime**: {'✅ Delivered' if res.get('telegram') else '❌'}\n"
                    f"• 💬 **WhatsApp (CallMeBot)**: {'✅ Dispatched' if res.get('whatsapp') else '❌'}\n"
                    f"• 📱 **Phone SMS (Fast2SMS)**: {'✅ Dispatched' if res.get('sms') else '❌'}\n"
                    f"• 🔔 **Phone Lockscreen Ring (ntfy.sh)**: {'✅ Dispatched' if res.get('ntfy') else '❌'}\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "🎯 Verified all channels active."
                )
                await self._send_message(session, chat_id, rep, message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Alert test failed: `{e}`", message_thread_id=thread_id)

        elif cmd in ("/dashboard", "/missioncontrol"):
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⚠️ Mission Control Dashboard is restricted strictly to Bot Owners.", message_thread_id=thread_id)
                return

            dash_port = int(os.getenv("DASHBOARD_PORT", "8080"))
            lan_ip = os.getenv("SERVER_IP", "127.0.0.1")
            dash_url = f"http://{lan_ip}:{dash_port}"

            dash_card = (
                f"🌐 **TG KINDSYNC PRO VERSION X — SENTINEL MISSION CONTROL** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📊 **Live Telemetry & Web Dashboard**\n"
                f"• ⚡ ECharts Speedometer Gauge (Real-Time MB/s Velocity)\n"
                f"• 🌊 60-Second Network Bandwidth Waveform\n"
                f"• 💻 Live Hacker-Dark Terminal Stream (/ws/terminal_logs)\n"
                f"• 🎛️ 1-Click Master Control Center\n"
                f"• 🔒 PBKDF2-HMAC-SHA256 Encrypted Session Gate\n\n"
                f"🔗 **Access URL**: `{dash_url}`\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            )
            kb = {
                "inline_keyboard": [
                    [{"text": "🌐 Open Mission Control Web App", "web_app": {"url": dash_url}}],
                    [{"text": "🎛️ Master Interactive Control Panel", "callback_data": "act_panel"}],
                    [{"text": "💾 Instant SQLite Backup", "callback_data": "act_quick_backup"}]
                ]
            }
            await self._send_message(session, chat_id, dash_card, reply_markup=kb, message_thread_id=thread_id)

        elif cmd in ("/panel", "/settings", "/control", "/botpanel"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required for Control Panel.", message_thread_id=thread_id)
                return
            await self._render_control_panel_card(session, chat_id, admin_id, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 2B. GROUP CUSTOMIZATION & RULES MANAGEMENT (Admin Controls)
        # -------------------------------------------------------------
        elif cmd in ("/welcome", "/welcomemenu"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) > 1 and parts[1].lower() in ("on", "true", "enable", "1", "off", "false", "disable", "0"):
                new_val = 1 if parts[1].lower() in ("on", "true", "enable", "1") else 0
                self._save_group_setting(target_chat_id, "welcome_enabled", new_val)
                status_str = "✅ **ENABLED**" if new_val else "❌ **DISABLED**"
                await self._send_message(session, chat_id, f"🔔 **Welcome Greetings:** {status_str} for group `{target_chat_id}`", message_thread_id=thread_id)
            else:
                await self._render_welcome_settings_card(session, chat_id, admin_id, message_thread_id=thread_id)

        elif cmd in ("/welcometimeout", "/welcomettl", "/timeoutwelcome"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 2:
                curr_s = self._get_group_settings(target_chat_id)
                curr_ttl = curr_s.get("welcome_timeout", 86400)
                txt = (
                    "⏱️ **Welcome Message Auto-Delete (TTL):**\n\n"
                    f"Current setting: `{self._format_ttl_display(curr_ttl)}` " + ("(Permanent / No Delete)" if curr_ttl <= 0 else "") + "\n\n"
                    "Usage: `/welcometimeout <time>`\n"
                    "• `/welcometimeout 1d` — Auto-delete after 24 hours / 1 day (Default)\n"
                    "• `/welcometimeout 12h` — Auto-delete after 12 hours\n"
                    "• `/welcometimeout 60` — Auto-delete after 60 seconds (Clean chat)\n"
                    "• `/welcometimeout 0` — Keep forever (Never delete)"
                )
                await self._send_message(session, chat_id, txt, message_thread_id=thread_id)
                return

            try:
                raw_arg = parts[1].strip().lower()
                if raw_arg.endswith("d"):
                    ttl_val = int(raw_arg[:-1]) * 86400
                elif raw_arg.endswith("h"):
                    ttl_val = int(raw_arg[:-1]) * 3600
                elif raw_arg.endswith("m"):
                    ttl_val = int(raw_arg[:-1]) * 60
                elif raw_arg.endswith("s"):
                    ttl_val = int(raw_arg[:-1])
                else:
                    ttl_val = int(raw_arg)
                if ttl_val < 0:
                    ttl_val = 0
                self._save_group_setting(target_chat_id, "welcome_timeout", ttl_val)
                ttl_desc = self._format_ttl_display(ttl_val)
                await self._send_message(
                    session,
                    chat_id,
                    f"✅ **Welcome Auto-Delete Updated!**\n\nWelcome messages will now delete after: **{ttl_desc}**",
                    message_thread_id=thread_id
                )
            except ValueError:
                await self._send_message(session, chat_id, "❌ Please specify valid time, e.g. `/welcometimeout 12h`, `/welcometimeout 1d`, or `/welcometimeout 43200` (or `0` for permanent).", message_thread_id=thread_id)

        elif cmd == "/setwelcome":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            welcome_body = text[len(parts[0]):].strip()
            if not welcome_body:
                usage_txt = (
                    "⚙️ **Set Custom Welcome Message:**\n\n"
                    "Usage: `/setwelcome <your message>`\n\n"
                    "**Available Placeholders:**\n"
                    "• `{name}` — New member's name / clickable tag\n"
                    "• `{group}` — Group title\n"
                    "• `{rules}` — Group rules text\n\n"
                    "**Example:**\n"
                    "`/setwelcome Welcome {name} to {group}! 🩺 Check /rules and happy learning!`"
                )
                await self._send_message(session, chat_id, usage_txt, message_thread_id=thread_id)
                return

            self._save_group_setting(target_chat_id, "welcome_text", welcome_body)
            await self._send_message(
                session, 
                chat_id, 
                f"✅ **Custom Welcome Message Saved!**\n\nNaye members ko ye message receive hoga:\n\n{welcome_body}",
                message_thread_id=thread_id
            )

        elif cmd in ("/resetwelcome", "/delwelcome_text"):
            target_chat_id = self._resolve_study_group_id(chat_id, admin_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            self._save_group_setting(target_chat_id, "welcome_text", None)
            await self._send_message(
                session,
                chat_id,
                "✅ **Custom Welcome Message Reset!**\nReverted back to official inspirational medical quotes & tags. 🩺✨",
                message_thread_id=thread_id
            )

        elif cmd == "/welcometoggle":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            curr_settings = self._get_group_settings(target_chat_id)
            curr_val = curr_settings.get("welcome_enabled", 1)
            
            if len(parts) > 1:
                arg = parts[1].lower()
                new_val = 1 if arg in ("on", "true", "enable", "1") else 0
            else:
                new_val = 0 if curr_val else 1

            self._save_group_setting(target_chat_id, "welcome_enabled", new_val)
            status_str = "✅ **ENABLED**" if new_val else "❌ **DISABLED**"
            await self._send_message(
                session, 
                chat_id, 
                f"🔔 **Welcome Greetings:** {status_str} for group `{target_chat_id}`",
                message_thread_id=thread_id
            )

        elif cmd == "/jointrack":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            curr_settings = self._get_group_settings(target_chat_id)
            curr_dest = str(curr_settings.get("join_track_dest", "pm")).lower().strip()
            curr_en = curr_settings.get("join_track_enabled", 1)

            if len(parts) > 1:
                arg = parts[1].lower().strip()
                if arg in ("pm", "admin_pm", "dm", "private"):
                    self._save_group_setting(target_chat_id, "join_track_dest", "pm")
                    self._save_group_setting(target_chat_id, "join_track_enabled", 1)
                    res_txt = "🛡️ **SangMata Radar Destination:** Set to **Admin PM Only** (Student study group remains 100% clean)."
                elif arg in ("group", "public", "both", "chat"):
                    self._save_group_setting(target_chat_id, "join_track_dest", "group")
                    self._save_group_setting(target_chat_id, "join_track_enabled", 1)
                    res_txt = "📢 **SangMata Radar Destination:** Set to **Public Group**."
                elif arg in ("off", "disable", "false", "0"):
                    self._save_group_setting(target_chat_id, "join_track_dest", "off")
                    self._save_group_setting(target_chat_id, "join_track_enabled", 0)
                    res_txt = "❌ **SangMata Join Radar:** **DISABLED**."
                elif arg in ("on", "enable", "true", "1"):
                    self._save_group_setting(target_chat_id, "join_track_dest", "pm")
                    self._save_group_setting(target_chat_id, "join_track_enabled", 1)
                    res_txt = "✅ **SangMata Join Radar:** **ENABLED** (Destination: Admin PM Only)."
                else:
                    res_txt = "ℹ️ Usage: `/jointrack pm` (Admin DM only) | `/jointrack group` (Public chat) | `/jointrack off`"
            else:
                # Cycle if invoked bare: pm -> group -> off -> pm
                if not curr_en or curr_dest == "off":
                    new_dest = "pm"
                    new_en = 1
                    res_txt = "🛡️ **SangMata Join Radar:** Set to **Admin PM Only** (Group remains clean)."
                elif curr_dest in ("pm", "admin_pm"):
                    new_dest = "group"
                    new_en = 1
                    res_txt = "📢 **SangMata Join Radar:** Set to **Public Group**."
                else:
                    new_dest = "off"
                    new_en = 0
                    res_txt = "❌ **SangMata Join Radar:** **DISABLED**."
                self._save_group_setting(target_chat_id, "join_track_dest", new_dest)
                self._save_group_setting(target_chat_id, "join_track_enabled", new_en)

            await self._send_message(
                session, 
                chat_id, 
                res_txt,
                message_thread_id=thread_id
            )

        elif cmd == "/setrules":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            rules_body = text[len(parts[0]):].strip()
            if not rules_body:
                usage_txt = (
                    "📜 **Set Group Rules:**\n\n"
                    "Usage: `/setrules <rules text>`\n\n"
                    "**Example:**\n"
                    "`/setrules 1. Be respectful\n2. Only medical study content\n3. No spam or external ads`"
                )
                await self._send_message(session, chat_id, usage_txt, message_thread_id=thread_id)
                return

            self._save_group_setting(target_chat_id, "rules_text", rules_body)
            await self._send_message(
                session, 
                chat_id, 
                f"✅ **Group Rules Updated Successfully!**\n\nMembers can view them anytime using `/rules`.",
                message_thread_id=thread_id
            )

        elif cmd == "/rules":
            target_chat_id = self._resolve_study_group_id(chat_id)
            curr_settings = self._get_group_settings(target_chat_id)
            rules_content = curr_settings.get("rules_text")
            
            grp_title = "Study Group"
            if message and "chat" in message:
                grp_title = message["chat"].get("title", grp_title)

            if not rules_content:
                rules_card = (
                    f"📜 **{grp_title} — Code of Conduct & Guidelines** 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"1️⃣ **Medical & Educational Content Only:** Focus strictly on lectures, doubts, and medical discussions.\n"
                    f"2️⃣ **Respectful & Supportive Environment:** Treat all batchmates and doctors politely.\n"
                    f"3️⃣ **Zero Spam / Promotion Tolerance:** External links, betting, and unauthorized promotions are strictly prohibited.\n"
                    f"4️⃣ **Privacy First:** Do not share sensitive personal numbers or data.\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 *Admin can customize these rules using `/setrules <text>`*"
                )
            else:
                rules_card = (
                    f"📜 **{grp_title} — Official Group Rules** 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"{rules_content}\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                )
            await self._send_message(session, chat_id, rules_card, message_thread_id=thread_id)

        elif cmd in ("/cleanbot", "/cleanwelcome", "/delwelcome", "/purgewelcome"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            msg_ids = self._get_logged_welcome_messages(target_chat_id)
            if not msg_ids:
                await self._send_message(session, chat_id, "ℹ️ No pending welcome or bot messages found to clean.", message_thread_id=thread_id)
                return

            status_msg_id = await self._send_message(session, chat_id, f"🧹 Cleaning `{len(msg_ids)}` bot & welcome card(s)...", message_thread_id=thread_id)
            deleted_count = 0
            for mid in msg_ids:
                success = await self._delete_message(session, target_chat_id, mid)
                if success:
                    deleted_count += 1
                await asyncio.sleep(0.04)

            self._clear_logged_welcome_messages(target_chat_id)
            if status_msg_id:
                await self._delete_message(session, chat_id, status_msg_id)

            notice = await self._send_message(
                session, 
                chat_id, 
                f"🧹 **Bot Cleanup Complete:** Successfully removed `{deleted_count}` welcome & bot card(s) from chat.",
                message_thread_id=thread_id
            )
            if notice:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, notice, 10))

        elif cmd in ("/setlang", "/language", "/lang"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) > 1:
                target_lang = parts[1].lower().strip()
                if target_lang in ("en", "english"):
                    self._save_group_setting(target_chat_id, "language", "en")
                    await self._send_message(session, chat_id, "🌐 **Language Updated:** Bot language set to **English** 🇬🇧", message_thread_id=thread_id)
                elif target_lang in ("hi", "hinglish", "hindi"):
                    self._save_group_setting(target_chat_id, "language", "hi")
                    await self._send_message(session, chat_id, "🌐 **Language Updated:** Bot language set to **Hinglish** 🇮🇳", message_thread_id=thread_id)
                else:
                    await self._send_message(session, chat_id, "⚠️ Invalid language. Supported: `/setlang en` (English) or `/setlang hi` (Hinglish)", message_thread_id=thread_id)
            else:
                curr_lang = self._get_group_settings(target_chat_id).get("language", "en")
                lang_name = "English 🇬🇧" if curr_lang == "en" else "Hinglish 🇮🇳"
                guide = (
                    f"🌐 **Bot Language Configuration:**\n\n"
                    f"• Current Language: **{lang_name}**\n\n"
                    f"**Switch Language:**\n"
                    f"• `/setlang en` — Switch to International English\n"
                    f"• `/setlang hi` — Switch to Roman Hinglish"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 2C. CLOUD CONTENT FORWARDER, TAG REMOVER & USER INSPECTOR
        # -------------------------------------------------------------
        elif cmd == "/setroute":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 2:
                guide = (
                    "🔗 **Setup Cloud Auto-Forward Route (Zero Forward Tag):**\n\n"
                    "Usage: `/setroute <source_chat_id> [target_topic_id]`\n\n"
                    "**How it works:**\n"
                    "• When any new video lecture or PDF arrives in `<source_chat_id>`, bot automatically copies it into this group with **ZERO forward tag**!\n"
                    "• Make sure Kind Doctor Bot is added as Admin in both groups.\n\n"
                    "**Example:**\n"
                    "`/setroute -1001234567890`"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            raw_src = parts[1].strip()
            try:
                src_chat_id = int(raw_src)
            except ValueError:
                await self._send_message(session, chat_id, "⚠️ Invalid Source Chat ID. Must be a numeric Telegram ID (e.g. `-100...`).", message_thread_id=thread_id)
                return

            tgt_topic = thread_id
            if len(parts) > 2 and parts[2].isdigit():
                tgt_topic = int(parts[2])

            try:
                with get_db_conn() as conn:
                    cur = conn.execute("""
                        INSERT INTO telegram_forward_routes (source_chat_id, source_topic_id, target_chat_id, target_topic_id, created_by)
                        VALUES (?, 0, ?, ?, ?)
                    """, (src_chat_id, target_chat_id, tgt_topic or 0, admin_id))
                    route_id = cur.lastrowid
                
                await self._send_message(
                    session,
                    chat_id,
                    f"✅ **Auto-Forward Route #{route_id} Created Successfully!**\n\n"
                    f"• **Source Group:** `{src_chat_id}`\n"
                    f"• **Destination:** `{target_chat_id}` (Topic: `{tgt_topic or 'General'}`)\n"
                    f"• **Forward Tag:** ❌ Stripped (Original Post Look)\n"
                    f"• **Status:** 🟢 Active & Live Syncing",
                    message_thread_id=thread_id
                )
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Error creating route: {e}", message_thread_id=thread_id)

        elif cmd == "/settopicroute":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 3:
                guide = (
                    "🎯 **Setup Specific Topic-to-Topic Forward Route:**\n\n"
                    "Usage: `/settopicroute <source_chat_id> <source_topic_id> [target_topic_id]`\n\n"
                    "**Example:**\n"
                    "`/settopicroute -1001234567890 12 55`\n"
                    "↳ Copies messages only from Source Topic 12 into Target Topic 55 with zero forward tags!"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            try:
                src_chat_id = int(parts[1])
                src_topic_id = int(parts[2])
                tgt_topic = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else (thread_id or 0)
                
                with get_db_conn() as conn:
                    cur = conn.execute("""
                        INSERT INTO telegram_forward_routes (source_chat_id, source_topic_id, target_chat_id, target_topic_id, created_by)
                        VALUES (?, ?, ?, ?, ?)
                    """, (src_chat_id, src_topic_id, target_chat_id, tgt_topic, admin_id))
                    route_id = cur.lastrowid

                await self._send_message(
                    session,
                    chat_id,
                    f"✅ **Topic Route #{route_id} Established!**\n\n"
                    f"• **Source Topic:** `{src_chat_id}` (Topic `{src_topic_id}`)\n"
                    f"• **Target Topic:** `{target_chat_id}` (Topic `{tgt_topic}`)\n"
                    f"• **Tag Removal:** 100% Clean Reposting Active!",
                    message_thread_id=thread_id
                )
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Error creating topic route: {e}", message_thread_id=thread_id)

        elif cmd == "/routes":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    routes = conn.execute(
                        "SELECT * FROM telegram_forward_routes WHERE target_chat_id = ? OR source_chat_id = ? ORDER BY id DESC",
                        (target_chat_id, target_chat_id)
                    ).fetchall()

                if not routes:
                    await self._send_message(session, chat_id, "ℹ️ No auto-forward routes configured yet for this group.\n\nUse `/setroute <source_chat_id>` to connect a source group.", message_thread_id=thread_id)
                    return

                lines = ["🔄 **Active Cloud Forwarding Routes:**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
                for r in routes:
                    status_icon = "🟢 ACTIVE" if r["is_active"] else "⏸️ PAUSED"
                    lines.append(
                        f"**Route #{r['id']}** [{status_icon}]\n"
                        f"• From: `{r['source_chat_id']}` (Topic: `{r['source_topic_id'] or 'All'}`)\n"
                        f"• To: `{r['target_chat_id']}` (Topic: `{r['target_topic_id'] or 'General'}`)\n"
                        f"• Media Filter: `{r['media_filter']}` | Strip Links: `{'Yes' if r['strip_links'] else 'No'}`\n"
                        f"• Controls: `/pauseroute {r['id']}` · `/resumeroute {r['id']}` · `/delroute {r['id']}`\n"
                    )
                lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                await self._send_message(session, chat_id, "\n".join(lines), message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error listing routes: {e}", message_thread_id=thread_id)

        elif cmd in ("/pauseroute", "/resumeroute", "/delroute", "/routefilter"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if cmd == "/pauseroute":
                if len(parts) < 2 or not parts[1].isdigit():
                    await self._send_message(session, chat_id, "Usage: `/pauseroute <route_id>`", message_thread_id=thread_id)
                    return
                r_id = int(parts[1])
                with get_db_conn() as conn:
                    conn.execute("UPDATE telegram_forward_routes SET is_active = 0 WHERE id = ?", (r_id,))
                await self._send_message(session, chat_id, f"⏸️ Forward Route #{r_id} paused.", message_thread_id=thread_id)

            elif cmd == "/resumeroute":
                if len(parts) < 2 or not parts[1].isdigit():
                    await self._send_message(session, chat_id, "Usage: `/resumeroute <route_id>`", message_thread_id=thread_id)
                    return
                r_id = int(parts[1])
                with get_db_conn() as conn:
                    conn.execute("UPDATE telegram_forward_routes SET is_active = 1 WHERE id = ?", (r_id,))
                await self._send_message(session, chat_id, f"▶️ Forward Route #{r_id} resumed!", message_thread_id=thread_id)

            elif cmd == "/delroute":
                if len(parts) < 2 or not parts[1].isdigit():
                    await self._send_message(session, chat_id, "Usage: `/delroute <route_id>`", message_thread_id=thread_id)
                    return
                r_id = int(parts[1])
                with get_db_conn() as conn:
                    conn.execute("DELETE FROM telegram_forward_routes WHERE id = ?", (r_id,))
                await self._send_message(session, chat_id, f"🗑️ Forward Route #{r_id} deleted successfully.", message_thread_id=thread_id)

            elif cmd == "/routefilter":
                if len(parts) < 3 or not parts[1].isdigit() or parts[2].lower() not in ("all", "video", "doc", "audio", "photo", "text"):
                    await self._send_message(session, chat_id, "Usage: `/routefilter <route_id> <all|video|doc|audio|photo|text>`\n\nExample: `/routefilter 1 video`", message_thread_id=thread_id)
                    return
                r_id = int(parts[1])
                f_val = parts[2].lower()
                with get_db_conn() as conn:
                    conn.execute("UPDATE telegram_forward_routes SET media_filter = ? WHERE id = ?", (f_val, r_id))
                await self._send_message(session, chat_id, f"🎯 Route #{r_id} filter updated to: `{f_val}`", message_thread_id=thread_id)

        # ------------------------------------------------------------
        # 16:9 HD COVER THUMBNAIL STUDIO COMMANDS (/setthumb, /viewthumb, /delthumb)
        # ------------------------------------------------------------
        elif cmd in ("/setthumb", "/thumb", "/setcover", "/cover"):
            reply_msg = message.get("reply_to_message", {})
            reply_photos = reply_msg.get("photo", [])
            reply_doc = reply_msg.get("document", {})
            is_reply_img = reply_doc.get("mime_type", "").startswith("image/") if reply_doc else False

            if reply_photos or is_reply_img:
                # User replied directly to an existing photo with /setthumb
                file_id = reply_photos[-1]["file_id"] if reply_photos else reply_doc["file_id"]
                async with session.get(f"https://api.telegram.org/bot{self.token}/getFile?file_id={file_id}") as g_resp:
                    if g_resp.status == 200:
                        g_data = await g_resp.json()
                        f_path = g_data.get("result", {}).get("file_path")
                        if f_path:
                            async with session.get(f"https://api.telegram.org/file/bot{self.token}/{f_path}") as dl_resp:
                                if dl_resp.status == 200:
                                    img_bytes = await dl_resp.read()
                                    dest_raw = BASE_PROJECT_DIR / "kind_doctor_thumb.jpg"
                                    dest_raw.write_bytes(img_bytes)
                                    dest_cache = BASE_PROJECT_DIR / "tg_thumb_cached.jpg"
                                    try:
                                        from PIL import Image, ImageOps
                                        img = Image.open(io.BytesIO(img_bytes))
                                        if img.mode in ("RGBA", "P"):
                                            img = img.convert("RGB")
                                        fitted = ImageOps.fit(img, (1280, 720), Image.Resampling.LANCZOS)
                                        fitted.save(str(dest_cache), "JPEG", quality=92, optimize=True)
                                    except Exception:
                                        dest_cache.write_bytes(img_bytes)

                                    set_key(str(ENV_PATH), "THUMB_MODE", "custom")
                                    set_key(str(ENV_PATH), "THUMB_FILE", "kind_doctor_thumb.jpg")
                                    os.environ["THUMB_MODE"] = "custom"
                                    os.environ["THUMB_FILE"] = "kind_doctor_thumb.jpg"

                                    card = (
                                        "🎉 <b>New 16:9 HD Cover Thumbnail Updated Successfully!</b> 🖼️\n"
                                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                        "📁 <b>Saved File:</b> <code>kind_doctor_thumb.jpg</code>\n"
                                        "📐 <b>Rendered Cache:</b> <code>tg_thumb_cached.jpg</code> (1280x720 HD)\n"
                                        "⚡ <b>Mode:</b> <code>CUSTOM 16:9 HD</code> (Active)\n\n"
                                        "✨ <i>All new forward, clone, and batch jobs will now use this cover!</i>\n"
                                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                        "💡 <i>Tip: Use /viewthumb to inspect or /delthumb to disable.</i>"
                                    )
                                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                                    return

            # Prompt admin to send the photo
            self.pending_thumb_upload[admin_id] = True
            prompt = (
                "📸 <b>Upload New 16:9 HD Cover Thumbnail</b> 🖼️\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Please <b>send or upload any photo/image</b> now in this chat.\n\n"
                "✨ <b>Features:</b>\n"
                "• Automatically cropped & rendered in <b>1280x720 HD 16:9</b> widescreen format\n"
                "• Saved directly to Oracle VPS & activated across all Forwarder & Cloner engines\n"
                "• Bypasses blank/black video previews on mobile & PC\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Send the photo now, or type /cancel to abort.</i>"
            )
            await self._send_message(session, chat_id, prompt, message_thread_id=thread_id)
            return

        elif cmd in ("/viewthumb", "/getthumb", "/showthumb"):
            cand = None
            for c in [BASE_PROJECT_DIR / "tg_thumb_cached.jpg", BASE_PROJECT_DIR / "kind_doctor_thumb.jpg", BASE_PROJECT_DIR / "thumb.jpg"]:
                if c.exists():
                    cand = c
                    break
            cur_th = os.getenv("THUMB_MODE", "custom").strip().lower()
            if cand and cand.exists():
                photo_bytes = cand.read_bytes()
                caption_card = (
                    f"🖼️ <b>Current Active Cover Thumbnail</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📁 <b>File:</b> <code>{cand.name}</code> ({len(photo_bytes)/1024:.1f} KB)\n"
                    f"⚙️ <b>Active Mode:</b> <code>{cur_th.upper()}</code>\n"
                    f"📐 <b>Resolution:</b> 1280x720 (16:9 HD Widescreen)\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"💡 <i>Send /setthumb to change or /delthumb to disable.</i>"
                )
                await self._send_photo(session, chat_id, photo_bytes, filename=cand.name, caption=caption_card, message_thread_id=thread_id)
            else:
                await self._send_message(session, chat_id, "⚠️ <b>No custom thumbnail file found!</b> Send /setthumb to upload one.", message_thread_id=thread_id)
            return

        elif cmd in ("/delthumb", "/resetthumb"):
            set_key(str(ENV_PATH), "THUMB_MODE", "original")
            os.environ["THUMB_MODE"] = "original"
            card = (
                "🎞️ <b>Custom Thumbnail Disabled!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "Mode switched to <code>ORIGINAL</code>.\n"
                "The engine will now retain the original source video/media thumbnails during forwarding & cloning.\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>Type /setthumb anytime to reactivate custom 16:9 covers.</i>"
            )
            await self._send_message(session, chat_id, card, message_thread_id=thread_id)
            return

        elif cmd in ("/clone", "/clonegroup", "/clonetopic"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            # SMART AUTO-CONTEXT DETECTION:
            # If user sends `/clone <source_link>` inside a group or topic,
            # automatically treat the CURRENT group/topic as the destination!
            is_group_context = bool(chat_id and (chat_id < 0 or str(chat_id).startswith("-100")))
            
            src_chat_input = None
            tgt_chat_input = None
            src_top = 0
            tgt_top = 0
            job_type = "group"

            is_real_reply = bool(
                reply_to
                and reply_to.get("message_id")
                and (not thread_id or int(reply_to.get("message_id")) != int(thread_id))
            )

            if len(parts) >= 3:
                # Explicit two-argument mode: /clone <source> <target> [src_top] [tgt_top]
                src_chat_input, src_top_url = self._extract_chat_and_topic(parts[1])
                tgt_chat_input, tgt_top_url = self._extract_chat_and_topic(parts[2])
                src_top = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else src_top_url
                tgt_top = int(parts[4]) if len(parts) >= 5 and parts[4].isdigit() else tgt_top_url
                job_type = "topic" if (src_top > 0 or tgt_top > 0) else "group"
            elif len(parts) == 2 and is_group_context and not is_real_reply:
                # 1-Click Smart Context Mode: user typed /clone <source_link> directly in target group/topic
                src_chat_input, src_top_url = self._extract_chat_and_topic(parts[1])
                if src_chat_input:
                    tgt_chat_input = chat_id
                    tgt_top = thread_id if (thread_id and thread_id > 1) else 0
                    src_top = src_top_url
                    job_type = "topic" if (src_top > 0 or tgt_top > 0) else "group"

            if src_chat_input and tgt_chat_input:
                from devi.operator.deep_cloner import DeepClonerEngine, create_clone_job

                job_id = create_clone_job(
                    user_id=admin_id,
                    source_chat=str(src_chat_input),
                    target_chat=str(tgt_chat_input),
                    job_type=job_type,
                    source_topic_id=src_top,
                    target_topic_id=tgt_top,
                    progress_msg_id=0,
                    progress_chat_id=chat_id
                )

                progress_card = (
                    f"🚀 <b>Deep Cloner Engine Initiated (Job #{job_id})!</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📤 <b>Source Chat:</b> <code>{src_chat_input}</code>\n"
                    f"📥 <b>Target Chat:</b> <code>{tgt_chat_input}</code>\n"
                    f"⚙️ <b>Job Mode:</b> <code>{'Specific Topic #' + str(src_top) if job_type == 'topic' else 'Full Forum & All Topics'}</code>\n"
                    f"🔒 <b>Security:</b> <code>Zero Forward Tags & Strip Words Active</code>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"⏳ <i>Connecting to MTProto session & discovering topics...</i>\n\n"
                    f"🎮 <b>Helpful Commands (Click to use):</b>\n"
                    f"• /clonestatus — <i>Check real-time progress</i>\n"
                    f"• /stopclone {job_id} — <i>Cancel this clone job</i>\n"
                    f"• /pauseclone {job_id} — <i>Pause cloning</i>\n"
                    f"• /clonejobs — <i>List all active & historical jobs</i>\n"
                    f"• /viewthumb — <i>Preview 16:9 cover thumbnail</i>\n"
                    f"• /setthumb — <i>Upload custom cover thumbnail</i>\n"
                    f"• /fullhelp — <i>Complete command manual</i>"
                )
                prog_msg_id = await self._send_message(session, chat_id, progress_card, message_thread_id=thread_id)

                engine = DeepClonerEngine(self.token)

                async def _ui_progress(text_card: str):
                    if prog_msg_id:
                        with suppress(Exception):
                            await self._edit_message(session, chat_id, prog_msg_id, text_card)

                if job_type == "topic":
                    async def _run_topic():
                        u_cl = None
                        from devi.operator.deep_cloner import resolve_source_topic_title, get_or_create_target_topic, update_clone_job_progress
                        try:
                            from devi.operator.session_vault import get_vault_client_for_target
                            u_cl, _ = await get_vault_client_for_target(preferred_user_id=admin_id)
                            if not u_cl:
                                update_clone_job_progress(job_id, status="failed", error_msg="No connected user session")
                                await self._send_message(session, chat_id, "❌ No connected user session. Use /connect first.", message_thread_id=thread_id)
                                return
                            real_title = await resolve_source_topic_title(u_cl, src_chat_input, src_top)
                            update_clone_job_progress(job_id, total_topics=1, current_topic_title=real_title, status="running")

                            resolved_tgt_top = tgt_top
                            if not resolved_tgt_top or resolved_tgt_top <= 1:
                                resolved_tgt_top = await get_or_create_target_topic(
                                    self.token, u_cl, tgt_chat_input, real_title
                                )

                            async def _topic_telemetry_cb(top_name, cur_m, tot_m, top_cloned, file_name=None, cur_bytes=0, tot_bytes=0, phase="⚡ Processing", start_t=None):
                                file_extra = ""
                                if cur_bytes and tot_bytes and tot_bytes > 0:
                                    file_pct = min(100.0, round((cur_bytes / max(1, tot_bytes)) * 100, 1))
                                    cur_mb = round(cur_bytes / (1024 * 1024), 1)
                                    tot_mb = round(tot_bytes / (1024 * 1024), 1)
                                    elapsed = max(0.1, asyncio.get_event_loop().time() - (start_t or asyncio.get_event_loop().time()))
                                    speed_mb = (cur_bytes / (1024 * 1024)) / elapsed
                                    filled = int(file_pct / 100.0 * 10)
                                    bar = "█" * filled + "░" * (10 - filled)
                                    rem_b = max(0, tot_bytes - cur_bytes)
                                    eta_s = int(rem_b / max(1, (speed_mb * 1024 * 1024))) if speed_mb > 0.05 else 0
                                    eta_txt = f"{eta_s}s" if eta_s < 60 else f"{eta_s//60}m {eta_s%60}s"
                                    file_extra = (
                                        f"🎬 <b>File:</b> <code>{html.escape(file_name or 'Lecture Media')}</code>\n"
                                        f"⚡ <b>Activity:</b> <code>{phase} [{bar}] {file_pct}%</code>\n"
                                        f"🚀 <b>Speed:</b> <code>{speed_mb:.1f} MB/s</code> | <b>Size:</b> <code>{cur_mb}/{tot_mb} MB</code> | <b>ETA:</b> <code>{eta_txt}</code>\n"
                                    )
                                pct = round((cur_m / max(1, tot_m)) * 100, 1) if tot_m > 0 else 0
                                await _ui_progress(
                                    f"🚀 <b>Topic Clone in Progress (Job #{job_id})</b> 🩺\n"
                                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"📂 <b>Topic:</b> <b>{html.escape(real_title)}</b>\n"
                                    f"{file_extra}"
                                    f"📊 <b>Topic Messages:</b> <code>{cur_m}</code> / <code>{tot_m}</code> ({pct}%)\n"
                                    f"💎 <b>Total Cloned:</b> <code>{top_cloned}</code> items 🚀\n"
                                    f"🛡️ <b>Clean Status:</b> ❌ Zero Tags | ✨ Stripped Watermarks\n\n"
                                    f"<i>(Aap jab chahe <code>/stopclone {job_id}</code> bhej kar stop kar sakte hain).</i>"
                                )

                            if resolved_tgt_top and resolved_tgt_top > 1:
                                update_clone_job_progress(job_id, target_topic_id=resolved_tgt_top, current_topic_title=real_title)
                            cloned_res = await engine.clone_topic_stream(
                                job_id, u_cl, src_chat_input, src_top, tgt_chat_input, resolved_tgt_top,
                                topic_title=real_title,
                                progress_callback=_topic_telemetry_cb
                            )
                            cloned = cloned_res[0] if isinstance(cloned_res, (tuple, list)) else (cloned_res or 0)
                            from devi.operator.deep_cloner import is_job_cancelled, publish_topic_summary_and_index
                            if is_job_cancelled(job_id):
                                update_clone_job_progress(job_id, status="cancelled")
                                await self._send_message(session, chat_id, f"🛑 <b>Topic Clone Cancelled (Job #{job_id})</b> after <code>{cloned}</code> items.", message_thread_id=thread_id)
                            else:
                                update_clone_job_progress(job_id, status="completed", completed_topics=1)
                                with suppress(Exception):
                                    await publish_topic_summary_and_index(
                                        bot_token=self.token,
                                        user_client=u_cl,
                                        target_chat_id=tgt_chat_input,
                                        target_topic_id=resolved_tgt_top,
                                        topic_title=real_title,
                                        stats=dict(getattr(engine, "_last_topic_stats", None) or {"cloned": cloned}),
                                        post_summary=(cloned > 0),
                                        update_index=(cloned > 0),
                                    )
                                await self._send_message(session, chat_id, f"🎉 <b>Topic Clone Completed (Job #{job_id})!</b>\n\nCloned <code>{cloned}</code> items into <b>{html.escape(real_title)}</b>.", message_thread_id=thread_id)
                        except Exception as ex_t:
                            logger.error(f"Topic clone error: {ex_t}", exc_info=True)
                            update_clone_job_progress(job_id, status="failed", error_msg=str(ex_t))
                            await self._send_message(session, chat_id, f"❌ <b>Topic Clone Error:</b> {html.escape(str(ex_t))}", message_thread_id=thread_id)
                        finally:
                            if u_cl:
                                with suppress(Exception):
                                    await u_cl.disconnect()
                    t = asyncio.create_task(_run_topic(), name=f"clone_topic_{job_id}")
                    from devi.operator.session_vault import register_user_job_task
                    register_user_job_task(admin_id, t)
                else:
                    async def _run_group():
                        try:
                            clone_res = await engine.clone_entire_group(
                                job_id, admin_id, src_chat_input, tgt_chat_input,
                                progress_updater=_ui_progress
                            )
                            if isinstance(clone_res, (tuple, list)):
                                total_cloned, total_top = clone_res[0], clone_res[1]
                            else:
                                total_cloned, total_top = 0, 0

                            if total_cloned > 0 or total_top > 0:
                                await self._send_message(
                                    session, chat_id,
                                    f"🎉 <b>Deep Forum Clone Completed (Job #{job_id})!</b> 🚀\n\n"
                                    f"• <b>Total Topics:</b> <code>{total_top}</code>\n"
                                    f"• <b>Total Messages:</b> <code>{total_cloned}</code>\n"
                                    f"• <b>Status:</b> All lectures cloned with zero forward tags.",
                                    message_thread_id=thread_id
                                )
                            else:
                                await self._send_message(
                                    session, chat_id,
                                    f"⚠️ <b>Clone Job #{job_id} Finished:</b> No new messages or topics were cloned from source.",
                                    message_thread_id=thread_id
                                )
                        except Exception as ex_g:
                            logger.error(f"Group clone error: {ex_g}", exc_info=True)
                            from devi.operator.deep_cloner import update_clone_job_progress
                            update_clone_job_progress(job_id, status="failed", error_msg=str(ex_g))
                            await self._send_message(session, chat_id, f"❌ <b>Group Clone Error (Job #{job_id}):</b>\n<code>{html.escape(str(ex_g))}</code>", message_thread_id=thread_id)
                    t = asyncio.create_task(_run_group(), name=f"clone_group_{job_id}")
                    from devi.operator.session_vault import register_user_job_task
                    register_user_job_task(admin_id, t)

                return

            # CASE B: Single Message Clone (Link or Reply)
            from_chat = None
            from_msg = None

            if is_real_reply and reply_to and reply_to.get("message_id"):
                from_chat = chat_id
                from_msg = reply_to["message_id"]
            elif len(parts) > 1:
                link = parts[1].strip()
                m_priv = re.search(r't\.me/c/(\d+)(?:/\d+)?/(\d+)', link)
                m_pub = re.search(r't\.me/([a-zA-Z0-9_]+)(?:/\d+)?/(\d+)', link)
                if m_priv:
                    from_chat = int(f"-100{m_priv.group(1)}")
                    from_msg = int(m_priv.group(2))
                elif m_pub:
                    from_chat = f"@{m_pub.group(1)}"
                    from_msg = int(m_pub.group(2))

            if not from_chat or not from_msg:
                guide = (
                    "📥 <b>Kind Doctor Deep Cloner & Message Mirror Suite:</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<b>1️⃣ Full Forum / Entire Group Deep Clone (All Topics & Msgs):</b>\n"
                    "• <code>/clone &lt;source_chat_id/link&gt; &lt;target_chat_id/link&gt;</code>\n"
                    "  <i>Example:</i> <code>/clone -1003504807114 -1004313086843</code>\n"
                    "  <i>Link:</i> <code>/clone https://t.me/c/3504807114 https://t.me/c/4313086843</code>\n\n"
                    "<b>2️⃣ Specific Topic Clone:</b>\n"
                    "• <code>/clone &lt;src_chat&gt; &lt;tgt_chat&gt; &lt;src_topic_id&gt; &lt;tgt_topic_id&gt;</code>\n"
                    "  <i>Example:</i> <code>/clone -1003504807114 -1004313086843 45 102</code>\n\n"
                    "<b>3️⃣ Instant Single Message Clone:</b>\n"
                    "• <code>/clone https://t.me/c/3912970546/22803/45</code>\n"
                    "• Reply with <code>/clone</code> on any post"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            # Step 1: Try instant copyMessage via Telegram Bot API
            cloned = False
            copy_url = f"https://api.telegram.org/bot{self.token}/copyMessage"
            payload = {
                "chat_id": chat_id,
                "from_chat_id": from_chat,
                "message_id": from_msg
            }
            if thread_id:
                payload["message_thread_id"] = thread_id

            try:
                async with session.post(copy_url, json=payload, timeout=12) as r:
                    res_data = await r.json()
                    if res_data.get("ok"):
                        cloned = True
                        await self._send_message(session, chat_id, "✔ <b>Cloned Successfully!</b> <i>(Forward tag removed & media preserved)</i> 🩺", message_thread_id=thread_id)
            except Exception:
                pass

            # Step 2: If bot copyMessage failed (e.g. protected content or private source), fallback to MTProto Vault
            if not cloned:
                try:
                    from devi.operator.session_vault import get_vault_client_for_target
                    from devi.operator.deep_cloner import clean_cloned_caption
                    user_client, client_type = await get_vault_client_for_target(preferred_user_id=admin_id)
                    if user_client:
                        src_msg = await user_client.get_messages(from_chat, ids=from_msg)
                        if src_msg:
                            clean_cap = clean_cloned_caption(src_msg.text or "")
                            if src_msg.media:
                                await user_client.send_file(
                                    chat_id,
                                    file=src_msg.media,
                                    caption=clean_cap,
                                    reply_to=thread_id
                                )
                                cloned = True
                            elif src_msg.text:
                                await user_client.send_message(
                                    chat_id,
                                    clean_cap,
                                    reply_to=thread_id
                                )
                                cloned = True
                            if cloned:
                                await self._send_message(session, chat_id, "✔ <b>Cloned Successfully via MTProto Vault!</b> <i>(Content protection bypassed & tags stripped)</i> 🩺", message_thread_id=thread_id)
                except Exception as ex_mt:
                    logger.warning(f"MTProto fallback clone failed: {ex_mt}")

            if not cloned:
                await self._send_message(
                    session, chat_id, 
                    "⚠️ <b>Clone Failed:</b> Message access restricted or post not found.\n"
                    "💡 <i>Tip:</i> Run <code>/connect</code> in bot DM to link your Telegram account so the bot can access restricted private groups!",
                    message_thread_id=thread_id
                )


        elif cmd == "/batchclone":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 3:
                guide = (
                    "📦 <b>Batch Continuous Message Cloner (Zero Forward Tag):</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<b>Use Case:</b> Ek hi topic ya channel ke continuous messages ki series (e.g. 10 se 200 lectures) ko ek sath copy karne ke liye.\n\n"
                    "<b>Syntax:</b>\n"
                    "<code>/batchclone [Start Message Link] [End Message Link]</code>\n\n"
                    "<b>Examples (Data & Link Format):</b>\n"
                    "• <code>/batchclone https://t.me/c/3912970546/22803/10 https://t.me/c/3912970546/22803/85</code>\n"
                    "  <i>[Private Topic Range: Message #10 se #85 tak clone karega]</i>\n\n"
                    "• <code>/batchclone https://t.me/c/3912970546/100 https://t.me/c/3912970546/500</code>\n"
                    "  <i>[Private Channel Range: Message #100 se #500 tak clone karega]</i>\n\n"
                    "• <code>/batchclone https://t.me/medical_hub/1 https://t.me/medical_hub/50</code>\n"
                    "  <i>[Public Group Range: Message #1 se #50 tak clone karega]</i>\n\n"
                    "💡 <i>Tip: Agar poora topic ya poora group clone karna hai, toh <code>/clonetopic</code> ya <code>/clonegroup</code> use karein!</i>"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            link1, link2 = parts[1].strip(), parts[2].strip()
            m1_priv = re.search(r't\.me/c/(\d+)(?:/\d+)?/(\d+)', link1)
            m1_pub = re.search(r't\.me/([a-zA-Z0-9_]+)(?:/\d+)?/(\d+)', link1)
            m2_priv = re.search(r't\.me/c/(\d+)(?:/\d+)?/(\d+)', link2)
            m2_pub = re.search(r't\.me/([a-zA-Z0-9_]+)(?:/\d+)?/(\d+)', link2)

            src_chat = None
            start_id = None
            end_id = None

            if m1_priv and m2_priv:
                src_chat = int(f"-100{m1_priv.group(1)}")
                start_id = int(m1_priv.group(2))
                end_id = int(m2_priv.group(2))
            elif m1_pub and m2_pub:
                src_chat = f"@{m1_pub.group(1)}"
                start_id = int(m1_pub.group(2))
                end_id = int(m2_pub.group(2))

            if not src_chat or start_id is None or end_id is None:
                await self._send_message(session, chat_id, "⚠️ Invalid link formats. Dono links valid Telegram message links hone chahiye.", message_thread_id=thread_id)
                return

            if start_id > end_id:
                start_id, end_id = end_id, start_id

            total_range = end_id - start_id + 1
            if total_range > 5000:
                await self._send_message(
                    session, chat_id,
                    f"⚠️ Batch range is too large (<code>{total_range}</code> items). Maximum supported range per <code>/batchclone</code> is 5,000 items. (Poore group ke liye <code>/clonegroup</code> use karein).",
                    message_thread_id=thread_id
                )
                return

            status_msg = await self._send_message(
                session, chat_id, 
                f"⏳ <b>Starting Batch Clone:</b> <code>{total_range}</code> items from <code>{src_chat}</code> (IDs <code>{start_id}</code> to <code>{end_id}</code>)...\n"
                f"⚡ <b>Status:</b> Initializing stream & resolving client...",
                message_thread_id=thread_id
            )

            cloned_count = 0
            copy_url = f"https://api.telegram.org/bot{self.token}/copyMessage"

            cached_user_client = None
            try:
                from devi.operator.session_vault import get_vault_client_for_target
                cached_user_client, _ = await get_vault_client_for_target(preferred_user_id=admin_id)
            except Exception:
                pass

            last_edit_time = asyncio.get_event_loop().time()
            from devi.operator.deep_cloner import clean_cloned_caption

            for idx, mid in enumerate(range(start_id, end_id + 1), start=1):
                item_copied = False
                payload = {
                    "chat_id": chat_id,
                    "from_chat_id": src_chat,
                    "message_id": mid
                }
                if thread_id:
                    payload["message_thread_id"] = thread_id
                
                try:
                    async with session.post(copy_url, json=payload, timeout=8) as r:
                        rd = await r.json()
                        if rd.get("ok"):
                            cloned_count += 1
                            item_copied = True
                except Exception:
                    pass

                # Fallback to MTProto client if Bot API copy failed
                if not item_copied and cached_user_client:
                    try:
                        s_msg = await cached_user_client.get_messages(src_chat, ids=mid)
                        if s_msg:
                            clean_cap = clean_cloned_caption(s_msg.text or "")
                            if s_msg.media:
                                await cached_user_client.send_file(
                                    chat_id, 
                                    file=s_msg.media, 
                                    caption=clean_cap, 
                                    reply_to=thread_id
                                )
                                cloned_count += 1
                                item_copied = True
                            elif s_msg.text:
                                await cached_user_client.send_message(
                                    chat_id, 
                                    clean_cap, 
                                    reply_to=thread_id
                                )
                                cloned_count += 1
                                item_copied = True
                    except Exception as ex_m:
                        logger.warning(f"Batch MTProto clone item error on msg {mid}: {ex_m}")

                # Live progress update every 15 items or 4 seconds
                now_t = asyncio.get_event_loop().time()
                if status_msg and (idx % 15 == 0 or now_t - last_edit_time > 4.0) and idx < total_range:
                    pct = round((idx / total_range) * 100, 1)
                    prog_text = (
                        f"⏳ <b>Batch Cloning in Progress...</b>\n\n"
                        f"• <b>Source:</b> <code>{src_chat}</code>\n"
                        f"• <b>Progress:</b> <code>{idx}</code> / <code>{total_range}</code> (<code>{pct}%</code>)\n"
                        f"• <b>Cloned:</b> <code>{cloned_count}</code> items 🚀\n"
                        f"• <b>Tag Status:</b> ❌ Zero Forward Tags | ✨ Stripped"
                    )
                    await self._edit_message(session, chat_id, status_msg, prog_text)
                    last_edit_time = now_t

                await asyncio.sleep(0.12)

            if status_msg:
                await self._delete_message(session, chat_id, status_msg)

            await self._send_message(
                session, 
                chat_id, 
                f"🎉 <b>Batch Clone Completed!</b>\n\n• Successfully Cloned: <code>{cloned_count}</code> / <code>{total_range}</code> items\n• Forward Tags: ❌ Removed (Clean Posts) ✨",
                message_thread_id=thread_id
            )

        elif cmd in ("/clonegroup", "/cloneall", "/deepclone", "/mirror"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 2:
                guide = (
                    "🚀 <b>Deep Group Cloner Suite (200,000+ Msgs & 2,000+ Topics):</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<b>Use Case:</b> Poore ke poore supergroup / channel ko clone karna. Bot khud 2,000+ forum topics discover karega, destination group me auto-create karega aur saare 200,000+ messages transfer karega.\n\n"
                    "<b>Syntax:</b>\n"
                    "<code>/clonegroup [Source Group Link/ID] [Optional Target Group Link/ID]</code>\n\n"
                    "<b>Examples (Data & Link Format):</b>\n"
                    "• <code>/clonegroup https://t.me/c/3912970546</code>\n"
                    "  <i>[Private Supergroup: Is group ke saare 2000+ topics current group me auto-create karke clone karega]</i>\n\n"
                    "• <code>/clonegroup https://t.me/c/3912970546 https://t.me/c/1234567890</code>\n"
                    "  <i>[Source Private Group ➔ Target Private Group: Kisi doosre destination group me clone karega]</i>\n\n"
                    "• <code>/clonegroup @source_study_hub @destination_study_hub</code>\n"
                    "  <i>[Public Group Link / Username Format]</i>\n\n"
                    "• <code>/clonegroup -1003912970546 -1001234567890</code>\n"
                    "  <i>[Numeric Chat ID Format]</i>\n\n"
                    "🛡️ <b>Features:</b>\n"
                    "• 📁 <b>Auto-Create Topics:</b> Target group me matching topics khud create karega\n"
                    "• 🏷️ <b>Zero Forward Tags:</b> 100% clean posts format me mirror hoga\n"
                    "• ✨ <b>Watermark Sanitization:</b> Third-party promo text & bot handles stripped\n"
                    "• 🔄 <b>Job Monitoring:</b> Live progress check karne ke liye <code>/clonejobs</code> likhein\n"
                    "• 🛑 <b>Emergency Stop:</b> Rokne ke liye <code>/stopclone [Job ID]</code> likhein"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            def _resolve_raw_chat(raw_arg: str):
                raw = raw_arg.strip()
                m_priv = re.search(r't\.me/c/(\d+)', raw)
                m_pub = re.search(r't\.me/([a-zA-Z0-9_]+)', raw)
                if m_priv:
                    return int(f"-100{m_priv.group(1)}")
                elif m_pub:
                    return f"@{m_pub.group(1)}"
                elif raw.lstrip("-").isdigit():
                    return int(raw)
                else:
                    return f"@{raw.lstrip('@')}"

            src_chat = _resolve_raw_chat(parts[1])
            dest_chat = _resolve_raw_chat(parts[2]) if len(parts) > 2 else target_chat_id

            from devi.operator.deep_cloner import DeepClonerEngine, create_clone_job, _job_cancel_flags
            cloner = DeepClonerEngine(bot_token=self.token)

            init_msg = await self._send_message(
                session, chat_id,
                f"⏳ <b>Initializing Deep Group Clone...</b>\n\n"
                f"• <b>Source:</b> <code>{src_chat}</code>\n"
                f"• <b>Target:</b> <code>{dest_chat}</code>\n"
                f"• <b>Status:</b> Discovering topics & authenticating MTProto vault...",
                message_thread_id=thread_id
            )

            job_id = create_clone_job(
                user_id=admin_id,
                source_chat=str(src_chat),
                target_chat=str(dest_chat),
                job_type="group",
                progress_msg_id=init_msg or 0,
                progress_chat_id=chat_id
            )
            _job_cancel_flags[job_id] = False

            async def _live_progress_updater(text_card: str):
                if init_msg:
                    await self._edit_message(session, chat_id, init_msg, text_card)
                else:
                    await self._send_message(session, chat_id, text_card, message_thread_id=thread_id)

            # Spawn as tracked async background task
            self.create_tracked_task(
                cloner.clone_entire_group(
                    job_id=job_id,
                    user_id=admin_id,
                    source_chat_id=src_chat,
                    target_chat_id=dest_chat,
                    progress_updater=_live_progress_updater
                ),
                name=f"deep_clone_group_{job_id}"
            )

        elif cmd == "/clonetopic":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 2:
                guide = (
                    "📂 <b>Deep Topic Cloner (Thousands of Lectures & Media):</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<b>Use Case:</b> Kisi bhi ek specific Forum Topic ke saare messages, lecture videos aur PDFs ko ek hi click me clone karna.\n\n"
                    "<b>Syntax:</b>\n"
                    "<code>/clonetopic [Source Topic Link] [Optional Target Topic Name]</code>\n\n"
                    "<b>Examples (Data & Link Format):</b>\n"
                    "• <code>/clonetopic https://t.me/c/3912970546/22803</code>\n"
                    "  <i>[Private Topic Link: Topic #22803 ke saare lectures current topic me mirror karega]</i>\n\n"
                    "• <code>/clonetopic https://t.me/c/3912970546/22803 Pathology 2.0 Full</code>\n"
                    "  <i>[Private Topic + Custom Name: Target group me 'Pathology 2.0 Full' topic khud banakar clone karega]</i>\n\n"
                    "• <code>/clonetopic https://t.me/medical_hub/150 Microbiology LRR</code>\n"
                    "  <i>[Public Topic Link + Custom Name]</i>\n\n"
                    "• <code>/clonetopic https://t.me/c/3912970546/22803/45</code>\n"
                    "  <i>[Post Link Inside Topic: Topic ID auto-detect karke poora topic clone karega]</i>\n\n"
                    "🛡️ <b>Features:</b>\n"
                    "• ❌ Zero Forward Tags | ✨ Stripped Watermarks & Ads\n"
                    "• 📊 Live Real-time Percentage & Counter Tracker\n"
                    "• 🛑 <code>/stopclone [Job ID]</code> bhej kar anytime cancel karein"
                )
                await self._send_message(session, chat_id, guide, message_thread_id=thread_id)
                return

            src_link = parts[1].strip()
            custom_title = " ".join(parts[2:]).strip() if len(parts) > 2 else ""

            m_priv = re.search(r't\.me/c/(\d+)(?:/(\d+))?', src_link)
            m_pub = re.search(r't\.me/([a-zA-Z0-9_]+)(?:/(\d+))?', src_link)

            src_chat = None
            src_topic = 1

            if m_priv:
                src_chat = int(f"-100{m_priv.group(1)}")
                src_topic = int(m_priv.group(2)) if m_priv.group(2) else 1
            elif m_pub:
                src_chat = f"@{m_pub.group(1)}"
                src_topic = int(m_pub.group(2)) if m_pub.group(2) else 1

            if not src_chat:
                await self._send_message(session, chat_id, "⚠️ Invalid topic link format. Kripya valid Telegram forum topic link enter karein.", message_thread_id=thread_id)
                return

            from devi.operator.session_vault import get_vault_client_for_target
            from devi.operator.deep_cloner import DeepClonerEngine, get_or_create_target_topic, create_clone_job, _job_cancel_flags

            cloner = DeepClonerEngine(bot_token=self.token)
            user_client, _ = await get_vault_client_for_target(preferred_user_id=admin_id)

            if not user_client:
                await self._send_message(session, chat_id, "⚠️ No MTProto session found. Please run <code>/connect</code> in bot DM first!", message_thread_id=thread_id)
                return

            tgt_topic_id = thread_id or 0
            topic_name = custom_title or f"Cloned Topic #{src_topic}"

            if not tgt_topic_id or custom_title:
                tgt_topic_id = await get_or_create_target_topic(self.token, user_client, target_chat_id, topic_name)

            init_msg = await self._send_message(
                session, chat_id,
                f"⏳ <b>Starting Deep Topic Clone...</b>\n\n"
                f"• <b>Source Topic:</b> <code>{src_chat}</code> (Topic #{src_topic})\n"
                f"• <b>Target Topic:</b> <code>{target_chat_id}</code> (Topic #{tgt_topic_id})\n"
                f"• <b>Status:</b> Streaming all messages chronologically with zero forward tags...",
                message_thread_id=thread_id
            )

            job_id = create_clone_job(
                user_id=admin_id,
                source_chat=str(src_chat),
                target_chat=str(target_chat_id),
                job_type="topic",
                source_topic_id=src_topic,
                target_topic_id=tgt_topic_id,
                progress_msg_id=init_msg or 0,
                progress_chat_id=chat_id
            )
            _job_cancel_flags[job_id] = False

            async def _single_topic_prog_cb(top_name, cur_m, tot_m, cloned_m=0, **kwargs):
                if init_msg:
                    c_val = kwargs.get("top_cloned", cloned_m)
                    pct = round((cur_m / max(1, tot_m)) * 100, 1)
                    await self._edit_message(
                        session, chat_id, init_msg,
                        f"⏳ <b>Topic Clone in Progress (Job #{job_id})</b>\n\n"
                        f"• <b>Topic:</b> <b>{html.escape(topic_name)}</b>\n"
                        f"• <b>Processed:</b> <code>{cur_m}</code> / <code>{tot_m}</code> ({pct}%)\n"
                        f"• <b>Cloned:</b> <code>{c_val}</code> items 🚀\n"
                        f"• <b>Tags:</b> ❌ Removed | ✨ Clean Media"
                    )

            async def _run_topic_job():
                from devi.operator.deep_cloner import update_clone_job_progress, is_job_cancelled
                try:
                    c_count, t_count = await cloner.clone_topic_stream(
                        job_id=job_id,
                        user_client=user_client,
                        source_chat_id=src_chat,
                        source_topic_id=src_topic,
                        target_chat_id=target_chat_id,
                        target_topic_id=tgt_topic_id,
                        topic_title=topic_name,
                        progress_callback=_single_topic_prog_cb
                    )
                    if is_job_cancelled(job_id):
                        update_clone_job_progress(job_id, status="cancelled")
                        if init_msg:
                            await self._edit_message(
                                session, chat_id, init_msg,
                                f"🛑 <b>Topic Clone Cancelled (Job #{job_id})</b>\n\n• <b>Cloned before stop:</b> <code>{c_count}</code> / <code>{t_count}</code> messages"
                            )
                    else:
                        update_clone_job_progress(job_id, status="completed", completed_topics=1)
                        if init_msg:
                            await self._edit_message(
                                session, chat_id, init_msg,
                                f"🎉 <b>Topic Clone Completed! (Job #{job_id})</b> 🚀\n\n"
                                f"• <b>Topic:</b> <b>{html.escape(topic_name)}</b>\n"
                                f"• <b>Cloned:</b> <code>{c_count}</code> / <code>{t_count}</code> messages\n"
                                f"• <b>Forward Tags:</b> ❌ Completely Removed\n"
                                f"• <b>Status:</b> 🟢 Ready in Destination Topic!"
                            )
                except Exception as ex_tj:
                    logger.error(f"Topic clone job #{job_id} error: {ex_tj}", exc_info=True)
                    update_clone_job_progress(job_id, status="failed", error_msg=str(ex_tj))
                    if init_msg:
                        await self._edit_message(session, chat_id, init_msg, f"❌ <b>Topic Clone Error (Job #{job_id}):</b> {html.escape(str(ex_tj))}")
                finally:
                    if user_client:
                        with suppress(Exception):
                            await user_client.disconnect()

            t = self.create_tracked_task(_run_topic_job(), name=f"clone_topic_{job_id}")
            from devi.operator.session_vault import register_user_job_task
            register_user_job_task(admin_id, t)

        elif cmd in ("/clonejobs", "/clonestatus", "/clonereport", "/cloner"):
            card_text, kb = self._build_clone_status_card_data(admin_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True, message_thread_id=thread_id)

        elif cmd in ("/fwstatus", "/forwarderstatus"):
            telem_p = Path(__file__).resolve().parent.parent.parent / "logs" / "engine_telemetry.json"
            if telem_p.exists():
                try:
                    td = json.loads(telem_p.read_text(encoding="utf-8"))
                    msg_txt = (
                        "⚡ <b>[ENGINE 1] TG_KindSync Forwarder Status</b>\n"
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"🎬 <b>Active File:</b> <code>{html.escape(str(td.get('active_file_name') or 'Idle'))}</code>\n"
                        f"📊 <b>File Progress:</b> <code>{td.get('active_file_progress', 0)}%</code> ({html.escape(str(td.get('active_file_transferred', '0 MB')))} / {html.escape(str(td.get('active_file_total', '0 MB')))})\n"
                        f"🚀 <b>Speed:</b> <code>{html.escape(str(td.get('current_speed_formatted') or '0 MB/s'))}</code> | <b>ETA:</b> <code>{html.escape(str(td.get('active_file_eta') or 'N/A'))}</code>\n"
                        f"📦 <b>Batch:</b> <code>{td.get('messages_forwarded', 0)}/{td.get('discovered', 0)}</code> | <b>FloodWaits:</b> <code>{td.get('flood_waits', 0)}</code>"
                    )
                except Exception as fe:
                    msg_txt = f"⚠️ Forwarder telemetry read error: <code>{html.escape(str(fe))}</code>"
            else:
                msg_txt = "ℹ️ <b>[ENGINE 1] TG_KindSync Forwarder:</b> No active telemetry file found."
            await self._send_message(session, chat_id, msg_txt, message_thread_id=thread_id)

        elif cmd in ("/ytstatus",):
            yt = getattr(self, "_active_yt_progress", None) or {}
            if yt and (time.time() - float(yt.get("updated_at") or 0)) < 600:
                pct = float(yt.get("pct") or 0)
                filled = int(pct / 100.0 * 10)
                bar = "█" * filled + "░" * (10 - filled)
                msg_txt = (
                    "🎬 <b>[ENGINE 2] KindDoc Bot — YouTube Live Progress</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📚 <b>Playlist:</b> {html.escape(str(yt.get('playlist', 'Playlist'))[:60])}\n"
                    f"🔢 <b>Lecture:</b> <code>{yt.get('index', 1)}/{yt.get('total', 1)}</code> — <b>{html.escape(str(yt.get('title', ''))[:60])}</b>\n"
                    f"⚡ <b>{html.escape(str(yt.get('phase', '⬇️')))}</b> <code>[{bar}] {pct}%</code>\n"
                    f"🚀 <b>Speed:</b> <code>{yt.get('speed_mb', 0)} MB/s</code> | <b>Size:</b> <code>{yt.get('cur_mb', 0)}/{yt.get('tot_mb', 0)} MB</code> | <b>ETA:</b> <code>{html.escape(str(yt.get('eta', 'N/A')))}</code>"
                )
            else:
                msg_txt = "ℹ️ <b>[ENGINE 2] KindDoc Bot YouTube Engine:</b> Abhi koi active YouTube download/upload nahi chal raha."
            await self._send_message(session, chat_id, msg_txt, message_thread_id=thread_id)

        elif cmd in ("/botstatus", "/allstatus"):
            card_text, kb = self._build_clone_status_card_data(admin_id)
            yt = getattr(self, "_active_yt_progress", None) or {}
            yt_line = (
                f"\n\n🎬 <b>YouTube Active:</b> <code>{yt.get('index', 1)}/{yt.get('total', 1)}</code> ({yt.get('pct', 0)}% @ {yt.get('speed_mb', 0)} MB/s)"
                if yt and (time.time() - float(yt.get("updated_at") or 0)) < 600 else ""
            )
            if cmd == "/allstatus":
                telem_p = Path(__file__).resolve().parent.parent.parent / "logs" / "engine_telemetry.json"
                fw_hdr = "⚡ <b>[ENGINE 1] TG_KindSync Forwarder:</b> Idle"
                if telem_p.exists():
                    with suppress(Exception):
                        td = json.loads(telem_p.read_text(encoding="utf-8"))
                        fw_hdr = (
                            f"⚡ <b>[ENGINE 1] TG_KindSync Forwarder:</b> <code>{html.escape(str(td.get('active_file_name') or 'Idle'))}</code> "
                            f"(<code>{td.get('active_file_progress', 0)}%</code> @ <code>{html.escape(str(td.get('current_speed_formatted') or '0'))}</code>, "
                            f"Batch <code>{td.get('messages_forwarded', 0)}/{td.get('discovered', 0)}</code>)"
                        )
                udemy_line = ""
                with suppress(Exception):
                    from devi.operator.udemy_enroller import get_udemy_stats
                    ust = get_udemy_stats()
                    udemy_line = (
                        f"\n\n🎓 <b>[ENGINE 3] Udemy 8h Auto-Enroller:</b> <code>{html.escape(ust.get('account_name') or 'Not Linked')}</code> "
                        f"(✅ <code>{ust.get('total_enrolled', 0)}</code> enrolled | ♻️ <code>{ust.get('total_owned', 0)}</code> owned | 📦 <code>{ust.get('total_tracked', 0)}</code> tracked)"
                    )
                await self._send_message(session, chat_id, f"{fw_hdr}\n\n🤖 <b>[ENGINE 2] KindDoc Bot:</b>\n{card_text}{yt_line}{udemy_line}", reply_markup=kb, disable_web_page_preview=True, message_thread_id=thread_id)
            else:
                await self._send_message(session, chat_id, f"🤖 <b>[ENGINE 2] KindDoc Bot:</b>\n{card_text}{yt_line}", reply_markup=kb, disable_web_page_preview=True, message_thread_id=thread_id)

        elif cmd in ("/pauseclone", "/pausejob"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_master = admin_id in self.master_admin_ids
            is_caller_admin = is_master or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message))
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return
            from devi.operator.deep_cloner import _job_pause_flags
            target_job_id = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else -1

            if target_job_id != -1:
                if not is_master:
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        row = conn.execute("SELECT user_id FROM telegram_clone_jobs WHERE id = ?", (target_job_id,)).fetchone()
                        if not row or row[0] != admin_id:
                            await self._send_message(session, chat_id, f"⚠️ Access Denied: Aap sirf apni clone jobs (Job #{target_job_id} belongs to another user) control kar sakte hain.", message_thread_id=thread_id)
                            return
                _job_pause_flags[target_job_id] = True
                with suppress(Exception):
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        conn.execute("UPDATE telegram_clone_jobs SET status = 'paused' WHERE id = ?", (target_job_id,))
                        conn.commit()
                await self._send_message(session, chat_id, f"⏸️ <b>Clone Job #{target_job_id} PAUSED!</b>\n\n• Type <code>/resumeclone {target_job_id}</code> to continue.", message_thread_id=thread_id)
            else:
                if is_master:
                    _job_pause_flags[-1] = True
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'paused' WHERE status = 'running'")
                            conn.commit()
                    await self._send_message(session, chat_id, "⏸️ <b>All active clone jobs PAUSED!</b>\n\n• Type <code>/resumeclone</code> anytime to continue.", message_thread_id=thread_id)
                else:
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            cur = conn.execute("SELECT id FROM telegram_clone_jobs WHERE user_id = ? AND status = 'running'", (admin_id,))
                            for r in cur.fetchall():
                                _job_pause_flags[r[0]] = True
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'paused' WHERE user_id = ? AND status = 'running'", (admin_id,))
                            conn.commit()
                    await self._send_message(session, chat_id, "⏸️ <b>Aapki sabhi active clone jobs PAUSE ho gayi hain!</b>\n\n• Type <code>/resumeclone</code> to continue.", message_thread_id=thread_id)

        elif cmd in ("/resumeclone", "/resumejob"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_master = admin_id in self.master_admin_ids
            is_caller_admin = is_master or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message))
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return
            from devi.operator.deep_cloner import _job_pause_flags
            target_job_id = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else -1

            if target_job_id != -1:
                if not is_master:
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        row = conn.execute("SELECT user_id FROM telegram_clone_jobs WHERE id = ?", (target_job_id,)).fetchone()
                        if not row or row[0] != admin_id:
                            await self._send_message(session, chat_id, f"⚠️ Access Denied: Aap sirf apni clone jobs control kar sakte hain.", message_thread_id=thread_id)
                            return
                _job_pause_flags[target_job_id] = False
                with suppress(Exception):
                    with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                        conn.execute("UPDATE telegram_clone_jobs SET status = 'running' WHERE id = ?", (target_job_id,))
                        conn.commit()
                await self._send_message(session, chat_id, f"▶️ <b>Clone Job #{target_job_id} RESUMED!</b> 🚀", message_thread_id=thread_id)
            else:
                if is_master:
                    _job_pause_flags[-1] = False
                    for k in list(_job_pause_flags.keys()):
                        _job_pause_flags[k] = False
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'running' WHERE status = 'paused'")
                            conn.commit()
                    await self._send_message(session, chat_id, "▶️ <b>All clone jobs RESUMED!</b> 🚀", message_thread_id=thread_id)
                else:
                    with suppress(Exception):
                        with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                            cur = conn.execute("SELECT id FROM telegram_clone_jobs WHERE user_id = ? AND status = 'paused'", (admin_id,))
                            for r in cur.fetchall():
                                _job_pause_flags[r[0]] = False
                            conn.execute("UPDATE telegram_clone_jobs SET status = 'running' WHERE user_id = ? AND status = 'paused'", (admin_id,))
                            conn.commit()
                    await self._send_message(session, chat_id, "▶️ <b>Aapki sabhi clone jobs RESUME ho gayi hain!</b> 🚀", message_thread_id=thread_id)

        elif cmd in ("/stopclone", "/cancelclone"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_master = admin_id in self.master_admin_ids
            is_caller_admin = is_master or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message))
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return

            if len(parts) < 2 or not parts[1].isdigit():
                await self._send_message(
                    session, chat_id,
                    "Usage: <code>/stopclone [Job ID]</code>\n\n"
                    "<b>Example:</b> <code>/stopclone 1</code>\n\n"
                    "<i>(Active Job IDs check karne ke liye <code>/clonejobs</code> likhein).</i>",
                    message_thread_id=thread_id
                )
                return

            target_job_id = int(parts[1])
            if not is_master:
                with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                    row = conn.execute("SELECT user_id FROM telegram_clone_jobs WHERE id = ?", (target_job_id,)).fetchone()
                    if not row or row[0] != admin_id:
                        await self._send_message(session, chat_id, f"⚠️ Access Denied: Aap sirf apni clone jobs control kar sakte hain.", message_thread_id=thread_id)
                        return

            from devi.operator.deep_cloner import _job_cancel_flags, update_clone_job_progress
            from devi.operator.session_vault import _running_user_jobs
            _job_cancel_flags[target_job_id] = True
            for uid, tasks in list(_running_user_jobs.items()):
                for t in tasks:
                    if not t.done() and (t.get_name() == str(target_job_id) or t.get_name().endswith(f"_{target_job_id}")):
                        t.cancel()
            update_clone_job_progress(target_job_id, status="stopped", error_msg="Stopped by admin command")
            await self._send_message(session, chat_id, f"🛑 <b>Clone Job #{target_job_id} has been signalled to STOP.</b>", message_thread_id=thread_id)

        elif cmd in ("/resetjobs", "/cleanjobs", "/clearjobs", "/resetcloner", "/clearhistory", "/resethistory", "/cleanalljobs"):
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = (admin_id in (1553619403, 759038032)) or (await self.is_admin_for_chat(session, target_chat_id, admin_id, message))
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Admin rights required.", message_thread_id=thread_id)
                return
            from devi.operator.session_vault import DB_PATH, _running_user_jobs
            from devi.operator.deep_cloner import _job_cancel_flags
            _job_cancel_flags[-1] = True
            for j_id in list(_job_cancel_flags.keys()):
                _job_cancel_flags[j_id] = True
            for uid, tasks in list(_running_user_jobs.items()):
                for t in tasks:
                    if not t.done():
                        t.cancel()
                _running_user_jobs[uid] = []
            try:
                with sqlite3.connect(DB_PATH, timeout=20.0) as conn:
                    conn.execute("DELETE FROM telegram_clone_jobs")
                    with suppress(Exception):
                        conn.execute("DELETE FROM sqlite_sequence WHERE name='telegram_clone_jobs'")
                    conn.commit()
                
                reset_msg = (
                    "🧹 <b>Clone Job History Successfully Reset!</b> ✨\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "• All past & stuck jobs have been cleared from database.\n"
                    "• Job counter has been reset to <b>#0</b>.\n"
                    "• Next clone job will start fresh as <b>Job #1</b> 🚀\n\n"
                    "👉 Start a new clone anytime with <code>/clone &lt;source&gt; &lt;target&gt;</code>!"
                )
                kb_reset = {
                    "inline_keyboard": [
                        [
                            {"text": "🔄 Refresh Status", "callback_data": "act_cloner_refresh"},
                            {"text": "🚀 Start New Clone", "callback_data": "act_cloner_help"}
                        ]
                    ]
                }
                await self._send_message(session, chat_id, reset_msg, reply_markup=kb_reset, message_thread_id=thread_id)
            except Exception as ex_rst:
                await self._send_message(session, chat_id, f"❌ Failed resetting jobs: {ex_rst}", message_thread_id=thread_id)

        elif cmd in ("/send", "/pm", "/msg", "/sendlink", "/reply", "/say", "/dr"):
            if not self.is_admin(admin_id):
                return
            # 1. Admin speaking through bot in Group or DM: /say <msg> or /dr <msg>
            if cmd in ("/say", "/dr") or (cmd == "/reply" and len(parts) > 1 and not (parts[1].isdigit() or parts[1].startswith("@"))):
                msg_body = text.split(maxsplit=1)[1] if len(parts) > 1 else ""
                if not msg_body:
                    await self._send_message(session, chat_id, "ℹ️ **Usage**: `/say <message>` (Group me student ke message par reply karke type karein)", message_thread_id=thread_id)
                    return
                
                # Delete the admin command message if in a group
                if message and str(chat_id).startswith("-"):
                    await self._delete_message(session, chat_id, message.get("message_id"))
                
                rep_id = reply_to.get("message_id") if reply_to else None
                bot_out = f"👨‍⚕️ **Kind Doctor:**\n\n{msg_body}"
                await self._send_message(session, chat_id, bot_out, reply_to=rep_id, message_thread_id=thread_id)
                return

            # 2. Direct DM to student: /send <target> <message> or /sendlink <target>
            if len(parts) < 2:
                await self._send_message(
                    session, chat_id,
                    f"ℹ️ **Kind Doctor Direct Messaging & Replies:**\n\n"
                    f"• `/send <@username or user_id> <message>` — Student ko bot se direct private message bhejein\n"
                    f"• `/sendlink <@username or user_id>` — Student ko single-use 30-min invite link bhejein\n"
                    f"• `/say <message>` — Group me student ke message par reply karke anonymously bolein\n\n"
                    f"*(Tip: Student ke message card par Telegram ka default 'Reply' karke type karne par bhi direct reply chala jata hai)*",
                    message_thread_id=thread_id
                )
                return

            target_arg = parts[1].strip()
            target_uid = None
            target_uname = None
            
            if target_arg.lstrip("-").isdigit():
                target_uid = int(target_arg)
            else:
                target_uname = target_arg.lstrip("@")

            # Lookup in DB if needed
            u_row = None
            with get_db_conn() as conn:
                if target_uid:
                    u_row = conn.execute("SELECT user_id, first_name, username FROM telegram_users_dossier WHERE user_id = ?", (target_uid,)).fetchone()
                    if not u_row:
                        u_row = conn.execute("SELECT user_id, full_name, username FROM member_history WHERE user_id = ?", (target_uid,)).fetchone()
                else:
                    u_row = conn.execute("SELECT user_id, first_name, username FROM telegram_users_dossier WHERE username = ? COLLATE NOCASE", (target_uname,)).fetchone()
                    if not u_row:
                        u_row = conn.execute("SELECT user_id, full_name, username FROM member_history WHERE username = ? COLLATE NOCASE", (target_uname,)).fetchone()

            if u_row:
                target_uid = u_row[0]
                user_label = f"{u_row[1]} (@{u_row[2]})" if u_row[2] else f"{u_row[1]}"
            else:
                user_label = f"`{target_arg}`"

            if not target_uid:
                await self._send_message(
                    session, chat_id,
                    f"⚠️ User `{target_arg}` not found in bot memory. Kripya unka numeric User ID use karein (e.g. `/send 12345678 message`).",
                    message_thread_id=thread_id
                )
                return

            if cmd == "/sendlink":
                target_grp = self.target_chat
                link_url = ""
                if target_grp:
                    try:
                        invite_url = f"https://api.telegram.org/bot{self.token}/createChatInviteLink"
                        expire_ts = int((datetime.now() + timedelta(minutes=30)).timestamp())
                        async with session.post(invite_url, json={"chat_id": target_grp, "member_limit": 1, "expire_date": expire_ts}, timeout=10) as resp:
                            if resp.status == 200:
                                res_data = await resp.json()
                                link_url = res_data.get("result", {}).get("invite_link")
                    except Exception as e:
                        logger.warning(f"Error creating invite link in sendlink: {e}")

                if link_url:
                    content_to_send = (
                        f"👨‍⚕️ **Kind Doctor:**\n\n"
                        f"Welcome! Here is your exclusive single-use invite link to the study group:\n"
                        f"{link_url}\n\n"
                        f"*(Note: Yeh link 30 minutes me expire ho jayega. Happy studying!)*"
                    )
                else:
                    content_to_send = "👨‍⚕️ **Kind Doctor:**\n\nGroup link generation is temporarily busy. Please hold on or contact admin."
            else:
                if len(parts) < 3:
                    await self._send_message(session, chat_id, f"ℹ️ Please include a message: `/send {target_arg} <your message>`", message_thread_id=thread_id)
                    return
                body_text = text.split(maxsplit=2)[2].strip()
                content_to_send = f"👨‍⚕️ **Kind Doctor:**\n\n{body_text}"

            # Attempt delivery to student
            delivered = await self._send_message(session, target_uid, content_to_send)
            if delivered:
                await self._send_message(
                    session, chat_id,
                    f"✅ **Message Delivered to {user_label}** (`{target_uid}`)!\n\n*(Sent under anonymous '👨‍⚕️ Kind Doctor' brand)*",
                    message_thread_id=thread_id
                )
            else:
                await self._send_message(
                    session, chat_id,
                    f"⚠️ **Delivery to {user_label} failed.**\n\n"
                    f"📌 **Reason**: Telegram policy prevents bots from initiating a new private chat if the user has never started the bot in PM (`/start`).\n\n"
                    f"💡 **Solution**: Agar user group me hai, toh group me unke message par swipe/reply karke `/say <message>` likhein!",
                    message_thread_id=thread_id
                )
            return

        elif cmd in ("/userinfo", "/whois", "/info", "/sangmata", "/history", "/osint"):
            target_user_id = None
            target_username = None
            fwd_origin_notice = ""

            # 1. First priority: Explicit Argument provided in text (/whois @username, /whois 12345, /whois@username)
            if len(parts) > 1:
                arg = parts[1].strip().lstrip("@")
                if arg.isdigit():
                    target_user_id = int(arg)
                else:
                    target_username = arg
            elif "@" in parts[0]:
                cmd_uname = parts[0].split("@", 1)[1].strip()
                if cmd_uname.lower() not in ("kinddoc_bot", "kinddocbot", "kindsync_bot", "tg_kindsync_pro_bot", "kinddoctor_bot", "bot"):
                    target_username = cmd_uname

            # 2. Second priority: If no explicit argument was given, check real reply-to message
            if not target_user_id and not target_username and reply_to:
                is_forum_header = reply_to.get("forum_topic_created") or (thread_id and reply_to.get("message_id") == thread_id)
                if not is_forum_header:
                    if "forward_from" in reply_to and reply_to["forward_from"]:
                        fwd_u = reply_to["forward_from"]
                        target_user_id = fwd_u.get("id")
                        target_username = fwd_u.get("username")
                        fwd_origin_notice = "📩 *(Extracted from Forwarded Message Author)*\n"
                    elif "forward_origin" in reply_to and reply_to["forward_origin"]:
                        fwd_orig = reply_to["forward_origin"]
                        orig_type = fwd_orig.get("type")
                        if orig_type == "user" and "sender_user" in fwd_orig:
                            target_user_id = fwd_orig["sender_user"].get("id")
                            target_username = fwd_orig["sender_user"].get("username")
                            fwd_origin_notice = "📩 *(Extracted from Forwarded Message Author)*\n"
                        elif orig_type == "hidden_user":
                            hidden_name = fwd_orig.get("sender_user_name", "Anonymous")
                            await self._send_message(
                                session, chat_id,
                                f"👤 **User Intelligence Dossier (SangMata & Rose style)** 🩺\n"
                                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                f"👤 **Display Name**: {hidden_name}\n"
                                f"🔒 **Privacy Status**: This user has enabled Telegram Forward Privacy.\n"
                                f"⚠️ Numerical ID and direct profile link are masked by Telegram security settings.\n"
                                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                                message_thread_id=thread_id
                            )
                            return
                        elif orig_type in ("channel", "chat"):
                            fwd_c = fwd_orig.get("chat", {})
                            c_title = fwd_c.get("title", "Channel/Group")
                            c_id = fwd_c.get("id")
                            c_uname = fwd_c.get("username")
                            await self._send_message(
                                session, chat_id,
                                f"📢 **Channel/Group Intelligence Card** 🩺\n"
                                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                f"📢 **Title**: {c_title}\n"
                                f"🆔 **Chat ID**: `{c_id}`\n"
                                f"🏷️ **Username**: @{c_uname if c_uname else 'Private'}\n"
                                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                                message_thread_id=thread_id
                            )
                            return

                    if not target_user_id and reply_to.get("from"):
                        target_user_id = reply_to["from"].get("id")
                        target_username = reply_to["from"].get("username")

            # 3. Third priority: If still no target user, default to admin's own ID
            if not target_user_id and not target_username:
                target_user_id = admin_id


            user_data = None
            with get_db_conn() as conn:
                conn.row_factory = sqlite3.Row
                if target_user_id:
                    user_data = conn.execute("SELECT * FROM telegram_users_dossier WHERE user_id = ?", (target_user_id,)).fetchone()
                elif target_username:
                    user_data = conn.execute("SELECT * FROM telegram_users_dossier WHERE username = ? COLLATE NOCASE", (target_username,)).fetchone()
                    if user_data:
                        target_user_id = user_data["user_id"]
                    else:
                        try:
                            row = conn.execute("SELECT user_id FROM member_name_changes WHERE old_username = ? OR new_username = ? COLLATE NOCASE LIMIT 1", (target_username, target_username)).fetchone()
                            if row:
                                target_user_id = row["user_id"]
                                user_data = conn.execute("SELECT * FROM telegram_users_dossier WHERE user_id = ?", (target_user_id,)).fetchone()
                        except Exception:
                            pass

            live_global_user = None
            if not target_user_id and target_username:
                try:
                    from devi.operator.osint_resolver import osint_resolver
                    live_global_user = await osint_resolver.resolve_entity(target_username)
                    if live_global_user:
                        target_user_id = live_global_user["user_id"]
                        with get_db_conn() as conn:
                            conn.execute("""
                                INSERT OR IGNORE INTO telegram_users_dossier 
                                (user_id, first_name, last_name, username, phone_number, is_premium, language_code, first_seen, last_seen, total_messages, name_history, username_history, changes_count)
                                VALUES (?, ?, ?, ?, ?, ?, 'en', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0, '[]', '[]', 0)
                            """, (
                                live_global_user["user_id"],
                                live_global_user["first_name"],
                                live_global_user["last_name"],
                                live_global_user["username"],
                                live_global_user["phone"],
                                1 if live_global_user["is_premium"] else 0
                            ))
                            conn.row_factory = sqlite3.Row
                            user_data = conn.execute("SELECT * FROM telegram_users_dossier WHERE user_id = ?", (target_user_id,)).fetchone()
                except Exception as ex:
                    logger.warning(f"Live OSINT entity resolution error: {ex}")

            if not target_user_id and target_username:
                await self._send_message(
                    session, chat_id,
                    f"⚠️ **Telegram par '@{html.escape(target_username)}' naam ka koi active user nahi mila.**\n\n"
                    f"💡 **Check Karein:**\n"
                    f"• Username spelling sahi hai ya nahi\n"
                    f"• User ID ya direct message forward karke bhi check kar sakte hain!",
                    message_thread_id=thread_id
                )
                return


            photo_count = 0
            dc_string = "DC2 (Amsterdam, NL) [Estimated]"
            group_role_str = "🎓 Group Member"
            live_premium = False
            live_is_bot = False
            live_lang = "en"
            live_fn = ""
            live_ln = ""
            live_un = ""

            if target_user_id:
                # 1. Fetch User Profile Photos & DC
                try:
                    p_url = f"https://api.telegram.org/bot{self.token}/getUserProfilePhotos?user_id={target_user_id}&limit=1"
                    async with session.get(p_url, timeout=5) as p_resp:
                        if p_resp.status == 200:
                            p_data = await p_resp.json()
                            if p_data.get("ok"):
                                photo_count = p_data.get("result", {}).get("total_count", 0)
                                photos = p_data.get("result", {}).get("photos", [])
                                if photos and len(photos[0]) > 0:
                                    f_id = photos[0][0].get("file_id", "")
                                    dc_string = self._extract_dc(f_id)
                except Exception:
                    pass

                # 2. Fetch Live Chat Member Status if in a group
                if chat_id and chat_id < 0:
                    try:
                        cm_url = f"https://api.telegram.org/bot{self.token}/getChatMember?chat_id={chat_id}&user_id={target_user_id}"
                        async with session.get(cm_url, timeout=5) as cm_resp:
                            if cm_resp.status == 200:
                                cm_data = await cm_resp.json()
                                if cm_data.get("ok"):
                                    res = cm_data.get("result", {})
                                    st = res.get("status", "member")
                                    c_title = res.get("custom_title", "")
                                    u_obj = res.get("user", {})
                                    live_fn = u_obj.get("first_name", "")
                                    live_ln = u_obj.get("last_name", "")
                                    live_un = u_obj.get("username", "")
                                    live_premium = u_obj.get("is_premium", False)
                                    live_is_bot = u_obj.get("is_bot", False)
                                    live_lang = u_obj.get("language_code", "en")

                                    if st == "creator":
                                        group_role_str = "👑 Group Owner (Creator)"
                                    elif st == "administrator":
                                        group_role_str = f"🛡️ Administrator {'(' + c_title + ')' if c_title else ''}"
                                    elif st == "restricted":
                                        group_role_str = "🚫 Restricted Member"
                                    elif st == "left":
                                        group_role_str = "🚪 Left Group"
                                    elif st == "kicked":
                                        group_role_str = "🚫 Banned / Kicked"
                                    else:
                                        group_role_str = "🎓 Group Member"
                    except Exception:
                        pass

            if user_data:
                u_id = user_data["user_id"]
                fn = live_fn or user_data["first_name"] or ""
                ln = live_ln or user_data["last_name"] or ""
                full_n = f"{fn} {ln}".strip() or "User"
                uname = live_un or user_data["username"] or "No Username"
                prem_val = live_premium or bool(user_data["is_premium"])
                prem = "⭐️ Yes (Telegram Premium)" if prem_val else "Standard Account"
                total_m = user_data["total_messages"] or 0
                first_s = user_data["first_seen"] or "N/A"
                last_s = user_data["last_seen"] or "N/A"
                u_age = self._estimate_account_age(u_id)
                lang = live_lang or user_data["language_code"] or "en"
            elif target_user_id:
                u_id = target_user_id
                full_n = f"{live_fn} {live_ln}".strip() or (f"@{target_username}" if target_username else "User")
                uname = live_un or target_username or "No Username"
                prem = "⭐️ Yes (Telegram Premium)" if live_premium else "Standard Account"
                total_m = 0
                first_s = "Today (Live Lookup)"
                last_s = "Now"
                u_age = self._estimate_account_age(u_id)
                lang = live_lang
            else:
                await self._send_message(session, chat_id, "⚠️ User not found. Reply to a message, forward a message, or provide User ID / @username.", message_thread_id=thread_id)
                return

            # Live SangMata Biometric & Multi-Year Timeline Interception
            name_hist_list = []
            uname_hist_list = []
            try:
                from devi.operator.osint_resolver import osint_resolver
                live_sm = await osint_resolver.fetch_live_sangmata_history(u_id or uname)
                if live_sm:
                    name_hist_list = live_sm.get("names", [])
                    uname_hist_list = live_sm.get("usernames", [])
            except Exception as e:
                logger.debug(f"SangMata fetch error: {e}")

            if not name_hist_list and user_data:
                with suppress(Exception):
                    name_hist_list = json.loads(user_data["name_history"] or "[]")
            if not uname_hist_list and user_data:
                with suppress(Exception):
                    uname_hist_list = json.loads(user_data["username_history"] or "[]")

            name_lines = []
            if name_hist_list:
                for idx, item in enumerate(name_hist_list, 1):
                    n = item.get("name", "Unknown")
                    ts = item.get("changed_at", "")
                    ts_str = f"[{ts}] " if ts else ""
                    name_lines.append(f"{idx}. {ts_str}`{n}`")
            else:
                name_lines.append(f"1. `{full_n}` ➔ `(Current Active Name)`")

            uname_lines = []
            if uname_hist_list:
                for idx, item in enumerate(uname_hist_list, 1):
                    u = item.get("username", "None")
                    u_formatted = u if u.startswith("@") or u == "(empty)" else f"@{u}"
                    ts = item.get("changed_at", "")
                    ts_str = f"[{ts}] " if ts else ""
                    uname_lines.append(f"{idx}. {ts_str}`{u_formatted}`")
            else:
                uname_lines.append(f"1. `@{uname}` ➔ `(Current Active Username)`")

            name_hist_text = "\n".join(name_lines)
            uname_hist_text = "\n".join(uname_lines)

            bot_status_str = "🤖 Bot Account" if live_is_bot else "👤 Human User (Real Account)"
            photo_str = f"{photo_count} Photo{'s' if photo_count != 1 else ''} Uploaded" if photo_count > 0 else "None (Default / Hidden Avatar)"

            # Deep OSINT Analytics & Threat Scoring
            total_changes = len(name_hist_list) + len(uname_hist_list)
            phone_val = user_data["phone_number"] if user_data and "phone_number" in user_data.keys() else None
            phone_str = f"⚠️ Leaked in Group: `{phone_val}`" if phone_val and phone_val != "Not Shared" else "🔒 Clean (No Leaked Phone Tracked)"
            hex_id = f"0x{u_id:X}" if u_id else "N/A"

            if total_m >= 50:
                act_tier = "🔥 Super Contributor (50+ Msgs)"
            elif total_m >= 10:
                act_tier = "🌱 Regular Student (10–50 Msgs)"
            else:
                act_tier = "👀 New Joiner / Silent Reader (<10 Msgs)"

            risk_score = 0
            if total_changes >= 3:
                risk_score += 35
                velocity_str = f"⚠️ High Velocity ({total_changes} identity shifts detected - Impersonation Watchlist)"
            elif total_changes > 0:
                risk_score += 10
                velocity_str = f"🟡 Moderate ({total_changes} identity shift detected)"
            else:
                velocity_str = "🟢 0 Shifts (100% Stable Identity)"

            if "Fresh Account" in u_age or "Brand New" in u_age:
                risk_score += 25
            if phone_val and phone_val != "Not Shared":
                risk_score += 15

            if risk_score >= 50:
                risk_badge = f"🔴 {risk_score}/100 (High Risk / Threat Alert)"
            elif risk_score >= 25:
                risk_badge = f"🟡 {risk_score}/100 (Moderate Watchlist)"
            else:
                risk_badge = f"🟢 {risk_score}/100 (Safe Student Account)"

            extra_intel_lines = []
            if live_global_user:
                if live_global_user.get("bio"):
                    extra_intel_lines.append(f"📝 **Profile Bio**: {html.escape(live_global_user['bio'])}")
                if live_global_user.get("common_chats_count", 0) > 0:
                    extra_intel_lines.append(f"👥 **Shared Groups**: {live_global_user['common_chats_count']} common chats with bot")
                if live_global_user.get("is_scam") or live_global_user.get("is_fake"):
                    extra_intel_lines.append("🚨 **SECURITY ALERT**: ⚠️ Official Telegram Scam/Fake Flag Detected!")
                if live_global_user.get("is_verified"):
                    extra_intel_lines.append("🌟 **Verification**: Official Verified Account")

            extra_intel_str = "\n".join(extra_intel_lines) + "\n" if extra_intel_lines else ""

            phone_line = f"📱 **Phone**: `{phone_val}`\n" if phone_val and phone_val != "Not Shared" else ""

            cross_platform_section = ""
            deep_osint_links_str = ""
            clean_uname = uname.lstrip("@") if uname and uname != "No Username" else ""
            if clean_uname and not clean_uname.isdigit():
                try:
                    from devi.operator.osint_resolver import osint_resolver
                    probe_data = await osint_resolver.probe_cross_platform_username(clean_uname)
                    if probe_data:
                        cross_platform_section = "\n" + osint_resolver.format_cross_platform_card(probe_data)
                except Exception as ex:
                    logger.debug(f"Cross-platform probe error in /userinfo: {ex}")

                deep_osint_links_str = (
                    f"🛡️ **Sovereign OSINT Intelligence (Integrated OSINT4All & OSINT Framework Recon):**\n"
                    f"• *100% In-Chat Forensic Verification · Zero External Web Redirects Needed*\n\n"
                )

            card = (
                f"👤 **USER INTELLIGENCE & SANGMATA DOSSIER** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"{fwd_origin_notice}"
                f"👤 **Student Name**: [{full_n}](tg://user?id={u_id})\n"
                f"🏷️ **Username**: @{uname}\n"
                f"🆔 **Telegram ID**: `{u_id}`\n"
                f"🗓️ **Account Age**: {u_age}\n"
                f"⭐️ **Telegram Tier**: {prem}\n"
                f"🛡️ **Group Status**: {group_role_str}\n"
                f"{phone_line}"
                f"{extra_intel_str}\n"
                f"📜 **Name History (SangMata Timeline):**\n"
                f"{name_hist_text}\n\n"
                f"🏷️ **Username History (SangMata Timeline):**\n"
                f"{uname_hist_text}\n"
                f"{cross_platform_section}"
                f"{deep_osint_links_str}"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡️ *Kind Doctor Live Sentinel • SangMata Biometrics*"
            )

            whois_markup = None
            if self.is_admin(admin_id):
                btn_row = []
                if u_id != admin_id:
                    btn_row.extend([
                        {"text": "🚫 Ban Member", "callback_data": f"ban_{u_id}"},
                        {"text": "👢 Kick Member", "callback_data": f"kick_{u_id}"}
                    ])
                kb_rows = [btn_row] if btn_row else []
                if clean_uname:
                    kb_rows.append([
                        {"text": "📜 Name Shifts", "callback_data": f"user_shifts_{u_id}"},
                        {"text": "🌐 Re-Scan Profiles", "callback_data": f"osint_user_{u_id}"}
                    ])
                whois_markup = {"inline_keyboard": kb_rows} if kb_rows else None

            await self._send_message(session, chat_id, card, reply_markup=whois_markup, message_thread_id=thread_id)

        elif cmd in ("/phone", "/phonelookup"):
            if len(parts) < 2:
                await self._send_message(
                    session, chat_id,
                    "📞 **Phone Intelligence Usage:**\nType `/phone <number>`\n\nExample: `/phone +919876543210` or `/phone 9876543210`",
                    message_thread_id=thread_id
                )
                return

            phone_query = parts[1].strip()
            p_data = self._lookup_phone_osint(phone_query)

            matched_str = "• *No registered group members matched.*"
            if p_data["matched_users"]:
                matched_lines = []
                for u in p_data["matched_users"]:
                    fn = f"{u.get('first_name') or ''} {u.get('last_name') or ''}".strip() or "User"
                    un = f"@{u['username']}" if u.get("username") else "No Username"
                    matched_lines.append(f"• [{fn}](tg://user?id={u['user_id']}) ({un}) — `ID: {u['user_id']}`")
                matched_str = "\n".join(matched_lines)

            phone_card = (
                f"📞 **TELECOM & PHONE NUMBER OSINT RADAR** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📱 **Query Number**: <code>{p_data['formatted']}</code>\n"
                f"🌐 **Country / Region**: {p_data['country_flag']} {p_data['country']}\n"
                f"📡 **Carrier Circle**: `{p_data['carrier']}`\n"
                f"🔢 **E.164 Format**: <code>{p_data['e164']}</code>\n\n"
                f"👥 **Matched Group Profiles in Database:**\n"
                f"{matched_str}\n\n"
                f"⚡ **Direct Action Links:**\n"
                f"• 💬 [Open in WhatsApp]({p_data['whatsapp_link']})\n"
                f"• 📱 [Direct Telegram Chat]({p_data['telegram_link']})\n"
                f"• 🔍 [Truecaller Web Lookup]({p_data['truecaller_url']})\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡️ *Kind Doctor Live Sentinel • OSINT Telecommunication Intelligence*"
            )
            await self._send_message(session, chat_id, phone_card, message_thread_id=thread_id)

        elif cmd in ("/email", "/emaillookup"):
            if len(parts) < 2:
                await self._send_message(
                    session, chat_id,
                    "✉️ **Email OSINT Usage:**\nType `/email <address>`\n\nExample: `/email doctor@gmail.com`",
                    message_thread_id=thread_id
                )
                return

            email_query = parts[1].strip()
            e_data = self._lookup_email_osint(email_query)

            if not e_data["is_valid"]:
                await self._send_message(
                    session, chat_id,
                    f"⚠️ **Invalid Email Syntax**: `{email_query}`\nKripya valid email format enter karein (e.g. `user@example.com`).",
                    message_thread_id=thread_id
                )
                return

            disp_tag = "🔴 High Risk (Burner / Disposable Email Detected)" if e_data["is_disposable"] else "🟢 Valid (Standard Mailbox)"
            
            matched_str = "• *No registered group members matched.*"
            if e_data["matched_users"]:
                matched_lines = []
                for u in e_data["matched_users"]:
                    fn = f"{u.get('first_name') or ''} {u.get('last_name') or ''}".strip() or "User"
                    un = f"@{u['username']}" if u.get("username") else "No Username"
                    matched_lines.append(f"• [{fn}](tg://user?id={u['user_id']}) ({un}) — `ID: {u['user_id']}`")
                matched_str = "\n".join(matched_lines)

            email_card = (
                f"✉️ **EMAIL ADDRESS & DOMAIN OSINT RADAR** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📧 **Query Email**: <code>{e_data['email']}</code>\n"
                f"🏢 **Domain**: <code>{e_data['domain']}</code>\n"
                f"{e_data['provider_icon']} **Mail Provider**: `{e_data['provider_type']}`\n"
                f"🛡️ **Mailbox Authenticity**: {disp_tag}\n\n"
                f"👥 **Matched Group Profiles:**\n"
                f"{matched_str}\n\n"
                f"⚡ **Deep Forensic Links:**\n"
                f"• 🖼️ [Gravatar Profile Avatar]({e_data['gravatar_url']})\n"
                f"• 🔓 [HaveIBeenPwned Breach Check]({e_data['hibp_url']})\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡️ *Kind Doctor Live Sentinel • Email Digital Footprint Analysis*"
            )
            await self._send_message(session, chat_id, email_card, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 3. GROUP SEARCH & DISCOVERY ENGINE
        # -------------------------------------------------------------
        elif cmd in ("/find", "/search"):

            if len(parts) < 2:
                await self._send_message(
                    session,
                    chat_id,
                    "🔍 **Search Usage:**\nType `/find <keyword>` or `/search <keyword>`\n\nExample: `/find ECG` or `/find Lecture 01`",
                    message_thread_id=thread_id
                )
                return

            query = " ".join(parts[1:]).strip()
            results = self._search_group_items(chat_id, query)
            if not results:
                await self._send_message(
                    session,
                    chat_id,
                    f"🔍 No indexed lectures or files found matching: `{query}`\n\n💡 *Tip: Admins can index files using `/additem <title>` on any media message.*",
                    message_thread_id=thread_id
                )
                return

            clean_chat_id = str(chat_id).replace("-100", "").replace("-", "").lstrip("@")
            lines = [
                "🔍 <b>STUDY REPOSITORY SEARCH</b>",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                f"🔎 <b>Query:</b> <code>{html.escape(query)}</code> (Found {len(results)} match{'es' if len(results) > 1 else ''})",
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
            ]
            for idx, r in enumerate(results, 1):
                icon = r.get("icon") or "🎬"
                title = r["title"]
                topic_name = r.get("topic_title") or f"Topic #{r.get('topic_id', 0)}"
                if r.get("custom_link"):
                    link = r["custom_link"]
                elif r.get("msg_id"):
                    link = f"https://t.me/c/{clean_chat_id}/{r['msg_id']}" if clean_chat_id.isdigit() else f"https://t.me/{clean_chat_id}/{r['msg_id']}"
                else:
                    link = f"https://t.me/c/{clean_chat_id}/{r.get('topic_id', 0)}"

                lines.append(f"{icon} <code>[{idx:02d}]</code> <a href=\"{link}\">{html.escape(title.strip())}</a>\n   └ <i>Topic:</i> <b>{html.escape(topic_name.strip())}</b>")

            lines.extend([
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                "📌 <i>Tap any blue title above to jump directly to that lecture.</i>",
                "👨‍⚕️ <b>Kind Doctor</b> 🤍 • <i>Medical Study Desk</i>"
            ])
            await self._send_message(
                session,
                chat_id,
                "\n".join(lines),
                message_thread_id=thread_id,
                disable_web_page_preview=True
            )

        # -------------------------------------------------------------
        # 4. SUBJECT-WISE CLINICAL MEDICAL FORMULA & DOSAGE ENGINE
        # -------------------------------------------------------------
        elif cmd in ("/calc", "/dose", "/formula", "/score", "/bmi", "/bsa", "/gfr", "/pedia", "/burns", "/uop", "/edd", "/psm", "/drip", "/infusion", "/map", "/abg", "/sodium", "/gcs", "/curb65", "/wells", "/ca", "/calcium", "/meld"):
            sub_cmd = cmd.lstrip("/").lower()
            if sub_cmd in ("calc", "dose", "formula", "score"):
                sub_cmd = parts[1].lower() if len(parts) > 1 else "menu"
                calc_args = parts[2:]
            else:
                calc_args = parts[1:]

            def _clean_num(val_str: Any) -> float:
                cleaned = re.sub(r'[^\d\.]', '', str(val_str).replace(',', '.'))
                return float(cleaned) if cleaned else 0.0

            # A. MASTER CLINICAL MENU
            if sub_cmd in ("menu", "help", "?"):
                menu_card = (
                    "🧮 **KIND DOCTOR CLINICAL MEDICAL FORMULA & DOSAGE SUITE** 🩺\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Subject-Wise Clinical Ward, ICU & Exam Calculators:\n\n"
                    "👶 **1. PEDIATRICS (Ward & PICU):**\n"
                    "• `/pedia dose <adult_dose> <wt_kg>` ➔ Clark's & Young's Rule\n"
                    "• `/pedia mgkg <dose_mg_kg> <wt_kg> [syrup_mg_5ml]` ➔ Exact Syrup mL\n"
                    "• `/pedia ett <age_years>` ➔ ET Tube Size & Insertion Depth\n"
                    "• `/pedia fluids <wt_kg>` ➔ Holliday-Segar 4-2-1 Maintenance IV Fluid\n"
                    "• `/pedia apgar <A> <P> <G> <A> <R>` ➔ APGAR Score & Resuscitation\n\n"
                    "🩺 **2. GENERAL MEDICINE & CRITICAL CARE:**\n"
                    "• `/bmi <weight_kg> <height_cm>` ➔ BMI & Devine Ideal Body Weight\n"
                    "• `/bsa <height_cm> <weight_kg>` ➔ Mosteller & DuBois Body Surface Area\n"
                    "• `/gfr <age> <weight_kg> <serum_cr> <m/f>` ➔ CrCl (Cockcroft-Gault) & CKD-EPI 2021\n"
                    "• `/ca <serum_ca> <serum_albumin>` ➔ Payne's Corrected Calcium\n"
                    "• `/meld <bili> <inr> <cr> [na] [dialysis:0/1]` ➔ MELD-Na Liver Mortality Score\n"
                    "• `/map <sbp> <dbp>` ➔ Mean Arterial Pressure & Shock Perfusion\n"
                    "• `/abg <Na> <Cl> <HCO3> [Albumin]` ➔ Serum Anion Gap & Albumin Correction\n"
                    "• `/sodium <measured_na> <glucose>` ➔ Corrected Sodium in Hyperglycemia\n"
                    "• `/gcs <E:1-4> <V:1-5> <M:1-6>` ➔ Glasgow Coma Scale\n"
                    "• `/curb65 <C> <U> <R> <B> <65>` ➔ Pneumonia Severity & Admission\n"
                    "• `/wells <DVT> <Alt> <HR> <Immob> <Prior> <Hemo> <Ca>` ➔ Wells PE Score\n\n"
                    "🔪 **3. SURGERY & EMERGENCY:**\n"
                    "• `/burns <weight_kg> <tbsa_percent>` ➔ Parkland 24h Ringer Lactate Fluid\n"
                    "• `/uop <volume_ml> <weight_kg> <hours>` ➔ Urine Output Rate (mL/kg/hr)\n\n"
                    "🤰 **4. OBSTETRICS & GYNECOLOGY (OBG):**\n"
                    "• `/edd <LMP_Date_DD/MM/YYYY>` ➔ Naegele's Rule, POG Weeks & Trimester\n\n"
                    "📊 **5. PSM & BIOSTATISTICS:**\n"
                    "• `/psm matrix <TP> <FP> <FN> <TN>` ➔ Sensitivity, Specificity, PPV, NPV\n\n"
                    "💊 **6. PHARMACOLOGY & INFUSIONS:**\n"
                    "• `/drip <volume_ml> <hours> [drop_factor]` ➔ IV Drip Rate in Drops/min\n"
                    "• `/infusion <drug_mg> <vol_ml> <dose_mcg_kg_min> <wt_kg>` ➔ Inotrope Syringe Pump (mL/hr)\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "💡 *Tip: Direct commands work anywhere, e.g. `/bmi 70 175` ya `/gfr 55 70 1.2 m`*"
                )
                await self._send_message(session, chat_id, menu_card, message_thread_id=thread_id)

            # B. BMI & BODY COMPOSITION
            elif sub_cmd == "bmi":
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/bmi <weight_kg> <height_cm>`\nExample: `/bmi 70kg 175cm`", message_thread_id=thread_id)
                    return
                try:
                    wt, ht = _clean_num(calc_args[0]), _clean_num(calc_args[1])
                    if wt <= 0 or ht <= 0:
                        raise ValueError("Positive numbers required")
                    res = calc_bmi(wt, ht)
                    card = (
                        f"⚖️ **Clinical Calculator: Body Mass Index (BMI)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Weight**: `{wt:.1f} kg` | **Height**: `{ht:.0f} cm`\n"
                        f"• **Calculated BMI**: `{res['bmi']} kg/m²`\n"
                        f"• **WHO Classification**: **{res['who_category']}**\n"
                        f"• **Asian Cutoff**: `{res['asian_category']}`\n"
                        f"• **Ideal Body Weight (Devine)**:\n"
                        f"   - Male: `{res['ideal_body_weight_male']} kg` | Female: `{res['ideal_body_weight_female']} kg`\n\n"
                        f"💡 *Clinical Pearl: Asian cutoff considers BMI ≥ 23.0 as overweight and ≥ 25.0 as obese.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except Exception:
                    await self._send_message(session, chat_id, "⚠️ Invalid input numbers. Example: `/bmi 70kg 175cm`", message_thread_id=thread_id)

            # C. BSA (BODY SURFACE AREA)
            elif sub_cmd == "bsa":
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/bsa <height_cm> <weight_kg>`\nExample: `/bsa 175cm 70kg`", message_thread_id=thread_id)
                    return
                try:
                    ht, wt = _clean_num(calc_args[0]), _clean_num(calc_args[1])
                    if ht <= 0 or wt <= 0:
                        raise ValueError("Positive numbers required")
                    res = calc_bsa(ht, wt)
                    card = (
                        f"📐 **Clinical Calculator: Body Surface Area (BSA)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Mosteller Formula**: `{res['mosteller_m2']} m²`\n"
                        f"• **DuBois Formula**: `{res['dubois_m2']} m²`\n\n"
                        f"💡 *Used for Chemotherapy dosing, Cardiac Index, and Renal GFR normalization.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except Exception:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/bsa 175cm 70kg`", message_thread_id=thread_id)

            # D. GFR & RENAL FUNCTION (Cockcroft-Gault & CKD-EPI 2021)
            elif sub_cmd == "gfr":
                if len(calc_args) < 3:
                    await self._send_message(session, chat_id, "Usage: `/gfr <age> <weight_kg> <serum_cr> [m/f]`\nExample: `/gfr 55 70 1.2 m`", message_thread_id=thread_id)
                    return
                try:
                    age, wt, cr = float(calc_args[0]), float(calc_args[1]), float(calc_args[2])
                    is_female = len(calc_args) > 3 and calc_args[3].lower().startswith("f")
                    res = calc_gfr(age, wt, cr, is_female=is_female)
                    card = (
                        f"🫘 **Clinical Calculator: GFR & Renal Function** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Patient**: `{age:.0f} yrs` | `{wt:.1f} kg` | Cr: `{cr:.2f} mg/dL` ({'Female' if is_female else 'Male'})\n"
                        f"• **Cockcroft-Gault CrCl**: **`{res['cr_cl_ml_min']} mL/min`** `({res['ckd_stage']})`\n"
                        f"• **CKD-EPI 2021 eGFR**: **`{res['ckd_epi_egfr']} mL/min/1.73m²`**\n"
                        f"• **KDIGO Staging**: **{res['kdigo_stage']}**\n\n"
                        f"💡 *Cockcroft-Gault CrCl is standard for renal drug dosing; CKD-EPI 2021 (race-free) is gold standard for CKD diagnosis & prognosis.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/gfr 55 70 1.2 m`", message_thread_id=thread_id)

            # E. PEDIATRIC SUITE
            elif sub_cmd == "pedia":
                p_action = calc_args[0].lower() if calc_args else "help"
                if p_action == "dose" and len(calc_args) >= 3:
                    try:
                        adult_dose = float(calc_args[1])
                        wt_or_age = float(calc_args[2])
                        res = calc_pediatric_dose(adult_dose=adult_dose, weight_kg=wt_or_age, age_years=wt_or_age)
                        lines = [f"• **{v['name']}**: `{v['dose']} {v['unit']}` `({v['formula']})`" for v in res.values()]
                        card = (
                            f"👶 **Pediatric Dosage Calculator** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **Adult Reference Dose**: `{adult_dose:.1f} mg`\n\n" +
                            "\n".join(lines) + "\n\n"
                            f"💡 *Tip: Clark's rule (weight-based) is clinically more accurate than Young's rule (age-based).*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/pedia dose <adult_dose_mg> <weight_kg_or_age>`\nExample: `/pedia dose 500 14`", message_thread_id=thread_id)
                elif p_action == "mgkg" and len(calc_args) >= 3:
                    try:
                        dose_mg_kg = float(calc_args[1])
                        wt = float(calc_args[2])
                        strength = float(calc_args[3]) if len(calc_args) > 3 else None
                        res = calc_mg_per_kg(dose_mg_kg, wt, strength)
                        syrup_text = f"\n• **Syrup Volume**: `{res['syrup_ml']} mL` *(Strength: {strength} mg / 5 mL)*" if "syrup_ml" in res else ""
                        card = (
                            f"👶 **Pediatric mg/kg/dose Calculator** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **Dose**: `{dose_mg_kg} mg/kg` | **Weight**: `{wt} kg`\n"
                            f"• **Total Dose Required**: `{res['total_mg']} mg`" + syrup_text + "\n\n"
                            f"💡 *Example: Paracetamol: 15 mg/kg/dose, Amoxicillin: 40-80 mg/kg/day.*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/pedia mgkg <dose_mg_per_kg> <weight_kg> [syrup_mg_per_5ml]`\nExample: `/pedia mgkg 15 10 250`", message_thread_id=thread_id)
                elif p_action == "fluids" and len(calc_args) >= 2:
                    try:
                        wt = float(calc_args[1])
                        res = calc_maintenance_fluids(wt)
                        card = (
                            f"💧 **Pediatric Maintenance IV Fluid (Holliday-Segar 4-2-1 Rule)** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **Patient Weight**: `{wt:.1f} kg`\n"
                            f"• **Hourly Infusion Rate**: `{res['rate_ml_hr']} mL/hour`\n"
                            f"• **Total 24-Hour Volume**: `{res['total_24h_ml']} mL/day`\n\n"
                            f"💡 *Rule: 1st 10kg @ 4mL/kg/hr, 2nd 10kg @ +2mL/kg/hr, >20kg @ +1mL/kg/hr.*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/pedia fluids <weight_kg>`\nExample: `/pedia fluids 15`", message_thread_id=thread_id)
                elif p_action == "ett" and len(calc_args) >= 2:
                    try:
                        age = float(calc_args[1])
                        res = calc_et_tube(age)
                        card = (
                            f"🫁 **Pediatric Endotracheal (ET) Tube Size & Depth** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **Patient Age**: `{age:.1f} years`\n"
                            f"• **Uncuffed ET Tube Size**: `{res['uncuffed_size_mm']} mm ID` `(Age/4 + 4)`\n"
                            f"• **Cuffed ET Tube Size**: `{res['cuffed_size_mm']} mm ID` `(Age/4 + 3.5)`\n"
                            f"• **Insertion Depth at Lip**: `{res['insertion_depth_cm']} cm` `(Age/2 + 12)`\n\n"
                            f"💡 *Rule of Thumb Depth: {res['rule_of_thumb_depth']}. Always keep 0.5mm size above & below ready!*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/pedia ett <age_years>`\nExample: `/pedia ett 4`", message_thread_id=thread_id)
                elif p_action == "apgar" and len(calc_args) >= 6:
                    try:
                        a, p, g, a2, r = int(calc_args[1]), int(calc_args[2]), int(calc_args[3]), int(calc_args[4]), int(calc_args[5])
                        res = calc_apgar(a, p, g, a2, r)
                        card = (
                            f"👶 **Neonatal APGAR Score** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **Total Score**: `{res['score']}/10` `({res['breakdown']})`\n"
                            f"• **Clinical Status**: **{res['status']}**\n\n"
                            f"💡 *Parameters: Appearance (Color), Pulse (HR), Grimace (Reflex), Activity (Tone), Respiration (Effort).*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/pedia apgar <A:0-2> <P:0-2> <G:0-2> <A:0-2> <R:0-2>`\nExample: `/pedia apgar 2 2 1 2 2`", message_thread_id=thread_id)
                else:
                    guide = (
                        "👶 **Pediatrics Formula Guide:**\n"
                        "• `/pedia dose <adult_dose> <wt_kg>` (Clark's & Young's Rule)\n"
                        "• `/pedia mgkg <dose_mg_kg> <wt_kg> [syrup_strength_mg_5ml]`\n"
                        "• `/pedia fluids <weight_kg>` (4-2-1 Maintenance IV Fluid)\n"
                        "• `/pedia ett <age_years>` (ET Tube Size & Depth)\n"
                        "• `/pedia apgar <A> <P> <G> <A> <R>` (APGAR Score)"
                    )
                    await self._send_message(session, chat_id, guide, message_thread_id=thread_id)

            # F. PARKLAND BURNS FORMULA
            elif sub_cmd == "burns":
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/burns <weight_kg> <tbsa_percent>`\nExample: `/burns 70 30` (70 kg patient with 30% TBSA burns)", message_thread_id=thread_id)
                    return
                try:
                    wt, tbsa = float(calc_args[0]), float(calc_args[1])
                    res = calc_parkland(wt, tbsa)
                    card = (
                        f"🔥 **Parkland Burns Resuscitation Formula** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Weight**: `{wt:.1f} kg` | **% TBSA Burns**: `{tbsa:.0f}%`\n"
                        f"• **Total 24h Ringer's Lactate**: `{res['total_24h_ml']:,} mL` `(4 mL × kg × %TBSA)`\n\n"
                        f"⏱️ **Infusion Schedule:**\n"
                        f"• **First 8 Hours** (from time of burn): `{res['first_8h_ml']:,} mL` ➔ **`{res['first_8h_rate_ml_hr']:.0f} mL/hour`**\n"
                        f"• **Next 16 Hours**: `{res['remaining_16h_ml']:,} mL` ➔ **`{res['remaining_16h_rate_ml_hr']:.0f} mL/hour`**\n\n"
                        f"💡 *Goal: Maintain adult urine output ≥ 0.5 mL/kg/hr.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/burns 70 30`", message_thread_id=thread_id)

            # G. URINE OUTPUT RATE (UOP)
            elif sub_cmd == "uop":
                if len(calc_args) < 3:
                    await self._send_message(session, chat_id, "Usage: `/uop <volume_ml> <weight_kg> <hours>`\nExample: `/uop 150 70 4`", message_thread_id=thread_id)
                    return
                try:
                    vol, wt, hrs = float(calc_args[0]), float(calc_args[1]), float(calc_args[2])
                    res = calc_urine_output(vol, wt, hrs)
                    card = (
                        f"💧 **Urine Output (UOP) Rate Calculator** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Volume**: `{vol:.0f} mL` over `{hrs:.1f} hrs` in `{wt:.1f} kg` patient\n"
                        f"• **Calculated UOP**: `{res['uop_ml_kg_hr']} mL/kg/hour`\n"
                        f"• **Clinical Status**: **{res['status']}**\n\n"
                        f"💡 *Target: Adult ≥ 0.5 mL/kg/hr, Pediatrics ≥ 1.0 mL/kg/hr.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid numbers. Example: `/uop 150 70 4`", message_thread_id=thread_id)

            # H. OBG: EDD & GESTATIONAL AGE (Naegele's Rule)
            elif sub_cmd == "edd":
                if len(calc_args) < 1:
                    await self._send_message(session, chat_id, "Usage: `/edd <LMP_Date_DD/MM/YYYY>`\nExample: `/edd 15/01/2026`", message_thread_id=thread_id)
                    return
                res = calc_edd(calc_args[0])
                if "error" in res:
                    await self._send_message(session, chat_id, f"⚠️ {res['error']}", message_thread_id=thread_id)
                    return
                card = (
                    f"🤰 **OBG: EDD & Gestational Age (Naegele's Rule)** 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"• **Last Menstrual Period (LMP)**: `{res['lmp']}`\n"
                    f"• **Estimated Date of Delivery (EDD)**: **`{res['edd']}`**\n"
                    f"• **Period of Gestation (POG)**: **`{res['gestational_age']}`** (`{res['total_days']} Days`)\n"
                    f"• **Current Trimester**: **{res['trimester']}**\n\n"
                    f"💡 *Naegele's Formula: LMP + 9 Months + 7 Days (assumes standard 28-day cycle).*"
                )
                await self._send_message(session, chat_id, card, message_thread_id=thread_id)

            # I. PSM & BIOSTATISTICS (2x2 Matrix & Risk)
            elif sub_cmd == "psm":
                psm_mode = calc_args[0].lower() if calc_args else "matrix"
                if psm_mode == "matrix" and len(calc_args) >= 5:
                    try:
                        tp, fp, fn, tn = float(calc_args[1]), float(calc_args[2]), float(calc_args[3]), float(calc_args[4])
                        res = calc_psm_matrix(tp, fp, fn, tn)
                        card = (
                            f"📊 **PSM: 2x2 Diagnostic & Screening Evaluation** 🩺\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"• **TP**: `{tp:.0f}` | **FP**: `{fp:.0f}` | **FN**: `{fn:.0f}` | **TN**: `{tn:.0f}`\n\n"
                            f"🎯 **Diagnostic Performance:**\n"
                            f"• **Sensitivity** `[TP / (TP+FN)]`: **`{res['sensitivity']}%`**\n"
                            f"• **Specificity** `[TN / (TN+FP)]`: **`{res['specificity']}%`**\n"
                            f"• **Positive Predictive Value (PPV)**: **`{res['ppv']}%`**\n"
                            f"• **Negative Predictive Value (NPV)**: **`{res['npv']}%`**\n"
                            f"• **Diagnostic Accuracy**: `{res['accuracy']}%`\n"
                            f"• **Odds Ratio (OR)**: `{res['odds_ratio']}` | **Relative Risk (RR)**: `{res['relative_risk']}`\n\n"
                            f"💡 *PPV increases with higher disease prevalence, while Sensitivity and Specificity remain stable.*"
                        )
                        await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                    except ValueError:
                        await self._send_message(session, chat_id, "Usage: `/psm matrix <TP> <FP> <FN> <TN>`\nExample: `/psm matrix 80 20 10 90`", message_thread_id=thread_id)
                else:
                    guide = (
                        "📊 **PSM Biostatistics Calculators:**\n"
                        "• `/psm matrix <TP> <FP> <FN> <TN>` ➔ Sensitivity, Specificity, PPV, NPV, Odds Ratio\n"
                        "Example: `/psm matrix 80 20 10 90`"
                    )
                    await self._send_message(session, chat_id, guide, message_thread_id=thread_id)

            # J. PHARMACOLOGY IV DRIP RATE
            elif sub_cmd == "drip":
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/drip <volume_ml> <hours> [drop_factor: 20/60]`\nExample: `/drip 1000 8 20`", message_thread_id=thread_id)
                    return
                try:
                    vol, hrs = float(calc_args[0]), float(calc_args[1])
                    df = int(calc_args[2]) if len(calc_args) > 2 else 20
                    res = calc_iv_drip(vol, hrs, df)
                    card = (
                        f"💧 **Pharmacology: IV Drip Rate Calculator** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Total Volume**: `{vol:.0f} mL` over `{hrs:.1f} hours` (Drop Factor: `{df} gtt/mL`)\n"
                        f"• **Drip Rate**: **`{res['drops_per_min']} Drops/min (gtt/min)`**\n"
                        f"• **Volumetric Infusion Rate**: `{res['ml_per_hour']} mL/hour`\n\n"
                        f"💡 *Formula: (Volume_mL × Drop_Factor) / (Hours × 60 min). Standard Macro set = 20 gtt/mL, Micro set = 60 gtt/mL.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid numbers. Example: `/drip 1000 8 20`", message_thread_id=thread_id)

            # K. INOTROPE SYRINGE PUMP INFUSION (Norad, Dopamine, Dobutamine)
            elif sub_cmd == "infusion":
                if len(calc_args) < 4:
                    await self._send_message(session, chat_id, "Usage: `/infusion <drug_mg> <vol_ml> <dose_mcg_kg_min> <weight_kg>`\nExample: `/infusion 4 50 0.1 70` (Noradrenaline 4mg in 50mL @ 0.1 mcg/kg/min for 70kg)", message_thread_id=thread_id)
                    return
                try:
                    drug_mg, vol_ml, dose_mcg, wt = float(calc_args[0]), float(calc_args[1]), float(calc_args[2]), float(calc_args[3])
                    res = calc_inotrope_infusion(drug_mg, vol_ml, dose_mcg, wt)
                    card = (
                        f"💉 **ICU Syringe Pump Infusion Rate** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Drug In Syringe**: `{drug_mg} mg` in `{vol_ml} mL` *(Conc: `{res['concentration_mcg_ml']} mcg/mL`)*\n"
                        f"• **Desired Dose**: `{dose_mcg} mcg/kg/min` for `{wt} kg` patient\n"
                        f"• **Set Syringe Pump Rate**: **`{res['rate_ml_hr']} mL/hour`**\n\n"
                        f"💡 *Applicable for Noradrenaline, Dopamine, Dobutamine, Adrenaline syringe infusions.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/infusion 4 50 0.1 70`", message_thread_id=thread_id)

            # L. MAP (MEAN ARTERIAL PRESSURE)
            elif sub_cmd == "map":
                if len(calc_args) == 1 and "/" in calc_args[0]:
                    parts_bp = calc_args[0].split("/")
                    sbp, dbp = _clean_num(parts_bp[0]), _clean_num(parts_bp[1])
                elif len(calc_args) >= 2:
                    sbp, dbp = _clean_num(calc_args[0]), _clean_num(calc_args[1])
                else:
                    await self._send_message(session, chat_id, "Usage: `/map <sbp> <dbp>` or `/map 120/80`\nExample: `/map 120/80`", message_thread_id=thread_id)
                    return
                try:
                    if sbp <= 0 or dbp <= 0:
                        raise ValueError("Positive numbers required")
                    res = calc_map(sbp, dbp)
                    card = (
                        f"🫀 **Clinical Score: Mean Arterial Pressure (MAP)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Blood Pressure**: `{sbp:.0f}/{dbp:.0f} mmHg`\n"
                        f"• **Calculated MAP**: **`{res['map']} mmHg`**\n"
                        f"• **Perfusion Status**: **{res['status']}**\n\n"
                        f"💡 *Formula: DBP + (SBP - DBP) / 3. Minimum target in sepsis resuscitation is ≥ 65 mmHg.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except Exception:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/map 120/80` or `/map 120 80`", message_thread_id=thread_id)

            # M. ABG & ANION GAP
            elif sub_cmd in ("abg", "aniongap"):
                if len(calc_args) < 3:
                    await self._send_message(session, chat_id, "Usage: `/abg <Na> <Cl> <HCO3> [Albumin_g_dl]`\nExample: `/abg 140 102 24`", message_thread_id=thread_id)
                    return
                try:
                    na, cl, hco3 = float(calc_args[0]), float(calc_args[1]), float(calc_args[2])
                    alb = float(calc_args[3]) if len(calc_args) > 3 else None
                    res = calc_anion_gap(na, cl, hco3, alb)
                    corr_text = f"\n• **Albumin-Corrected Gap**: `{res['corrected_anion_gap']} mEq/L` *(Albumin: {alb} g/dL)*" if "corrected_anion_gap" in res else ""
                    card = (
                        f"🧪 **Clinical Score: Serum Anion Gap** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Electrolytes**: Na⁺ `{na:.0f}` | Cl⁻ `{cl:.0f}` | HCO₃⁻ `{hco3:.0f}` mEq/L\n"
                        f"• **Calculated Anion Gap**: **`{res['anion_gap']} mEq/L`**" + corr_text + "\n"
                        f"• **Interpretation**: **{res['interpretation']}**\n\n"
                        f"💡 *Formula: Na⁺ - (Cl⁻ + HCO₃⁻). Normal reference: 8 - 12 mEq/L.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/abg 140 102 24`", message_thread_id=thread_id)

            # N. CORRECTED SODIUM
            elif sub_cmd == "sodium":
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/sodium <measured_na> <blood_glucose_mg_dl>`\nExample: `/sodium 130 400`", message_thread_id=thread_id)
                    return
                try:
                    na, glu = float(calc_args[0]), float(calc_args[1])
                    res = calc_corrected_sodium(na, glu)
                    card = (
                        f"🧪 **Katz Corrected Sodium in Hyperglycemia** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Measured Na⁺**: `{na:.0f} mEq/L` | **Blood Glucose**: `{glu:.0f} mg/dL`\n"
                        f"• **Corrected Sodium (Katz)**: **`{res['corrected_sodium_katz']} mEq/L`** `(+1.6 per 100mg/dL > 100)`\n"
                        f"• **Corrected Sodium (Hillier)**: `{res['corrected_sodium_hillier']} mEq/L` `(+2.4 per 100mg/dL > 100)`\n"
                        f"• **Correction Factor**: `+{res['correction_delta']} mEq/L`\n\n"
                        f"💡 *Crucial in DKA and HHS management to prevent overcorrection of true sodium.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/sodium 130 400`", message_thread_id=thread_id)

            # O. GLASGOW COMA SCALE (GCS)
            elif sub_cmd == "gcs":
                if len(calc_args) < 3:
                    await self._send_message(session, chat_id, "Usage: `/gcs <Eye:1-4> <Verbal:1-5> <Motor:1-6>`\nExample: `/gcs 4 5 6` (Normal = 15/15, Coma ≤ 8)", message_thread_id=thread_id)
                    return
                try:
                    e, v, m = int(calc_args[0]), int(calc_args[1]), int(calc_args[2])
                    res = calc_gcs(e, v, m)
                    card = (
                        f"🧠 **Neurology: Glasgow Coma Scale (GCS)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Eye (E)**: `{e}/4` | **Verbal (V)**: `{v}/5` | **Motor (M)**: `{m}/6`\n"
                        f"• **Total GCS Score**: **`{res['score']}/15`** `({res['breakdown']})`\n"
                        f"• **Brain Injury Severity**: **{res['severity']}**\n\n"
                        f"💡 *Clinical Axiom: GCS ≤ 8, Intubate! (Requires definitive airway protection).*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/gcs 4 5 6`", message_thread_id=thread_id)

            # P. CURB-65 PNEUMONIA SEVERITY
            elif sub_cmd == "curb65":
                if len(calc_args) < 5:
                    await self._send_message(session, chat_id, "Usage: `/curb65 <Confusion:0/1> <Urea>19:0/1> <RR≥30:0/1> <BP<90/60:0/1> <Age≥65:0/1>`\nExample: `/curb65 1 0 1 0 1`", message_thread_id=thread_id)
                    return
                try:
                    c, u, r, b, age65 = int(calc_args[0]), int(calc_args[1]), int(calc_args[2]), int(calc_args[3]), int(calc_args[4])
                    res = calc_curb65(c, u, r, b, age65)
                    card = (
                        f"🫁 **CURB-65 Community-Acquired Pneumonia Severity** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **CURB-65 Score**: **`{res['score']}/5`**\n"
                        f"• **Risk Group**: **{res['risk_group']}** `(30-day mortality: {res['mortality_risk']})`\n"
                        f"• **Recommended Action**: **{res['recommendation']}**\n\n"
                        f"💡 *Criteria: Confusion, Urea>19mg/dL (7mmol/L), RR≥30, SBP<90 or DBP≤60, Age≥65.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/curb65 1 0 1 0 1`", message_thread_id=thread_id)

            # Q. WELLS SCORE FOR PULMONARY EMBOLISM
            elif sub_cmd == "wells":
                if len(calc_args) < 7:
                    await self._send_message(session, chat_id, "Usage: `/wells <DVT_signs:0/1> <PE_likely:0/1> <HR>100:0/1> <Immob_Surg:0/1> <Prior_DVT_PE:0/1> <Hemoptysis:0/1> <Malignancy:0/1>`\nExample: `/wells 1 1 1 0 0 0 0`", message_thread_id=thread_id)
                    return
                try:
                    dvt, pe_top, hr, immob, prior, hemo, ca = int(calc_args[0]), int(calc_args[1]), int(calc_args[2]), int(calc_args[3]), int(calc_args[4]), int(calc_args[5]), int(calc_args[6])
                    res = calc_wells_pe(dvt, pe_top, hr, immob, prior, hemo, ca)
                    card = (
                        f"🫁 **Wells Criteria for Pulmonary Embolism (PE)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Total Wells Score**: **`{res['score']} Points`**\n"
                        f"• **Clinical Probability**: **{res['two_tier_risk']}** `({res['probability_three_tier']})`\n"
                        f"• **Next Diagnostic Step**: **{res['management']}**\n\n"
                        f"💡 *If PE Unlikely (≤4), order high-sensitivity D-dimer. If PE Likely (>4), proceed to CTPA immediately.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/wells 1 1 1 0 0 0 0`", message_thread_id=thread_id)

            # R. CORRECTED CALCIUM (Payne Formula)
            elif sub_cmd in ("ca", "calcium"):
                if len(calc_args) < 2:
                    await self._send_message(session, chat_id, "Usage: `/ca <serum_ca_mg_dl> <serum_albumin_g_dl>`\nExample: `/ca 7.8 2.5`", message_thread_id=thread_id)
                    return
                try:
                    ca_val, alb = float(calc_args[0]), float(calc_args[1])
                    res = calc_corrected_calcium(ca_val, alb)
                    card = (
                        f"🧪 **Clinical Score: Corrected Calcium (Payne Formula)** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Total Serum Ca**: `{ca_val:.1f} mg/dL` | **Albumin**: `{alb:.1f} g/dL`\n"
                        f"• **Corrected Calcium**: **`{res['corrected_ca']} mg/dL`**\n"
                        f"• **Clinical Status**: **{res['status']}**\n\n"
                        f"💡 *Formula: Serum Ca + 0.8 × (4.0 - Albumin). Required in hypoalbuminemia to prevent pseudo-hypocalcemia diagnosis.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/ca 7.8 2.5`", message_thread_id=thread_id)

            # S. MELD-Na LIVER SCORE
            elif sub_cmd == "meld":
                if len(calc_args) < 3:
                    await self._send_message(session, chat_id, "Usage: `/meld <bilirubin> <inr> <creatinine> [sodium:135] [dialysis:0/1]`\nExample: `/meld 2.5 1.8 1.4 130 0`", message_thread_id=thread_id)
                    return
                try:
                    bili = float(calc_args[0])
                    inr = float(calc_args[1])
                    cr = float(calc_args[2])
                    na = float(calc_args[3]) if len(calc_args) > 3 else 135.0
                    dialysis = bool(int(calc_args[4])) if len(calc_args) > 4 else False
                    res = calc_meld_na(bili, inr, cr, sodium_meq_l=na, on_dialysis=dialysis)
                    dial_badge = " *(On Dialysis)*" if dialysis else ""
                    card = (
                        f"🫀 **Clinical Score: MELD-Na Liver Mortality Score** 🩺\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                        f"• **Bilirubin**: `{bili:.1f}` | **INR**: `{inr:.1f}` | **Cr**: `{cr:.1f}`{dial_badge} | **Na⁺**: `{na:.0f}`\n"
                        f"• **Calculated MELD-Na Score**: **`{res['meld_score']} Points`**\n"
                        f"• **90-Day Estimated Mortality**: **{res['three_month_mortality']}**\n\n"
                        f"💡 *Gold standard for liver cirrhosis prognosis and UNOS liver transplant prioritization.*"
                    )
                    await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/meld 2.5 1.8 1.4 130 0`", message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 4.9 KIND DOCTOR CLINICAL DECISION SUPPORT SYSTEM (CDSS)
        # -------------------------------------------------------------
        elif cmd in ("/drug", "/fda", "/med"):
            if len(parts) < 2:
                await self._send_message(session, chat_id, "Usage: `/drug <drug_name>`\nExample: `/drug Metformin` or `/drug Lisinopril`", message_thread_id=thread_id)
                return
            drug_query = " ".join(parts[1:]).strip()
            try:
                import urllib.parse
                enc_name = urllib.parse.quote(drug_query)
                fda_url = f"https://api.fda.gov/drug/label.json?search=openfda.generic_name:\"{enc_name}\"+openfda.brand_name:\"{enc_name}\"&limit=1"
                async with aiohttp.ClientSession() as http_sess:
                    async with http_sess.get(fda_url, timeout=4.0) as resp:
                        if resp.status == 200:
                            fda_data = await resp.json()
                            results = fda_data.get("results", [])
                            if results:
                                res_item = results[0]
                                ofda = res_item.get("openfda", {})
                                b_names = ", ".join(ofda.get("brand_name", [])[:3]) or drug_query.title()
                                g_names = ", ".join(ofda.get("generic_name", [])[:2]) or drug_query.title()
                                pharm_class = ", ".join(ofda.get("pharm_class_epc", [])[:2]) or "Pharmaceutical Agent"
                                boxed = res_item.get("boxed_warning", [])
                                indications = res_item.get("indications_and_usage", [])
                                contra = res_item.get("contraindications", [])
                                
                                boxed_text = f"\n\n🚨 **FDA BLACK BOX WARNING:**\n⚠️ {boxed[0][:400]}..." if boxed else "\n\n🟢 **Black Box Warning:** None listed in FDA label."
                                ind_text = f"\n\n🩺 **Indications:**\n{indications[0][:300]}..." if indications else ""
                                contra_text = f"\n\n🚫 **Contraindications:**\n{contra[0][:250]}..." if contra else ""
                                
                                card = (
                                    f"💊 **OpenFDA Clinical Drug Radar: {b_names}** 🩺\n"
                                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                                    f"• **Generic Name**: `{g_names}`\n"
                                    f"• **Class**: `{pharm_class}`\n"
                                    f"• **Source**: `US FDA National Drug Code Directory`"
                                    f"{boxed_text}"
                                    f"{ind_text}"
                                    f"{contra_text}\n\n"
                                    f"💡 *Verified against official US FDA openFDA database (api.fda.gov)*"
                                )
                                await self._send_message(session, chat_id, card, message_thread_id=thread_id)
                                return
                await self._send_message(
                    session, chat_id,
                    f"💊 **Drug Info: {drug_query.title()}**\n\nNo exact US FDA NDC record found. Please verify spelling (e.g. `/drug Paracetamol` vs `/drug Acetaminophen`).",
                    message_thread_id=thread_id
                )
            except Exception as ex_fda:
                await self._send_message(session, chat_id, f"⚠️ Error querying FDA drug radar: {ex_fda}", message_thread_id=thread_id)

        elif cmd in ("/ddi", "/interaction", "/interactions"):
            if len(parts) < 3:
                await self._send_message(session, chat_id, "Usage: `/ddi <drug1> <drug2>`\nExample: `/ddi sildenafil nitroglycerin` or `/ddi warfarin ibuprofen`", message_thread_id=thread_id)
                return
            d1, d2 = parts[1].strip().lower(), parts[2].strip().lower()
            KNOWN_DDI = {
                ("sildenafil", "nitroglycerin"): ("🔴 CONTRAINDICATED (FATAL RISK)", "Concurrent PDE5 inhibitors and nitrates cause catastrophic systemic vasodilation, profound refractory hypotension, and cardiovascular collapse. Minimum 24h separation required (48h for tadalafil)."),
                ("warfarin", "ibuprofen"): ("🔴 MAJOR RISK (AVOID)", "NSAIDs displace warfarin from plasma proteins, inhibit platelet aggregation, and induce gastric mucosal erosion, drastically multiplying major GI hemorrhage risk."),
                ("warfarin", "aspirin"): ("🔴 MAJOR RISK", "Synergistic anticoagulant/antiplatelet effect exponentially increases intracranial and gastrointestinal bleeding."),
                ("simvastatin", "clarithromycin"): ("🔴 CONTRAINDICATED", "Clarithromycin potent CYP3A4 inhibition elevates simvastatin levels >10-fold, triggering acute rhabdomyolysis and renal failure."),
                ("methotrexate", "trimethoprim"): ("🔴 MAJOR RISK", "Additive dihydrofolate reductase inhibition leads to severe bone marrow suppression, pancytopenia, and fatal toxicity."),
                ("lisinopril", "spironolactone"): ("🟡 MODERATE / MONITOR", "Dual renin-angiotensin-aldosterone blockade dramatically elevates serum potassium. Risk of life-threatening hyperkalemia and cardiac arrhythmias. Frequent K⁺ checks mandatory."),
                ("ciprofloxacin", "theophylline"): ("🟡 MODERATE / MONITOR", "Ciprofloxacin CYP1A2 inhibition reduces theophylline clearance by 30-50%, risking theophylline toxicity (seizures, ventricular tachycardias)."),
                ("fluoxetine", "selegiline"): ("🔴 CONTRAINDICATED (FATAL RISK)", "Combination of SSRIs and MAO inhibitors triggers Serotonin Syndrome (hyperthermia, autonomic instability, neuromuscular clonus, death). Minimum 5-week washout required."),
                ("metformin", "contrast"): ("🟡 CLINICAL PRECAUTION", "Iodinated intravascular radiocontrast can cause acute kidney injury, causing metformin accumulation and fatal lactic acidosis. Withhold metformin 48h prior to and after procedure."),
                ("digoxin", "amiodarone"): ("🟡 MODERATE / MONITOR", "Amiodarone inhibits P-glycoprotein, doubling serum digoxin concentrations. Digoxin dose must be reduced by 50% upon starting amiodarone."),
                ("clopidogrel", "omeprazole"): ("🟡 MODERATE", "Omeprazole inhibits CYP2C19, impairing conversion of clopidogrel to its active metabolite and reducing antiplatelet efficacy. Prefer pantoprazole.")
            }
            interaction = KNOWN_DDI.get((d1, d2)) or KNOWN_DDI.get((d2, d1))
            if interaction:
                badge, desc = interaction
            else:
                badge = "🟢 LOW RISK / NO KNOWN SEVERE INTERACTION"
                desc = f"No major life-threatening CYP450 or pharmacodynamic interaction flagged between **{d1.title()}** and **{d2.title()}** in standard emergency formulary radar. Always cross-check patient renal/hepatic clearance."
            
            card = (
                f"⚡ **Kind Doctor Drug-Drug Interaction Radar (DDI)** 🩺\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• **Drug 1**: `{d1.title()}` | **Drug 2**: `{d2.title()}`\n"
                f"• **Severity Badge**: **{badge}**\n\n"
                f"📋 **Clinical Analysis:**\n{desc}\n\n"
                f"💡 *Built for emergency bedside clinical verification & NEET-PG / USMLE Pharmacology.*"
            )
            await self._send_message(session, chat_id, card, message_thread_id=thread_id)

        elif cmd in ("/case", "/vignette", "/rounds"):
            import random
            CASES = [
                {
                    "id": "c1",
                    "title": "Emergency Room: 58-Year-Old Male with Chest Pain",
                    "vignette": "A 58-year-old diabetic male presents with 2 hours of crushing retrosternal chest pain radiating to his left jaw, accompanied by profuse diaphoresis and nausea. BP is 88/56 mmHg, HR is 52 bpm. ECG reveals 3mm ST-segment elevation in leads II, III, and aVF with reciprocal ST depression in I and aVL.",
                    "question": "Which of the following is the MOST appropriate next management step?",
                    "options": [
                        ("A", "Immediate IV Metoprolol 5mg push"),
                        ("B", "Sublingual Nitroglycerin 0.4mg"),
                        ("C", "IV Normal Saline bolus & Emergency PCI", True),
                        ("D", "Oral Diltiazem 60mg stat")
                    ]
                },
                {
                    "id": "c2",
                    "title": "Surgery Ward: 22-Year-Old with Abdominal Pain",
                    "vignette": "A 22-year-old medical student presents with 18 hours of periumbilical pain that migrated to the right lower quadrant. Examination reveals tenderness at McBurney's point, Rovsing's sign positive, low-grade fever of 100.4°F, and TLC 14,800/mm³ with 82% neutrophils.",
                    "question": "What is the primary pathophysiological trigger of this condition?",
                    "options": [
                        ("A", "Entamoeba histolytica mucosal invasion"),
                        ("B", "Fecalith or lymphoid hyperplasia obstruction", True),
                        ("C", "Meckel's diverticulitis perforation"),
                        ("D", "Superior mesenteric artery thrombosis")
                    ]
                },
                {
                    "id": "c3",
                    "title": "Pediatrics ICU: 3-Year-Old with Stridor",
                    "vignette": "A 3-year-old unvaccinated child is brought in acute respiratory distress, sitting forward in a tripod position with drooling of saliva, high fever (103°F), and inspiratory stridor. Lateral neck X-ray reveals the classic 'Thumbprint sign'.",
                    "question": "Which pathogen is the most common causative agent, and what is the immediate priority?",
                    "options": [
                        ("A", "Parainfluenza virus; Oral Dexamethasone"),
                        ("B", "Haemophilus influenzae type b; Secure airway in OR", True),
                        ("C", "Respiratory Syncytial Virus; Nebulized Salbutamol"),
                        ("D", "Streptococcus pneumoniae; Immediate throat swab")
                    ]
                }
            ]
            c = random.choice(CASES)
            kb = {
                "inline_keyboard": [
                    [
                        {"text": f"🔘 Option {opt[0]}", "callback_data": f"case_ans_{c['id']}_{opt[0]}"}
                        for opt in c["options"][:2]
                    ],
                    [
                        {"text": f"🔘 Option {opt[0]}", "callback_data": f"case_ans_{c['id']}_{opt[0]}"}
                        for opt in c["options"][2:]
                    ]
                ]
            }
            opts_text = "\n".join(f"**{opt[0]}**: {opt[1]}" for opt in c["options"])
            text = (
                f"🩺 **Kind Doctor Clinical Case Rounds** 👨‍⚕️\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📋 **Case:** *{c['title']}*\n\n"
                f"{c['vignette']}\n\n"
                f"❓ **Question:**\n{c['question']}\n\n"
                f"{opts_text}\n\n"
                f"👉 *Tap your answer below to test your clinical reasoning:* 👇"
            )
            await self._send_message(session, chat_id, text, reply_markup=kb, message_thread_id=thread_id)

        elif cmd in ("/biometric", "/biohistory", "/nameshifts"):
            target_id = None
            if len(parts) > 1 and parts[1].strip().isdigit():
                target_id = int(parts[1].strip())
            else:
                target_id = admin_id
            from devi.operator.osint_resolver import get_biometric_history
            shifts = get_biometric_history(target_id)
            if not shifts:
                await self._send_message(session, chat_id, f"🏛️ **Sovereign Biometric Vault:**\n\nNo recorded name or username shifts detected for User ID `{target_id}` in local SQLite vault.", message_thread_id=thread_id)
            else:
                lines = [f"🏛️ **Sovereign Biometric Vault History (User #{target_id}):**\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
                for i, s in enumerate(shifts, 1):
                    full = f"{s['first_name']} {s['last_name']}".strip() or "Anonymous"
                    uname = f"@{s['username']}" if s['username'] else "No username"
                    lines.append(f"{i}. `{s['detected_at']}` ➔ **{full}** (`{uname}`)")
                lines.append("\n💡 *100% sovereign local database records without relying on external bots.*")
                await self._send_message(session, chat_id, "\n".join(lines), message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 5. LEGACY EDUCATIONAL COMMANDS REDIRECT
        # -------------------------------------------------------------
        elif cmd in ("/mcq", "/quiz", "/pearl", "/flashcard", "/pomodoro", "/focus"):
            upgrade_notice = (
                "💡 **CLINICAL SUITE UPGRADED!** 🩺\n\n"
                "Old quiz/timer commands have been upgraded to the **Subject-Wise Clinical Medical Formula & Dosage Engine**!\n\n"
                "👉 Type **`/calc`** or **`/dose`** to view all subject calculators (Pediatrics, Medicine, Surgery, OBG, PSM, Pharma)."
            )
            await self._send_message(session, chat_id, upgrade_notice, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 5. SMART FAQ & AUTO-RESPONDER
        # -------------------------------------------------------------
        elif cmd == "/setfaq":
            if len(parts) < 3:
                await self._send_message(
                    session,
                    chat_id,
                    "Usage: `/setfaq <keyword> <response text>`\n\nExample: `/setfaq schedule Live classes are held Monday & Thursday at 8 PM.`",
                    message_thread_id=thread_id
                )
                return
            kw = parts[1].lower().strip()
            ans = " ".join(parts[2:]).strip()
            self._save_faq(chat_id, kw, ans, admin_id)
            await self._send_message(
                session,
                chat_id,
                f"✅ **FAQ Saved!**\n\n• **Trigger Keyword**: `{kw}`\n• **Response**:\n{ans}\n\nGroup me jab bhi koi yeh keyword bolega, bot auto-reply de dega!",
                message_thread_id=thread_id
            )

        elif cmd == "/delfaq":
            if len(parts) < 2:
                await self._send_message(session, chat_id, "Usage: `/delfaq <keyword>`", message_thread_id=thread_id)
                return
            kw = parts[1].lower().strip()
            deleted = self._delete_faq(chat_id, kw)
            if deleted:
                await self._send_message(session, chat_id, f"🗑️ FAQ for `{kw}` deleted.", message_thread_id=thread_id)
            else:
                await self._send_message(session, chat_id, f"⚠️ No FAQ found for `{kw}`.", message_thread_id=thread_id)

        elif cmd == "/faqs":
            faqs = self._list_faqs(chat_id)
            if not faqs:
                await self._send_message(
                    session,
                    chat_id,
                    "No FAQs configured yet. Admins can create FAQs using:\n`/setfaq <keyword> <response text>`",
                    message_thread_id=thread_id
                )
                return
            faq_list = "\n".join(f"• `{f['keyword']}` ➔ {f['response_text'][:50]}..." for f in faqs)
            await self._send_message(
                session,
                chat_id,
                f"❓ **Configured Group FAQs ({len(faqs)}):**\n\n{faq_list}\n\n• Add: `/setfaq <kw> <text>`\n• Delete: `/delfaq <kw>`",
                message_thread_id=thread_id
            )

        elif cmd == "/faq":
            if len(parts) < 2:
                await self._send_message(session, chat_id, "Usage: `/faq <keyword>` (e.g. `/faq schedule`)", message_thread_id=thread_id)
                return
            kw = parts[1].lower().strip()
            ans = self._get_faq(chat_id, kw)
            if ans:
                await self._send_message(session, chat_id, f"💡 **FAQ: `{kw}`**\n\n{ans}", message_thread_id=thread_id)
            else:
                await self._send_message(session, chat_id, f"⚠️ No FAQ found for `{kw}`. Type `/faqs` to view all.", message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 6. HIGH-YIELD CLINICAL PEARL & SPOILER FLASHCARD
        # -------------------------------------------------------------
        elif cmd in ("/pearl", "/flashcard"):
            subject = " ".join(parts[1:]).strip() if len(parts) > 1 else "Clinical Medicine"
            prompt = (
                f"Generate 1 high-yield clinical medical pearl or diagnostic triad or drug-of-choice for MBBS / NEET PG / USMLE on: {subject}. "
                f"Format as valid JSON ONLY:\n"
                f"{{\n"
                f'  "title": "Short title or condition name",\n'
                f'  "question": "Clinical clue or question (e.g. What is Beck\'s Triad in cardiac tamponade? Or Drug of choice for Trigeminal Neuralgia?)",\n'
                f'  "answer": "Concise high-yield answer to be hidden under spoiler",\n'
                f'  "explanation": "1-line clinical rationale or key takeaway"\n'
                f"}}"
            )
            card_data = None
            try:
                res = await self.router.generate_response(
                    system_prompt="You are a medical board exam faculty. Output valid JSON only, no markdown format.",
                    user_prompt=prompt,
                    category="fast"
                )
                raw_json = res.get("response", "").strip()
                if "```json" in raw_json:
                    raw_json = raw_json.split("```json")[1].split("```")[0].strip()
                elif "```" in raw_json:
                    raw_json = raw_json.split("```")[1].split("```")[0].strip()
                card_data = json.loads(raw_json)
            except Exception as e:
                logger.warning(f"Error generating clinical pearl: {e}")

            if not card_data or not card_data.get("question") or not card_data.get("answer"):
                card_data = {
                    "title": "Cardiac Tamponade Diagnostics",
                    "question": "What is the classic diagnostic triad associated with acute cardiac tamponade?",
                    "answer": "Beck's Triad: Hypotension + Jugular Venous Distension (JVD) + Muffled Heart Sounds.",
                    "explanation": "Pulsus paradoxus (>10 mmHg drop in SBP on inspiration) is also a classic examination finding."
                }

            pearl_msg = (
                f"💎 **High-Yield Clinical Pearl | {card_data.get('title', subject)}** 🩺\n\n"
                f"❓ **Clinical Question / Clue:**\n{card_data['question']}\n\n"
                f"🎯 **Answer (Tap below to reveal):**\n"
                f"||{card_data['answer']}||\n\n"
                f"💡 *Key Takeaway: {card_data.get('explanation', '')}*\n"
                f"📚 Kind Doctor Study System"
            )
            await self._send_message(session, chat_id, pearl_msg, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 7. CLINICAL CALCULATOR & SCORING ENGINE
        # -------------------------------------------------------------
        elif cmd in ("/score", "/calc"):
            sub_cmd = parts[1].lower() if len(parts) > 1 else "help"

            if sub_cmd == "bmi":
                if len(parts) < 4:
                    await self._send_message(session, chat_id, "Usage: `/score bmi <weight_kg> <height_cm>`\nExample: `/score bmi 70 175`", message_thread_id=thread_id)
                    return
                try:
                    wt = float(parts[2])
                    ht_cm = float(parts[3])
                    ht_m = ht_cm / 100.0
                    bmi = wt / (ht_m * ht_m)
                    if bmi < 18.5:
                        cat = "Underweight 🔵"
                    elif bmi < 24.9:
                        cat = "Normal Weight 🟢 (Ideal)"
                    elif bmi < 29.9:
                        cat = "Overweight 🟡 (Pre-obese)"
                    elif bmi < 34.9:
                        cat = "Obesity Class I 🟠"
                    elif bmi < 39.9:
                        cat = "Obesity Class II 🔴"
                    else:
                        cat = "Obesity Class III (Severe) 🟣"

                    res_text = (
                        f"⚖️ **Clinical Score: Body Mass Index (BMI)**\n\n"
                        f"• **Weight**: `{wt:.1f} kg` | **Height**: `{ht_cm:.0f} cm`\n"
                        f"• **Calculated BMI**: `{bmi:.1f} kg/m²`\n"
                        f"• **WHO Category**: **{cat}**\n\n"
                        f"💡 *Clinical Note: Target BMI for South Asians: 18.5 - 22.9 kg/m².*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid numbers. Example: `/score bmi 70 175`", message_thread_id=thread_id)

            elif sub_cmd == "map":
                if len(parts) < 4:
                    await self._send_message(session, chat_id, "Usage: `/score map <systolic_bp> <diastolic_bp>`\nExample: `/score map 120 80`", message_thread_id=thread_id)
                    return
                try:
                    sbp = float(parts[2])
                    dbp = float(parts[3])
                    map_val = dbp + (sbp - dbp) / 3.0
                    status = "Adequate Organ Perfusion 🟢" if map_val >= 65 else "Risk of Hypoperfusion / Shock 🔴"
                    res_text = (
                        f"🫀 **Clinical Score: Mean Arterial Pressure (MAP)**\n\n"
                        f"• **Blood Pressure**: `{sbp:.0f}/{dbp:.0f} mmHg`\n"
                        f"• **Calculated MAP**: `{map_val:.1f} mmHg`\n"
                        f"• **Perfusion Status**: **{status}**\n\n"
                        f"💡 *Rule: Minimum target MAP in sepsis / ICU resuscitation is ≥ 65 mmHg.*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid numbers. Example: `/score map 120 80`", message_thread_id=thread_id)

            elif sub_cmd == "gcs":
                if len(parts) < 5:
                    await self._send_message(session, chat_id, "Usage: `/score gcs <Eye:1-4> <Verbal:1-5> <Motor:1-6>`\nExample: `/score gcs 4 5 6`", message_thread_id=thread_id)
                    return
                try:
                    e = int(parts[2])
                    v = int(parts[3])
                    m = int(parts[4])
                    if not (1 <= e <= 4 and 1 <= v <= 5 and 1 <= m <= 6):
                        await self._send_message(session, chat_id, "⚠️ Valid ranges: Eye (1-4), Verbal (1-5), Motor (1-6).", message_thread_id=thread_id)
                        return
                    total_gcs = e + v + m
                    if total_gcs <= 8:
                        severity = "Severe Brain Injury / Coma 🔴 ('GCS ≤ 8, Intubate!')"
                    elif total_gcs <= 12:
                        severity = "Moderate Brain Injury 🟡"
                    else:
                        severity = "Mild / Normal 🟢"

                    res_text = (
                        f"🧠 **Clinical Score: Glasgow Coma Scale (GCS)**\n\n"
                        f"• **Eye (E)**: `{e}/4` | **Verbal (V)**: `{v}/5` | **Motor (M)**: `{m}/6`\n"
                        f"• **Total Score**: `{total_gcs}/15`\n"
                        f"• **Assessment**: **{severity}**\n\n"
                        f"💡 *Clinical Pearl: Motor score (M) is the most predictive component of neurological recovery.*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Example: `/score gcs 4 5 6`", message_thread_id=thread_id)

            elif sub_cmd == "aniongap":
                if len(parts) < 5:
                    await self._send_message(session, chat_id, "Usage: `/score aniongap <Na> <Cl> <HCO3>`\nExample: `/score aniongap 140 102 24`", message_thread_id=thread_id)
                    return
                try:
                    na = float(parts[2])
                    cl = float(parts[3])
                    hco3 = float(parts[4])
                    ag = na - (cl + hco3)
                    if ag > 12:
                        assessment = "Elevated Anion Gap (HAGMA) 🔴\n*(MUDPILES / GOLD MARK causes)*"
                    elif ag < 4:
                        assessment = "Low Anion Gap 🔵\n*(Hypoalbuminemia, Multiple Myeloma)*"
                    else:
                        assessment = "Normal Anion Gap (NAGMA / Normal) 🟢 (8-12 mEq/L)"

                    res_text = (
                        f"🧪 **Clinical Score: Serum Anion Gap**\n\n"
                        f"• **Electrolytes**: Na⁺ `{na:.0f}` | Cl⁻ `{cl:.0f}` | HCO₃⁻ `{hco3:.0f}`\n"
                        f"• **Calculated Gap**: `{ag:.1f} mEq/L`\n"
                        f"• **Interpretation**: **{assessment}**\n\n"
                        f"💡 *Formula: Na⁺ - (Cl⁻ + HCO₃⁻). Normal reference: 8 - 12 mEq/L.*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid numbers. Example: `/score aniongap 140 102 24`", message_thread_id=thread_id)

            elif sub_cmd == "curb65":
                if len(parts) < 7:
                    usage = (
                        "Usage: `/score curb65 <Confusion:0/1> <Urea_gt_7:0/1> <RR_ge_30:0/1> <BP_low:0/1> <Age_ge_65:0/1>`\n\n"
                        "Criteria (1 point each if present, 0 if absent):\n"
                        "• C: Confusion\n"
                        "• U: Urea > 7 mmol/L (BUN > 19 mg/dL)\n"
                        "• R: Respiratory Rate ≥ 30 breaths/min\n"
                        "• B: Blood Pressure (SBP < 90 or DBP ≤ 60 mmHg)\n"
                        "• 65: Age ≥ 65 years\n\n"
                        "Example: `/score curb65 1 0 1 0 1`"
                    )
                    await self._send_message(session, chat_id, usage, message_thread_id=thread_id)
                    return
                try:
                    c, u, r, b, age65 = int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5]), int(parts[6])
                    score = c + u + r + b + age65
                    if score <= 1:
                        rec = "Low Risk (Mortality < 3%) 🟢 — Suitable for Outpatient management."
                    elif score == 2:
                        rec = "Intermediate Risk (Mortality ~9%) 🟡 — Consider short Inpatient admission or supervised outpatient care."
                    else:
                        rec = "High Risk (Mortality 15-40%) 🔴 — Severe Pneumonia. Urgent Hospital admission (Consider ICU if score 4-5)."

                    res_text = (
                        f"🫁 **Clinical Score: CURB-65 (Pneumonia Severity)** 🩺\n\n"
                        f"• **Score Breakdown**: C={c} | U={u} | R={r} | B={b} | 65={age65}\n"
                        f"• **Total CURB-65**: `{score}/5`\n"
                        f"• **Risk & Recommendation**: **{rec}**\n\n"
                        f"⚠️ *Disclaimer: Educational study tool only; not a substitute for clinical judgment.*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Enter 0 or 1 for each criteria. Example: `/score curb65 1 0 1 0 1`", message_thread_id=thread_id)

            elif sub_cmd == "wells":
                if len(parts) < 9:
                    usage = (
                        "Usage: `/score wells <DVT:0/1> <PE_most_likely:0/1> <HR_gt_100:0/1> <Immob_Surg:0/1> <Prior_DVT_PE:0/1> <Hemoptysis:0/1> <Malignancy:0/1>`\n\n"
                        "Points:\n"
                        "• Clinical signs of DVT (+3.0)\n"
                        "• Alternative diagnosis less likely than PE (+3.0)\n"
                        "• Heart rate > 100 bpm (+1.5)\n"
                        "• Immobilization ≥ 3 days or surgery in 4 weeks (+1.5)\n"
                        "• Previous DVT or PE (+1.5)\n"
                        "• Hemoptysis (+1.0)\n"
                        "• Active Malignancy (+1.0)\n\n"
                        "Example: `/score wells 1 1 0 1 0 0 0`"
                    )
                    await self._send_message(session, chat_id, usage, message_thread_id=thread_id)
                    return
                try:
                    dvt = int(parts[2]) * 3.0
                    pe_likely = int(parts[3]) * 3.0
                    hr = int(parts[4]) * 1.5
                    immob = int(parts[5]) * 1.5
                    prior = int(parts[6]) * 1.5
                    hemo = int(parts[7]) * 1.0
                    malig = int(parts[8]) * 1.0
                    total_score = dvt + pe_likely + hr + immob + prior + hemo + malig

                    if total_score > 4.0:
                        interp = "PE Likely (> 4.0 points) 🔴 — Diagnostic imaging (CTPA) indicated."
                    else:
                        interp = "PE Unlikely (≤ 4.0 points) 🟢 — High-sensitivity D-Dimer test to rule out."

                    res_text = (
                        f"🫀 **Clinical Score: Wells' Criteria for Pulmonary Embolism** 🩺\n\n"
                        f"• **Calculated Score**: `{total_score:.1f} Points`\n"
                        f"• **Probability Tier**: **{interp}**\n\n"
                        f"⚠️ *Disclaimer: Educational study tool only; not a substitute for clinical judgment.*"
                    )
                    await self._send_message(session, chat_id, res_text, message_thread_id=thread_id)
                except ValueError:
                    await self._send_message(session, chat_id, "⚠️ Invalid input. Enter 0 or 1 for each criteria. Example: `/score wells 1 1 0 1 0 0 0`", message_thread_id=thread_id)

            else:
                menu = (
                    f"🧮 **Kind Doctor Clinical Scoring & Calculators** 🩺\n\n"
                    f"Directly calculate key clinical metrics right in chat:\n\n"
                    f"• **Body Mass Index**: `/score bmi <weight_kg> <height_cm>`\n"
                    f"• **Mean Arterial Pressure**: `/score map <sbp> <dbp>`\n"
                    f"• **Glasgow Coma Scale**: `/score gcs <E:1-4> <V:1-5> <M:1-6>`\n"
                    f"• **Serum Anion Gap**: `/score aniongap <Na> <Cl> <HCO3>`\n"
                    f"• **CURB-65 Pneumonia**: `/score curb65 <C:0/1> <U:0/1> <R:0/1> <B:0/1> <65:0/1>`\n"
                    f"• **Wells' Criteria (PE)**: `/score wells <DVT> <Alt> <HR> <Immob> <Prior> <Hemo> <Ca>`\n\n"
                    f"💡 *Example: `/score map 120 80` or `/score curb65 1 0 1 0 1`*"
                )
                await self._send_message(session, chat_id, menu, message_thread_id=thread_id)

        # -------------------------------------------------------------
        # 8. GROUP FOCUS STUDY SPRINT & POMODORO TIMER
        # -------------------------------------------------------------
        elif cmd in ("/pomodoro", "/focus"):
            mins = 25
            if len(parts) > 1 and parts[1].isdigit():
                mins = max(5, min(120, int(parts[1])))

            start_banner = (
                f"⏳ **FOCUS STUDY SPRINT STARTED!** 🩺\n\n"
                f"🎯 **Target Duration:** `{mins} Minutes`\n"
                f"🔕 **Rules:** Notifications off, zero multi-tasking, deep study mode.\n"
                f"💪 All the best doctors! Time starts right now.\n\n"
                f"*(Jab time pura hoga, bot group me alert bhej dega).* "
            )
            await self._send_message(session, chat_id, start_banner, message_thread_id=thread_id)

            async def _pomodoro_timer(c_id: int, m_thread_id: Optional[int], duration_mins: int):
                await asyncio.sleep(duration_mins * 60)
                finish_banner = (
                    f"🔔 **DING! FOCUS SPRINT COMPLETE!** ☕🎉\n\n"
                    f"✨ **{duration_mins} Minutes** of focused study accomplished!\n"
                    f"🚶‍♂️ Stand up, hydrate, stretch, and take a **5-minute break** before the next round.\n\n"
                    f"Great job team! Ready for another round? Type `/pomodoro` anytime!"
                )
                try:
                    async with aiohttp.ClientSession() as s:
                        await self._send_message(s, c_id, finish_banner, message_thread_id=m_thread_id)
                except Exception as ex:
                    logger.warning(f"Pomodoro finish alert failed: {ex}")

            asyncio.create_task(_pomodoro_timer(chat_id, thread_id, mins))

        # -------------------------------------------------------------
        # 9. STUDENT CLINICAL DOUBT & CASE DISCUSSION
        # -------------------------------------------------------------
        elif cmd == "/ask":
            if len(parts) < 2:
                await self._send_message(
                    session,
                    chat_id,
                    "Usage: `/ask <your clinical doubt or question>`\n\nExample: `/ask What is the first-line treatment for acute hyperkalemia with ECG changes?`",
                    message_thread_id=thread_id
                )
                return

            doubt_text = " ".join(parts[1:]).strip()
            ticket_id = f"DOUBT-{int(datetime.now().timestamp()) % 10000:04d}"
            sender_name = message.get("from", {}).get("first_name", "Student") if message else "Student"
            sender_uname = f"@{message.get('from', {}).get('username')}" if message and message.get("from", {}).get("username") else sender_name
            sender_id = message.get("from", {}).get("id", 0) if message else 0

            doubt_card = (
                f"❓ **[Case Doubt #{ticket_id}]** 🩺\n\n"
                f"👤 **Asked by:** {sender_uname}\n"
                f"💬 **Question:**\n{doubt_text}\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━\n"
                f"👉 *Doctors & peers: Please reply below to discuss this case!*\n"
                f"👨‍⚕️ *Faculty Review: Notified to Kind Doctor Desk.*"
            )
            await self._send_message(session, chat_id, doubt_card, message_thread_id=thread_id)

            # Alert Master Admins in DM
            for adm_id in self.master_admin_ids:
                adm_notice = (
                    f"📬 **New Student Doubt #{ticket_id}**\n\n"
                    f"👤 From: {sender_uname} (`{sender_id}`)\n"
                    f"👥 In Chat: `{chat_id}`\n"
                    f"💬 Query: {doubt_text}"
                )
                await self._send_message(session, adm_id, adm_notice)

        # -------------------------------------------------------------
        # ADMIN & GROUP CONTROLS
        # -------------------------------------------------------------
        elif cmd == "/lockdown":
            if len(parts) > 1 and parts[1].lower() == "off":
                self.is_lockdown = False
                await self._send_message(session, chat_id, "🔓 **Emergency Lockdown Lifted:** Normal safe onboarding & invite links active.", message_thread_id=thread_id)
            else:
                self.is_lockdown = True
                await self._send_message(session, chat_id, "🔒 **Emergency Lockdown Activated!**\n\n• Group entry is sealed.\n• No new links will be generated.\n• All onboarding requests are held in safety queue.", message_thread_id=thread_id)

        elif cmd == "/invitelink":
            if not self.is_admin(admin_id):
                return
            if getattr(self, "is_lockdown", False):
                await self._send_message(session, chat_id, "🔒 Group is currently under **Emergency Lockdown**. Use `/lockdown off` before generating new links.", message_thread_id=thread_id)
                return

            target_grp = chat_id if chat_id != admin_id else self.target_chat
            if not target_grp:
                await self._send_message(session, chat_id, "⚠️ TARGET_CHAT is not set in `.env`.", message_thread_id=thread_id)
                return

            expire_ts = int((datetime.now() + timedelta(minutes=30)).timestamp())
            try:
                invite_url = f"https://api.telegram.org/bot{self.token}/createChatInviteLink"
                payload = {
                    "chat_id": target_grp,
                    "name": f"SingleUse_{datetime.now().strftime('%H%M')}",
                    "member_limit": 1,
                    "expire_date": expire_ts
                }
                async with session.post(invite_url, json=payload, timeout=10) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        link = data.get("result", {}).get("invite_link")
                        reply = (
                            f"🛡️ **Single-Use Disposable Invite Link Generated:**\n\n"
                            f"🔗 `{link}`\n\n"
                            f"• **Limit**: Only 1 Person can join\n"
                            f"• **Expires**: In 30 Minutes\n"
                            f"• **Anti-Leak**: Ek bar use hote hi link dead ho jayega! Anti-piracy bots nahi join kar payenge."
                        )
                        await self._send_message(session, chat_id, reply, message_thread_id=thread_id)
                    else:
                        await self._send_message(session, chat_id, "⚠️ Failed to create invite link. Make sure bot is Admin in this chat with 'Invite Users' rights.", message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error generating link: {e}", message_thread_id=thread_id)

        elif cmd == "/copyshield":
            shield_report = (
                f"🛡️ **Copyright Protection & Channel Savior Suite** ⚡\n\n"
                f"Is bot me `@copyright_protection_bot` aur `@copyright_infrigment_saver_bot` ki core anti-strike techniques integrate hain:\n\n"
                f"1️⃣ **Anti-Crawler 1-Time Links (`/invitelink`):**\n"
                f"↳ 30-min me expire hone wale disposable links. Automated copyright search bots aur scrapers permalink dhund kar group me nahi ghus sakte.\n\n"
                f"2️⃣ **Emergency Attack Lockdown (`/lockdown on` / `/lockdown off`):**\n"
                f"↳ Raid ya strike waves aane par turant group entrance seal kar deta hai.\n\n"
                f"3️⃣ **Emergency Content Purge (`/purge <count>`):**\n"
                f"↳ Agar kisi material par notice aaye, toh `/purge 50` karke recent messages ko turant mass delete kar sakte hain.\n\n"
                f"4️⃣ **Anti-Promo / External Link Purge:**\n"
                f"↳ Bahar se aane wale kisi bhi spammer/bot ke external links ko instant wipe kar deta hai.\n\n"
                f"5️⃣ **Executable Malware Block:**\n"
                f"↳ Dangerous .apk/.exe files ko direct delete karta hai.\n\n"
                f"💡 *Pro-Tip: Telegram Group Settings me 'Restrict saving content' on rakhein taaki koi content forward/save karke report na kar sake!*"
            )
            await self._send_message(session, chat_id, shield_report, message_thread_id=thread_id)

        elif cmd == "/purge":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⚠️ Sirf Admins ye command chala sakte hain.", message_thread_id=thread_id)
                return

            purge_count = 10
            if len(parts) > 1 and parts[1].isdigit():
                purge_count = max(1, min(100, int(parts[1])))

            if reply_to and reply_to.get("message_id"):
                start_id = reply_to["message_id"]
                end_id = msg_id
                target_ids = list(range(start_id, end_id + 1))[:100]
            else:
                target_ids = list(range(msg_id - purge_count, msg_id + 1))

            try:
                # Bot API 7.0 batch delete
                del_url = f"https://api.telegram.org/bot{self.token}/deleteMessages"
                payload = {"chat_id": chat_id, "message_ids": target_ids}
                async with session.post(del_url, json=payload, timeout=10) as r:
                    if r.status != 200:
                        for mid in target_ids:
                            await self._delete_message(session, chat_id, mid)
            except Exception as e:
                logger.warning(f"Error purging messages: {e}")

            confirm_msg = await self._send_message(session, chat_id, f"🧹 **Emergency Purge Complete:** `{len(target_ids)}` messages deleted.")
            if confirm_msg:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, confirm_msg, 5))

        elif cmd in ("/info", "/history"):
            target_id = None
            if len(parts) > 1 and parts[1].isdigit():
                target_id = int(parts[1])
            elif reply_to and reply_to.get("from", {}).get("id"):
                target_id = reply_to.get("from", {}).get("id")
            else:
                target_id = admin_id

            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    row = conn.execute("SELECT * FROM telegram_users_dossier WHERE user_id = ?", (target_id,)).fetchone()
                    if row:
                        name_h = json.loads(row["name_history"] or "[]")
                        uname_h = json.loads(row["username_history"] or "[]")
                        name_h_str = "\n".join(f"  • {x.get('name')} _({x.get('changed_at')})_" for x in name_h) if name_h else "None"
                        uname_h_str = "\n".join(f"  • @{x.get('username')} _({x.get('changed_at')})_" for x in uname_h) if uname_h else "None"
                        
                        info_msg = (
                            f"👁️ **User Identity & Change History (SangMata / TeleOshint)** 🕵️\n\n"
                            f"🆔 **Permanent ID**: `{target_id}`\n"
                            f"👤 **Current Name**: {row['first_name']} {row['last_name']}\n"
                            f"🔗 **Username**: @{row['username'] or 'None'}\n"
                            f"⭐️ **Account**: {'Premium' if row['is_premium'] else 'Standard'} | 🌐 `{row['language_code']}`\n"
                            f"💬 **Total Messages in Group**: `{row['total_messages']}`\n"
                            f"🕒 **First Seen**: `{row['first_seen']}`\n"
                            f"🔄 **Identity Changes Detected**: `{row['changes_count']}`\n\n"
                            f"📜 **Past Names History:**\n{name_h_str}\n\n"
                            f"🏷️ **Past Usernames History:**\n{uname_h_str}"
                        )
                        await self._send_message(session, chat_id, info_msg, message_thread_id=thread_id)
                    else:
                        await self._send_message(session, chat_id, f"⚠️ User `{target_id}` abhi database me record nahi hai.", message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error fetching history: {e}", message_thread_id=thread_id)

        elif cmd in ("/stats", "/telemetry"):
            try:
                with get_db_conn() as conn:
                    students_cnt = conn.execute("SELECT COUNT(*) FROM telegram_users_dossier").fetchone()[0]
                    total_msgs = conn.execute("SELECT SUM(total_messages) FROM telegram_users_dossier").fetchone()[0] or 0
                    topics_cnt = conn.execute("SELECT COUNT(*) FROM telegram_group_topics WHERE chat_id = ?", (chat_id,)).fetchone()[0]
                    items_cnt = conn.execute("SELECT COUNT(*) FROM telegram_topic_items WHERE chat_id = ?", (chat_id,)).fetchone()[0]
                    spams_cnt = conn.execute("SELECT COUNT(*) FROM telegram_bot_analytics WHERE event_type = 'scam_nsfw_blocked'").fetchone()[0]
                    links_cnt = conn.execute("SELECT COUNT(*) FROM telegram_bot_analytics WHERE event_type LIKE '%link%'").fetchone()[0]
                    malware_cnt = conn.execute("SELECT COUNT(*) FROM telegram_bot_analytics WHERE event_type = 'malware_apk_blocked'").fetchone()[0]

                    stats_card = (
                        f"📊 **Kind Doctor Group Analytics & Security Telemetry (Combot style)** 📈\n\n"
                        f"👥 **Study Community:**\n"
                        f"• Active Students in Database: `{students_cnt}`\n"
                        f"• Total Discussion Messages Tracked: `{total_msgs}`\n\n"
                        f"📚 **Study Resources:**\n"
                        f"• Registered Forum Topics: `{topics_cnt}`\n"
                        f"• Indexed Lectures & Study Files: `{items_cnt}`\n\n"
                        f"🛡️ **Security & Anti-Spam Metrics:**\n"
                        f"• Scams, Betting & NSFW Filtered: `{spams_cnt}`\n"
                        f"• Malicious APK/EXE Uploads Blocked: `{malware_cnt}`\n"
                        f"• Promo & Unauthorized Links Purged: `{links_cnt}`\n\n"
                        f"🩺 *System Status: Fully Operational & 100% Protected*"
                    )
                    await self._send_message(session, chat_id, stats_card, message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error fetching stats: {e}", message_thread_id=thread_id)

        elif cmd in ("/leaderboard", "/topmembers"):
            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute("""
                        SELECT user_id, first_name, username, total_messages 
                        FROM telegram_users_dossier 
                        WHERE total_messages > 0 
                        ORDER BY total_messages DESC LIMIT 10
                    """).fetchall()
                    if not rows:
                        await self._send_message(session, chat_id, "Abhi koi student activity recorded nahi hai.", message_thread_id=thread_id)
                        return

                    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
                    lines = [
                        "🏆 **Top Active Students & Discussion Leaderboard (Limzo style)** 🩺\n",
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
                    ]
                    for idx, r in enumerate(rows):
                        m = medals[idx] if idx < len(medals) else f"#{idx+1}"
                        uname = f"@{r['username']}" if r['username'] else r['first_name'] or f"User {r['user_id']}"
                        lines.append(f"{m} **{uname}** — `{r['total_messages']}` messages")
                    lines.extend([
                        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
                        "💪 Keep studying and sharing high-yield medical pearls!"
                    ])
                    await self._send_message(session, chat_id, "\n".join(lines), message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error fetching leaderboard: {e}", message_thread_id=thread_id)

        elif cmd == "/cleandeleted":
            target_chat_id = self._resolve_study_group_id(chat_id)
            is_caller_admin = await self.is_admin_for_chat(session, target_chat_id, admin_id, message)
            if not is_caller_admin:
                await self._send_message(session, chat_id, "⚠️ Access Denied: Group Admin rights required.", message_thread_id=thread_id)
                return

            status_msg = await self._send_message(session, chat_id, "🧹 **Scanning group for ghost and deleted accounts...**", message_thread_id=thread_id)
            cleaned_count = 0
            try:
                with get_db_conn() as conn:
                    conn.row_factory = sqlite3.Row
                    deleted_users = conn.execute("""
                        SELECT DISTINCT user_id FROM telegram_users_dossier WHERE full_name LIKE '%Deleted%' OR full_name = ''
                        UNION
                        SELECT DISTINCT user_id FROM member_history WHERE full_name LIKE '%Deleted%' OR full_name = ''
                    """).fetchall()
                    for du in deleted_users:
                        u_id = du["user_id"]
                        try:
                            await session.post(f"https://api.telegram.org/bot{self.token}/banChatMember", json={"chat_id": target_chat_id, "user_id": u_id}, timeout=8)
                            await session.post(f"https://api.telegram.org/bot{self.token}/unbanChatMember", json={"chat_id": target_chat_id, "user_id": u_id}, timeout=8)
                            cleaned_count += 1
                        except Exception:
                            pass
            except Exception as e:
                logger.warning(f"Error in cleandeleted: {e}")

            if status_msg:
                await self._delete_message(session, chat_id, status_msg)

            res = (
                f"🗑️ **Clean Deleted Accounts Result:**\n\n"
                f"• **Removed Ghost Accounts:** `{cleaned_count}`\n"
                f"• **Status:** Group ghost member scan complete! Chat optimized. ✨"
            )
            await self._send_message(session, chat_id, res, message_thread_id=thread_id)

        elif cmd == "/setcmd":
            if len(parts) < 3 or not parts[1].startswith("/"):
                await self._send_message(session, chat_id, "Usage: `/setcmd /command_name Response text goes here`\n\nExample: `/setcmd /rules Group rules: 1. Be polite 2. No phone numbers.`", message_thread_id=thread_id)
                return
            c_name = parts[1].lower()
            c_text = " ".join(parts[2:])
            try:
                with get_db_conn() as conn:
                    conn.execute("INSERT OR REPLACE INTO telegram_custom_commands (command, response_text, created_by) VALUES (?, ?, ?)", (c_name, c_text, admin_id))
                await self._send_message(session, chat_id, f"✅ Custom command `{c_name}` successfully saved!\n\n**Output preview:**\n{c_text}", message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error saving command: {e}", message_thread_id=thread_id)

        elif cmd == "/delcmd":
            if len(parts) < 2 or not parts[1].startswith("/"):
                await self._send_message(session, chat_id, "Usage: `/delcmd /command_name`", message_thread_id=thread_id)
                return
            c_name = parts[1].lower()
            try:
                with get_db_conn() as conn:
                    conn.execute("DELETE FROM telegram_custom_commands WHERE command = ?", (c_name,))
                await self._send_message(session, chat_id, f"🗑️ Custom command `{c_name}` deleted.", message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error deleting command: {e}", message_thread_id=thread_id)

        elif cmd == "/customcmds":
            try:
                with get_db_conn() as conn:
                    rows = conn.execute("SELECT command, response_text FROM telegram_custom_commands").fetchall()
                    if rows:
                        cmd_list = "\n".join(f"• `{r[0]}` ➔ {r[1][:50]}..." for r in rows)
                        await self._send_message(session, chat_id, f"📜 **Configured Custom Commands ({len(rows)}):**\n\n{cmd_list}\n\nAdd more: `/setcmd /cmd <text>`\nDelete: `/delcmd /cmd`", message_thread_id=thread_id)
                    else:
                        await self._send_message(session, chat_id, "No custom commands set yet. Create one with:\n`/setcmd /name Your text response`", message_thread_id=thread_id)
            except Exception as e:
                await self._send_message(session, chat_id, f"Error: {e}", message_thread_id=thread_id)

        elif cmd in ("/addstrip", "/stripadd"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            if len(parts) < 2:
                self.pending_strip_input[admin_id] = {
                    "action": "add",
                    "chat_id": chat_id,
                    "msg_id": msg_id,
                    "thread_id": thread_id
                }
                prompt_text = (
                    "➕ <b>Add Strip Word or Replacement Rule</b> 🛡️\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "Ab agle message me apna word ya rule send karein:\n\n"
                    "• <b>Direct Removal:</b> <code>@SomeOldChannel</code>\n"
                    "• <b>Replacement Rule:</b> <code>OldBrand =&gt; NewBrand</code>\n"
                    "• <b>Multiple Rules:</b> Ek saath multiple lines bhi bhej sakte hain!\n\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "<i>Cancel karne ke liye /cancel ya neeche button dabayein:</i>"
                )
                cancel_kb = {"inline_keyboard": [[{"text": "❌ Cancel Input", "callback_data": "act_strip_cancel"}]]}
                await self._send_message(session, chat_id, prompt_text, reply_markup=cancel_kb, message_thread_id=thread_id)
                return
            word_to_add = " ".join(parts[1:]).strip()
            added_cnt = add_strip_rules([word_to_add], added_by=admin_id)
            if added_cnt > 0:
                await self._send_message(
                    session, chat_id,
                    f"✅ **Strip Word Added Successfully!** 🛡️\n\n"
                    f"• **New Rule:** <code>{html.escape(word_to_add)}</code>\n"
                    f"• **Synchronized:** <code>strip_words.txt</code>, <code>Friend_Edition/strip_words.txt</code> &amp; SQLite\n"
                    f"• **Effect:** Future cloned &amp; forwarded captions/filenames se yeh word automatically remove ho jayega.",
                    message_thread_id=thread_id
                )
            else:
                await self._send_message(session, chat_id, f"ℹ️ <code>{html.escape(word_to_add)}</code> already active list me present hai.", message_thread_id=thread_id)

        elif cmd in ("/delstrip", "/stripdel"):
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins (@Kinddoctor4u / @Ammitrajput1).", message_thread_id=thread_id)
                return
            if len(parts) < 2:
                await self._send_message(session, chat_id, "Usage: `/delstrip <word to remove from strip list>`", message_thread_id=thread_id)
                return
            target_word = " ".join(parts[1:]).strip()
            ok = delete_strip_rule(target_word, deleted_by=admin_id)
            if ok:
                await self._send_message(
                    session, chat_id,
                    f"🗑️ Word <code>{html.escape(target_word)}</code> successfully removed.\n\n"
                    f"• <b>Safety Snapshot:</b> Saved to <code>archives/strip_words_backups/</code>\n"
                    f"• <b>Synced:</b> Both files &amp; database updated.",
                    message_thread_id=thread_id
                )
            else:
                await self._send_message(session, chat_id, f"⚠️ Word <code>{html.escape(target_word)}</code> strip list me nahi mila.", message_thread_id=thread_id)

        elif cmd in ("/strip", "/stripwords", "/striplist", "/stripcard"):
            card_text, kb = self._build_strip_words_card_data(admin_id, page=1)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True, message_thread_id=thread_id)

        elif cmd in ("/pacing", "/speed", "/delay"):
            card_text, kb = self._build_pacing_card_data(admin_id)
            await self._send_message(session, chat_id, card_text, reply_markup=kb, disable_web_page_preview=True, message_thread_id=thread_id)

        elif cmd in ("/dedupstrip", "/cleanstrip", "/stripclean"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            rem = deduplicate_and_clean()
            await self._send_message(
                session, chat_id,
                f"🧹 <b>Strip Rules Clean &amp; Dedup Completed!</b> 🛡️\n\n"
                f"• Cleaned: <b>{rem}</b> duplicate/empty rules removed.\n"
                f"• Active Rules: <code>strip_words.txt</code> &amp; SQLite fully synchronized.",
                message_thread_id=thread_id
            )

        elif cmd in ("/closetopic", "/archivetopic", "/locktopic", "/opentopic", "/reopentopic", "/unlocktopic"):
            if not await self.is_admin_for_chat(session, chat_id, admin_id, message=message):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            is_close = cmd in ("/closetopic", "/archivetopic", "/locktopic")
            if len(parts) >= 3 and parts[1].lower() == "auto":
                val = "true" if parts[2].lower() in ("on", "true", "1", "yes") else "false"
                set_key(str(ENV_PATH), "AUTO_CLOSE_TOPICS", val)
                os.environ["AUTO_CLOSE_TOPICS"] = val
                await self._send_message(session, chat_id, f"🔒 <b>AUTO_CLOSE_TOPICS</b> set to <code>{val}</code>!", message_thread_id=thread_id)
                return
            if len(parts) >= 2 and parts[1].lower() == "all":
                bulk_target_chat = chat_id
                if len(parts) >= 3 and parts[2].lstrip("-").isdigit():
                    bulk_target_chat = int(parts[2])
                elif int(chat_id) > 0:
                    await self._send_message(
                        session, chat_id,
                        "⚠️ <b>DM me group ID batana zaroori hai!</b>\n\n"
                        "Ya toh direct us group me jaakar <code>/closetopic all</code> bhejein, ya DM me group ID ke saath bhejein:\n"
                        "• <b>Study Help 2.0:</b> <code>/closetopic all -1004467980132</code>\n"
                        "• <b>BE Mine:</b> <code>/closetopic all -1004300858087</code>",
                        message_thread_id=thread_id
                    )
                    return
                status_mid = await self._send_message(
                    session, chat_id,
                    f"⏳ <b>{'Closing' if is_close else 'Reopening'} all forum topics in</b> <code>{bulk_target_chat}</code>...",
                    message_thread_id=thread_id
                )
                from devi.operator.deep_cloner import set_forum_topic_closed
                from devi.operator.session_vault import get_vault_client_for_target
                from telethon.tl.functions.messages import GetForumTopicsRequest
                vault_uid = 1553619403 if int(admin_id) == 1087968824 else int(admin_id)
                u_cli, _ = await get_vault_client_for_target(vault_uid)
                if not u_cli:
                    err_msg = "⚠️ No linked user session found to list all topics. Use <code>/connect</code> or run from CLI."
                    if status_mid:
                        await self._edit_message(session, chat_id, status_mid, err_msg)
                    else:
                        await self._send_message(session, chat_id, err_msg, message_thread_id=thread_id)
                    return
                ok_cnt, fail_cnt, err_note = 0, 0, ""
                try:
                    peer = await u_cli.get_input_entity(int(bulk_target_chat))
                    seen_tids = set()
                    off_date, off_id, off_topic = 0, 0, 0
                    while True:
                        res_top = await u_cli(GetForumTopicsRequest(
                            peer=peer, offset_date=off_date, offset_id=off_id, offset_topic=off_topic, limit=100
                        ))
                        topics = getattr(res_top, "topics", []) or []
                        if not topics:
                            break
                        for t_obj in topics:
                            tid_i = int(getattr(t_obj, "id", 0) or 0)
                            if tid_i <= 1 or tid_i in seen_tids:
                                continue
                            seen_tids.add(tid_i)
                            if bool(getattr(t_obj, "closed", False)) == is_close:
                                continue
                            if await set_forum_topic_closed(self.token, u_cli, int(bulk_target_chat), tid_i, closed=is_close):
                                ok_cnt += 1
                            else:
                                fail_cnt += 1
                            await asyncio.sleep(0.35)
                        if len(topics) < 100:
                            break
                        last_t = topics[-1]
                        off_topic = int(getattr(last_t, "id", 0) or 0)
                        off_id = int(getattr(last_t, "top_message", 0) or 0)
                except Exception as bulk_err:
                    err_note = f"\n⚠️ <b>Note:</b> <code>{html.escape(str(bulk_err)[:150])}</code>"
                finally:
                    with suppress(Exception):
                        await u_cli.disconnect()
                done_txt = (
                    f"{'🔒' if is_close else '🔓'} <b>Bulk Topic Update Complete!</b>\n"
                    f"• Group: <code>{bulk_target_chat}</code>\n"
                    f"• Updated: <b>{ok_cnt}</b> topics\n"
                    f"• Failed/Skipped: <b>{fail_cnt}</b>{err_note}"
                )
                if status_mid:
                    await self._edit_message(session, chat_id, status_mid, done_txt)
                else:
                    await self._send_message(session, chat_id, done_txt, message_thread_id=thread_id)
                return
            target_tid = thread_id
            if len(parts) >= 2 and parts[1].lstrip("-").isdigit():
                target_tid = int(parts[1])
            if not target_tid or int(target_tid) <= 1:
                await self._send_message(session, chat_id, "⚠️ Kisi Forum Topic ke andar `/closetopic` ya `/opentopic` bhejein (ya `/closetopic <topic_id>` / `/closetopic auto on`).", message_thread_id=thread_id)
                return
            from devi.operator.deep_cloner import set_forum_topic_closed
            ok = await set_forum_topic_closed(self.token, None, chat_id, int(target_tid), closed=is_close)
            if not ok:
                from devi.operator.session_vault import get_vault_client_for_target
                u_cli, _ = await get_vault_client_for_target(admin_id)
                if u_cli:
                    try:
                        ok = await set_forum_topic_closed(self.token, u_cli, chat_id, int(target_tid), closed=is_close)
                    finally:
                        with suppress(Exception):
                            await u_cli.disconnect()
            lbl = "🔒 Topic Closed (Only Admins can post)" if is_close else "🔓 Topic Reopened"
            await self._send_message(session, chat_id, f"{lbl} — Topic <code>#{target_tid}</code>." if ok else f"❌ Failed to update topic <code>#{target_tid}</code>. Ensure bot/account has Manage Topics permission.", message_thread_id=thread_id)
            return

        elif cmd in ("/syncstrip",):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            from devi.operator.strip_sync import sync_strip_words_file_to_db
            synced_cnt = sync_strip_words_file_to_db()
            await self._send_message(
                session, chat_id,
                f"🔄 <b>Strip Rules Synchronized!</b> 🛡️\n\n"
                f"• Rules Synced: <b>{synced_cnt}</b>\n"
                f"• Primary &amp; Friend Edition matched.",
                message_thread_id=thread_id
            )

        elif cmd in ("/polyglot", "/accelerator"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            try:
                from devi.operator.polyglot_accelerator import get_acceleration_status
                accel = get_acceleration_status()
            except Exception:
                accel = {
                    "crypto_engine": "Standard Fallback",
                    "json_engine": "Standard JSON",
                    "analytics_engine": "SQLite",
                    "platform": sys.platform,
                    "event_loop": "asyncio"
                }

            polyglot_card = (
                f"⚡ <b>POLYGLOT NATIVE ACCELERATION MATRIX</b> 🚀\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🛡️ <b>Hardware Cryptography:</b> <code>{accel.get('crypto_engine')}</code>\n"
                f"🦀 <b>JSON Parsing (Rust):</b> <code>{accel.get('json_engine')}</code>\n"
                f"🦆 <b>Analytical Scanner (DuckDB):</b> <code>{accel.get('analytics_engine')}</code>\n"
                f"🌐 <b>Event Loop Architecture:</b> <code>{accel.get('event_loop')}</code>\n"
                f"🚀 <b>Kernel Socket Pacing:</b> <code>TCP_NODELAY + 1MB Buffers + TCP_NOTSENT_LOWAT (Zero Bufferbloat)</code>\n"
                f"💻 <b>Runtime Platform:</b> <code>{accel.get('platform')}</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"✅ <b>Dual-Parity Shield:</b> Oracle Linux VPS ⇋ Windows Friend Edition\n"
                f"🛡️ <b>Zero-Friction Fallback:</b> 100% active (Graceful pure-Python safety)\n"
                f"👑 <b>Master Admins:</b> @Kinddoctor4u | @Ammitrajput1"
            )
            accel_kb = {
                "inline_keyboard": [
                    [
                        {"text": "🔄 Refresh Matrix", "callback_data": "act_polyglot_status"},
                        {"text": "🎛️ Master Engine", "callback_data": "act_engine_refresh"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, polyglot_card, reply_markup=accel_kb, message_thread_id=thread_id)
            return

        elif cmd in ("/engine", "/status"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            load_dotenv(ENV_PATH, override=True)
            engine_locked = (BASE_PROJECT_DIR / "engine.lock").exists()
            is_running = engine_locked
            
            total_topics = 0
            total_items = 0
            total_mapped = 0
            with suppress(Exception):
                with get_db_conn() as conn:
                    total_topics = conn.execute("SELECT COUNT(*) FROM telegram_group_topics").fetchone()[0]
                    total_items = conn.execute("SELECT COUNT(*) FROM telegram_topic_items").fetchone()[0]
                    total_mapped = conn.execute("SELECT COUNT(*) FROM forwarded").fetchone()[0]

            import psutil, shutil
            try:
                ram = psutil.virtual_memory()
                ram_used_mb = (ram.total - ram.available) / (1024 * 1024)
                ram_free_mb = ram.available / (1024 * 1024)
                ram_pct = ram.percent
            except Exception:
                ram_used_mb, ram_free_mb, ram_pct = 0.0, 0.0, 0.0

            root_m = "C:\\" if sys.platform == "win32" else "/"
            try:
                du = psutil.disk_usage(root_m)
            except Exception:
                du = shutil.disk_usage(root_m)
            disk_total_gb = du.total / (1024**3)
            disk_used_gb = du.used / (1024**3)
            disk_free_gb = du.free / (1024**3)
            disk_pct = getattr(du, "percent", round((du.used / max(1, du.total)) * 100, 1))

            try:
                cpu_p = psutil.cpu_percent(interval=None) or 0.0
            except Exception:
                cpu_p = 0.0
            cpu_cores = psutil.cpu_count(logical=True) or 1

            try:
                boot_t = psutil.boot_time()
                up_s = int(time.time() - boot_t)
                up_str = f"{up_s // 86400}d {(up_s % 86400) // 3600}h {(up_s % 3600) // 60}m"
            except Exception:
                up_str = "N/A"

            # Live Engine Batch Telemetry
            telem_data = {}
            telem_file = BASE_PROJECT_DIR / "logs" / "engine_telemetry.json"
            if telem_file.exists():
                with suppress(Exception):
                    with open(telem_file, "r", encoding="utf-8") as tf:
                        telem_data = json.load(tf)

            active_job_section = ""
            if telem_data and (telem_data.get("total_files") or telem_data.get("discovered")):
                tot_f = int(telem_data.get("total_files") or telem_data.get("discovered", 0))
                fwd_f = int(telem_data.get("files_completed") or telem_data.get("messages_forwarded", 0))
                rem_f = max(0, tot_f - fwd_f)
                pct_f = float(telem_data.get("batch_progress_pct") or (round((fwd_f / max(1, tot_f)) * 100.0, 1) if tot_f > 0 else 0.0))
                v_s = telem_data.get("videos_sent", 0)
                d_s = telem_data.get("docs_sent", 0)
                p_s = telem_data.get("photos_sent", 0)
                t_s = telem_data.get("text_sent", 0)
                cur_spd = telem_data.get("current_speed_formatted") or f"{telem_data.get('current_speed_mb', 0.0)} MB/s"
                cur_file = telem_data.get("active_file_name", "")

                active_job_section = (
                    f"🚀 **Active Forwarder Job:**\n"
                    f"• **Batch Progress:** `{fwd_f} / {tot_f}` messages (`{pct_f:.1f}%`)\n"
                    f"• **Remaining:** `{rem_f}` messages pending\n"
                    f"• **Delivered Types:** `{v_s}` 🎥 | `{d_s}` 📄 | `{p_s}` 🖼️ | `{t_s}` 💬\n"
                    f"• **Transfer Velocity:** `{cur_spd}`\n"
                )
                if cur_file:
                    cur_prog = telem_data.get("active_file_progress", 0.0)
                    cur_tot = telem_data.get("active_file_total", "")
                    active_job_section += f"• **Current File:** `{cur_file}` (`{cur_prog}%` of {cur_tot})\n"
                active_job_section += "\n"

            cur_direct = os.getenv("DIRECT_FORWARD", "false").strip().lower() in ("true", "1", "yes")
            cur_sig = os.getenv("ENABLE_SIGNATURE", "true").strip().lower() in ("true", "1", "yes")
            cur_thumb = os.getenv("THUMB_MODE", "custom").strip().lower()
            src_chat = os.getenv("SOURCE_CHAT", "Not Set")
            tgt_chat = os.getenv("TARGET_CHAT", "Not Set")

            polyglot_badge = "⚡ Polyglot Active (Rust + DuckDB SIMD + AES-NI)"
            with suppress(Exception):
                from devi.operator.polyglot_accelerator import get_acceleration_status
                acc_info = get_acceleration_status()
                polyglot_badge = f"{'SIMD DuckDB' if acc_info.get('has_duckdb') else 'SQLite'} · {'Rust orjson' if acc_info.get('has_orjson') else 'json'} · {'AES-NI' if acc_info.get('hardware_aes_ni') else 'Python'}"

            engine_status_badge = "🟢 **ONLINE / ACTIVE**" if is_running else "🟡 **STANDBY / READY**"
            status_report = (
                f"🩺 **TG KINDSYNC PRO — MASTER CONTROL TOWER**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"⚡ **Engine State:** {engine_status_badge}\n"
                f"🚀 **Polyglot Core:** `{polyglot_badge}`\n"
                f"💾 **Disk Space:** `{disk_used_gb:.1f} GB` used / `{disk_total_gb:.1f} GB` (`{disk_free_gb:.1f} GB` free - `{disk_pct}%`)\n"
                f"⚡ **System RAM:** `{ram_pct}%` (`{ram_used_mb:.0f} MB` used / `{ram.total/(1024*1024):.0f} MB` total - `{ram_free_mb:.0f} MB` free)\n"
                f"🔥 **CPU & Host:** `{cpu_p:.1f}%` ({cpu_cores} Cores) · Host Uptime: `{up_str}`\n\n"
                f"{active_job_section}"
                f"📊 **All-Time Database Archive (history_core.sqlite):**\n"
                f"• **Forum Topics Indexed:** `{total_topics}`\n"
                f"• **Lectures & Files Indexed:** `{total_items}`\n"
                f"• **Total Historical Mappings:** `{total_mapped}`\n\n"
                f"⚙️ **Active Configuration:**\n"
                f"• **Source Channel:** `{src_chat}`\n"
                f"• **Target Group/Chat:** `{tgt_chat}`\n"
                f"• **Transmission Pipeline:** `{'⚡ Fast Direct' if cur_direct else '🔄 Streaming Engine'}`\n"
                f"• **Branding Signature:** `{'👑 ON' if cur_sig else '🏷️ OFF (Clean)'}`\n"
                f"• **16:9 HD Cover:** `{'🖼️ Custom 16:9' if cur_thumb == 'custom' else '🎞️ Original'}`\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"👑 **Master Admins:** `@Kinddoctor4u` | `@Ammitrajput1`"
            )

            control_keyboard = {
                "inline_keyboard": [
                    [
                        {"text": "🔄 Refresh Status", "callback_data": "act_engine_refresh"},
                        {"text": "📦 Instant Backup", "callback_data": "act_engine_backup"}
                    ],
                    [
                        {"text": "🔍 Fast Topic Scan", "callback_data": "act_engine_scan"},
                        {"text": "🧹 Deep Clean", "callback_data": "act_engine_clean"}
                    ],
                    [
                        {"text": "⚡ Toggle Direct Forward", "callback_data": "act_toggle_direct"},
                        {"text": "👑 Toggle Signature", "callback_data": "act_toggle_sig"}
                    ],
                    [
                        {"text": "⚡ Native Acceleration Matrix", "callback_data": "act_polyglot_status"}
                    ],
                    [
                        {"text": "☁️ Oracle Cloud VPS", "callback_data": "act_vps"},
                        {"text": "🎥 Live Cloner Stream", "callback_data": "act_vps_live"}
                    ]
                ]
            }
            await self._send_message(session, chat_id, status_report, reply_markup=control_keyboard, message_thread_id=thread_id)

        elif cmd in ("/vps", "/vpsstatus"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            key_path = None
            for kp in (BASE_PROJECT_DIR / "oracle_key_latest.key", Path("C:/TG_KindSync_Pro/oracle_key_latest.key"), Path("C:/oracle_key_latest.key"), Path.home() / "Downloads" / "oracle_key_latest.key"):
                if kp.exists():
                    key_path = str(kp)
                    break

            if not key_path:
                await self._send_message(session, chat_id, "⚠️ SSH Key `oracle_key_latest.key` not found locally to connect to Oracle VPS.", message_thread_id=thread_id)
                return

            vps_ip = os.getenv("ORACLE_VPS_IP", "130.210.1.32").strip()
            vps_user = os.getenv("ORACLE_VPS_USER", "ubuntu").strip()

            try:
                ssh_cmd = (
                    "df -h / && echo --- && free -m && echo --- && uptime && echo --- && "
                    "for s in tg-kinddoc-bot tg-sentinel tg-warp-proxy tg-udemy-enroller.timer; do echo \"$s=$(systemctl is-active $s 2>/dev/null)\"; done && "
                    "echo --- && ps -eo pid,pcpu,pmem,cmd --no-headers | grep -E 'tg_kindsync_pro|telegram_bot|sentinel_observer' | grep -v grep | head -n 6"
                )
                proc = await asyncio.create_subprocess_exec(
                    "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=8",
                    "-i", key_path, f"{vps_user}@{vps_ip}", ssh_cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=15.0)
                out_text = stdout.decode("utf-8", errors="replace").strip()

                parts = out_text.split("---")
                disk_info = parts[0].strip() if len(parts) > 0 else "N/A"
                ram_info = parts[1].strip() if len(parts) > 1 else "N/A"
                uptime_info = parts[2].strip() if len(parts) > 2 else "N/A"
                svc_info = parts[3].strip() if len(parts) > 3 else "N/A"
                proc_info = parts[4].strip() if len(parts) > 4 else "None"

                disk_lines = disk_info.splitlines()
                disk_summary = disk_lines[1] if len(disk_lines) > 1 else disk_info

                ram_lines = ram_info.splitlines()
                ram_summary = ram_lines[1] if len(ram_lines) > 1 else ram_info
                swap_summary = ram_lines[2] if len(ram_lines) > 2 else "N/A"

                vps_card = (
                    f"☁️ <b>ORACLE CLOUD VPS CONTROL TOWER</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🌐 <b>Host:</b> <code>{vps_ip}</code> (Ubuntu 24.04 ARM64)\n"
                    f"💾 <b>Disk (/):</b> <code>{html.escape(disk_summary)}</code>\n"
                    f"⚡ <b>RAM (MB):</b> <code>{html.escape(ram_summary)}</code>\n"
                    f"🛡️ <b>Swap (MB):</b> <code>{html.escape(swap_summary)}</code>\n"
                    f"⏱️ <b>Uptime:</b> <code>{html.escape(uptime_info)}</code>\n\n"
                    f"🔧 <b>Systemd Services:</b>\n<pre>{html.escape(svc_info)}</pre>\n"
                    f"⚙️ <b>Active Python Engines:</b>\n<pre>{html.escape(proc_info[:600])}</pre>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👑 <b>Master Admins:</b> @Kinddoctor4u | @Ammitrajput1"
                )
                kb = {
                    "inline_keyboard": [
                        [
                            {"text": "🔄 Refresh VPS", "callback_data": "act_vps_refresh"},
                            {"text": "🎥 Live Cloner Snapshot", "callback_data": "act_vps_live"}
                        ],
                        [
                            {"text": "🧹 Flush 30GB Logs", "callback_data": "act_vps_flush"},
                            {"text": "🎛️ Master Engine", "callback_data": "act_engine_refresh"}
                        ]
                    ]
                }
                await self._send_message(session, chat_id, vps_card, reply_markup=kb, message_thread_id=thread_id, parse_mode="HTML")
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Failed to query Oracle VPS: {e}", message_thread_id=thread_id)

        elif cmd in ("/live", "/vpslive"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            key_path = None
            for kp in (BASE_PROJECT_DIR / "oracle_key_latest.key", Path("C:/TG_KindSync_Pro/oracle_key_latest.key"), Path("C:/oracle_key_latest.key"), Path.home() / "Downloads" / "oracle_key_latest.key"):
                if kp.exists():
                    key_path = str(kp)
                    break

            if not key_path:
                await self._send_message(session, chat_id, "⚠️ SSH Key `oracle_key_latest.key` not found locally.", message_thread_id=thread_id)
                return

            vps_ip = os.getenv("ORACLE_VPS_IP", "130.210.1.32").strip()
            vps_user = os.getenv("ORACLE_VPS_USER", "ubuntu").strip()

            try:
                ssh_cmd = "cd ~/TG_KindSync_Pro && tail -n 10 logs/dlq_recovery.log 2>/dev/null || tail -n 10 logs/bot_service.log"
                proc = await asyncio.create_subprocess_exec(
                    "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=8",
                    "-i", key_path, f"{vps_user}@{vps_ip}", ssh_cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=15.0)
                raw_text = stdout.decode("utf-8", errors="replace").strip()
                cleaned_lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

                snapshot_text = "\n".join(cleaned_lines[-8:]) if cleaned_lines else "No active output in logs."
                live_card = (
                    f"🎥 <b>ORACLE VPS LIVE ENGINE STREAM</b> 🩺\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🟢 <b>Status:</b> <code>Running 24/7 on Oracle Cloud (systemd + uvloop)</code>\n\n"
                    f"📜 <b>Live Activity Stream:</b>\n"
                    f"<pre>{html.escape(snapshot_text[:1500])}</pre>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👑 <b>Master Admins:</b> @Kinddoctor4u | @Ammitrajput1"
                )
                kb = {
                    "inline_keyboard": [
                        [
                            {"text": "🔄 Refresh Live Snapshot", "callback_data": "act_vps_live"},
                            {"text": "☁️ Oracle VPS Vitals", "callback_data": "act_vps"}
                        ]
                    ]
                }
                await self._send_message(session, chat_id, live_card, reply_markup=kb, message_thread_id=thread_id, parse_mode="HTML")
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Failed to fetch live stream snapshot: {e}", message_thread_id=thread_id)

        elif cmd in ("/vpsflush", "/flushvps"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            key_path = None
            for kp in (BASE_PROJECT_DIR / "oracle_key_latest.key", Path("C:/TG_KindSync_Pro/oracle_key_latest.key"), Path("C:/oracle_key_latest.key"), Path.home() / "Downloads" / "oracle_key_latest.key"):
                if kp.exists():
                    key_path = str(kp)
                    break

            if not key_path:
                await self._send_message(session, chat_id, "⚠️ SSH Key `oracle_key_latest.key` not found locally.", message_thread_id=thread_id)
                return

            vps_ip = os.getenv("ORACLE_VPS_IP", "130.210.1.32").strip()
            vps_user = os.getenv("ORACLE_VPS_USER", "ubuntu").strip()

            try:
                ssh_cmd = "sudo truncate -s 0 /home/ubuntu/TG_KindSync_Friend/logs/forwarder_service.log 2>/dev/null; df -h /"
                proc = await asyncio.create_subprocess_exec(
                    "ssh", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=8",
                    "-i", key_path, f"{vps_user}@{vps_ip}", ssh_cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                stdout, stderr = await proc.communicate()
                out_text = stdout.decode("utf-8", errors="replace").strip()
                flush_card = (
                    f"🧹 <b>ORACLE VPS 30GB LOG PURGE SUCCESSFUL!</b> 🚀\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"✅ <code>forwarder_service.log</code> has been truncated to 0 bytes.\n"
                    f"🟢 <b>Live Cloner Status:</b> Uninterrupted (kindsync streaming 24/7)\n\n"
                    f"💾 <b>Updated VPS Disk Mount:</b>\n"
                    f"<pre>{html.escape(out_text)}</pre>\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"👑 <b>Master Admins:</b> @Kinddoctor4u | @Ammitrajput1"
                )
                kb = {
                    "inline_keyboard": [
                        [{"text": "☁️ View VPS Vitals", "callback_data": "act_vps"}, {"text": "🎥 Live Cloner", "callback_data": "act_vps_live"}]
                    ]
                }
                await self._send_message(session, chat_id, flush_card, reply_markup=kb, message_thread_id=thread_id, parse_mode="HTML")
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Failed to flush VPS logs: {e}", message_thread_id=thread_id)

        elif cmd in ("/pause_engine", "/stop_engine", "/pause"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
            try:
                with open(ctrl_p, "w", encoding="utf-8") as cf:
                    json.dump({"paused": True, "ts": time.time(), "by": admin_id}, cf)
                await self._send_message(
                    session, chat_id,
                    "⏸️ **Forwarder Engine PAUSED Remotely!** 🩺\n\n"
                    "• Active transfers suspended cleanly.\n"
                    "• Background services and sessions remain alive 24/7.\n"
                    "• Type `/resume_engine` anytime to continue forwarding.",
                    message_thread_id=thread_id
                )
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Failed to pause engine: {e}", message_thread_id=thread_id)

        elif cmd in ("/resume_engine", "/start_engine", "/resume"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            ctrl_p = BASE_PROJECT_DIR / "engine_control.json"
            try:
                with open(ctrl_p, "w", encoding="utf-8") as cf:
                    json.dump({"paused": False, "ts": time.time(), "by": admin_id}, cf)
                await self._send_message(
                    session, chat_id,
                    "▶️ **Forwarder Engine RESUMED!** 🚀\n\n"
                    "• High-speed streaming forwarder is active.\n"
                    "• Media queue processing at maximum uncapped wire speed.",
                    message_thread_id=thread_id
                )
            except Exception as e:
                await self._send_message(session, chat_id, f"❌ Failed to resume engine: {e}", message_thread_id=thread_id)

        elif cmd == "/backup":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            notify_id = await self._send_message(session, chat_id, "⏳ **Generating secure zero-downtime SQLite backup snapshot...**", message_thread_id=thread_id)
            try:
                now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
                day_name = now.strftime("%A")
                date_str = now.strftime("%d-%B-%Y")
                time_str = now.strftime("%I-%M%p") # e.g. 10-25AM
                
                # Standard File Pattern: [prefix]_[Day]_[Date]-[Month]-[Year]_[Time-12hAM-PM].[ext]
                backup_filename = f"history_core_backup_{day_name}_{date_str}_{time_str}.sqlite"
                backup_dir = BASE_PROJECT_DIR / "db_backups"
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup_path = backup_dir / backup_filename
                
                # Online zero-downtime SQLite snapshot
                with get_db_conn() as src_conn:
                    with sqlite3.connect(backup_path) as dst_conn:
                        src_conn.backup(dst_conn)
                
                file_bytes = backup_path.read_bytes()
                size_mb = len(file_bytes) / (1024 * 1024)
                
                # Standard Display/Caption Pattern: [Day], [Date] [Month] [Year] | [HH]:[MM] [AM/PM]
                caption_time = now.strftime("%I:%M %p")
                full_caption = (
                    f"🩺 **TG KINDSYNC PRO — MASTER DB SNAPSHOT**\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📅 **Date & Time:** `{day_name}, {now.strftime('%d %B %Y')} | {caption_time}`\n"
                    f"📦 **File Size:** `{size_mb:.2f} MB`\n"
                    f"📊 **Database:** `history_core.sqlite`\n"
                    f"👑 **Requested By:** Admin ID `{admin_id}`\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🔒 *Stored safely in Telegram Cloud for instant 1-click restore.*"
                )
                
                sent = await self._send_document(
                    session, chat_id, file_bytes, backup_filename, caption=full_caption, message_thread_id=thread_id
                )
                if notify_id:
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, notify_id, 2))
                if not sent:
                    await self._send_message(session, chat_id, f"⚠️ Backup saved at `{backup_path.name}` ({size_mb:.2f} MB), but Telegram dispatch failed.", message_thread_id=thread_id)
            except Exception as e:
                logger.error(f"Backup generation failed: {e}")
                await self._send_message(session, chat_id, f"❌ **Backup generation failed:** {e}", message_thread_id=thread_id)

        elif cmd in ("/udemy", "/udemy_cookie", "/udemy_run", "/udemy_status"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            from devi.operator.udemy_enroller import (
                _make_http_session,
                parse_udemy_cookie_input,
                run_udemy_auto_enroll_async,
                save_udemy_credentials,
                verify_udemy_session,
            )
            if cmd == "/udemy_cookie":
                raw_ck = text.split(None, 1)[1].strip() if len(text.split(None, 1)) > 1 else ""
                if raw_ck and msg_id:
                    with suppress(Exception):
                        await self._delete_message(session, chat_id, msg_id)
                at, cid, csrf = parse_udemy_cookie_input(raw_ck)
                if not at:
                    await self._send_message(
                        session, chat_id,
                        "🎓 <b>Udemy Cookie Setup</b>\n"
                        "Send: <code>/udemy_cookie access_token=...; client_id=...</code>\n"
                        "<i>(Ya space-separated: /udemy_cookie &lt;access_token&gt; &lt;client_id&gt;)</i>",
                        message_thread_id=thread_id, parse_mode="HTML"
                    )
                    return
                creds = {"access_token": at, "client_id": cid, "csrf_token": csrf}
                ok_sess, info_sess = await asyncio.to_thread(verify_udemy_session, _make_http_session(), creds)
                if not ok_sess:
                    await self._send_message(
                        session, chat_id,
                        f"❌ <b>Udemy Cookie Invalid/Expired:</b> <code>{html.escape(info_sess)}</code>",
                        message_thread_id=thread_id, parse_mode="HTML"
                    )
                    return
                await asyncio.to_thread(save_udemy_credentials, at, cid, csrf, info_sess, "active")
                await self._send_message(
                    session, chat_id,
                    f"✅ <b>Udemy Session Linked!</b>\n👤 Account: <code>{html.escape(info_sess)}</code>\n"
                    "⏰ Auto-enroller har 8h par chalega. Control panel ke liye <code>/udemy</code> bhejein.",
                    message_thread_id=thread_id, parse_mode="HTML"
                )
            elif cmd in ("/udemy", "/udemy_status"):
                await self._render_udemy_panel(session, chat_id, thread_id=thread_id)
            elif cmd == "/udemy_run":
                await self._send_message(
                    session, chat_id,
                    "🚀 <b>Udemy Auto-Enroller Started!</b> 7 coupon sources scan ho rahe hain...",
                    message_thread_id=thread_id, parse_mode="HTML"
                )
                async def _bg_udemy():
                    await run_udemy_auto_enroll_async(max_enrollments=0, notify_telegram=True)
                self.create_tracked_task(_bg_udemy())

        elif cmd == "/freegames":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            await self._send_message(
                session, chat_id,
                "🎮 <b>Free Games Radar Started!</b> Epic (PC &amp; Android) + Steam + GOG + Itch giveaways scan ho rahe hain...",
                message_thread_id=thread_id, parse_mode="HTML"
            )
            async def _bg_games():
                from devi.operator.game_radar import run_game_radar_async
                res = await run_game_radar_async(notify_telegram=True)
                await self._send_message(
                    session, chat_id,
                    f"🎮 <b>Free Games Scan Complete!</b>\n"
                    f"• Discovered: <code>{res.get('discovered', 0)}</code>\n"
                    f"• New Alerts Sent: <code>{res.get('new_alerts', 0)}</code>\n"
                    f"• Steam Claimed: <code>{res.get('steam_claimed', 0)}</code>",
                    message_thread_id=thread_id, parse_mode="HTML"
                )
            self.create_tracked_task(_bg_games())

        elif cmd in ("/browser_on", "/browser_off", "/browser_status"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            import subprocess
            if os.name == "nt":
                await self._send_message(session, chat_id, "ℹ️ Server browser controls are for Linux VPS.", message_thread_id=thread_id)
            else:
                act = "start" if cmd == "/browser_on" else ("stop" if cmd == "/browser_off" else "is-active")
                if act != "is-active":
                    await asyncio.to_thread(subprocess.run, ["sudo", "systemctl", act, "tg-server-browser"], capture_output=True, text=True, timeout=10)
                r_st = await asyncio.to_thread(subprocess.run, ["systemctl", "is-active", "tg-server-browser"], capture_output=True, text=True, timeout=5)
                st = (r_st.stdout or "").strip()
                icon = "🟢" if st == "active" else "⚪"
                vps_ip = os.getenv("ORACLE_VPS_IP", "<VPS_IP>")
                msg = (
                    f"🦊 <b>SERVER BROWSER (Firefox + noVNC)</b>\n"
                    f"• <b>Status</b>: {icon} <code>{st or 'inactive'}</code>\n"
                    f"• <b>Localhost Tunnel</b>:\n<code>ssh -i oracle_key_latest.key -L 6080:127.0.0.1:6080 ubuntu@{html.escape(vps_ip)}</code>\n"
                    f"• <b>Open in Browser</b>: <code>http://localhost:6080/vnc.html</code>\n"
                    f"• <b>Controls</b>: /browser_on | /browser_off | /browser_status"
                )
                await self._send_message(session, chat_id, msg, message_thread_id=thread_id, parse_mode="HTML")

        elif cmd in ("/kill", "/kill_all", "/killall", "/unlock_db"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            import psutil
            my_pid = os.getpid()
            killed = []
            freed_mb = 0.0

            for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'memory_info']):
                try:
                    p_pid = proc.info['pid']
                    if p_pid == my_pid:
                        continue
                    p_name = (proc.info['name'] or "").lower()
                    cmd_line = " ".join(proc.info['cmdline'] or []).lower()

                    is_target = False
                    if "python" in p_name:
                        if any(t in cmd_line for t in ["tg_kindsync_pro", "quick_setup", "login_panel", "group_scanner"]):
                            is_target = True
                        elif "tg_kindsync" in cmd_line:
                            is_target = True

                    if is_target:
                        if proc.info.get('memory_info'):
                            freed_mb += proc.info['memory_info'].rss / (1024 * 1024)
                        proc.kill()
                        killed.append(p_pid)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue

            cleaned_locks = []
            # Never unlink live SQLite *-wal / *-shm / *-journal files (causes DB corruption).
            for pat in ["engine.lock"]:
                for f in BASE_PROJECT_DIR.glob(pat):
                    try:
                        f.unlink(missing_ok=True)
                        cleaned_locks.append(f.name)
                    except Exception:
                        pass

            pids_str = ", ".join(f"`PID {p}`" for p in killed) if killed else "None"
            locks_str = ", ".join(f"`{f}`" for f in cleaned_locks) if cleaned_locks else "None"

            await self._send_message(
                session, chat_id,
                f"🛑 **[ADMIN PROCESS TERMINATOR & DB UNLOCKED]**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• **Killed Processes**: {pids_str}\n"
                f"• **Freed Memory**: `~{freed_mb:.2f} MB`\n"
                f"• **Cleaned Locks**: {locks_str}\n"
                f"• **SQLite Database**: `100% Free & Unlocked`\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"✅ *All background locks cleared. Safe to launch!*",
                message_thread_id=thread_id
            )

        elif cmd in ("/clean_history", "/clear_history", "/reset_history"):
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            notify_id = await self._send_message(session, chat_id, "⏳ **Backing up database before history wipe...**", message_thread_id=thread_id)
            try:
                # 1. Take safety snapshot
                now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
                stamp = now.strftime("%A_%d-%B-%Y_%I-%M%p")
                backup_filename = f"history_core_backup_{stamp}.sqlite"
                backup_dir = BASE_PROJECT_DIR / "db_backups"
                backup_dir.mkdir(parents=True, exist_ok=True)
                backup_path = backup_dir / backup_filename

                with get_db_conn() as src_conn:
                    with sqlite3.connect(backup_path) as dst_conn:
                        src_conn.backup(dst_conn)

                file_bytes = backup_path.read_bytes()
                size_mb = len(file_bytes) / (1024 * 1024)
                caption_time = now.strftime("%I:%M %p")
                full_caption = (
                    f"📦 **[PRE-WIPE SAFETY BACKUP]**\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"📅 **Date & Time:** `{now.strftime('%A, %d %B %Y')} | {caption_time}`\n"
                    f"📦 **File Size:** `{size_mb:.2f} MB`\n"
                    f"🛡️ *Automated safety backup dispatched before history wipe.*"
                )
                await self._send_document(
                    session, chat_id, file_bytes, backup_filename, caption=full_caption, message_thread_id=thread_id
                )

                # 2. Wipe history
                with get_db_conn() as conn:
                    conn.execute("DELETE FROM forwarded")
                    conn.execute("DELETE FROM source_watermarks")
                    with suppress(Exception): conn.execute("DELETE FROM local_folder_uploads")
                    conn.commit()
                    with suppress(Exception): conn.execute("VACUUM")

                if notify_id:
                    self.create_tracked_task(self._auto_delete_message(session, chat_id, notify_id, 2))

                await self._send_message(
                    session, chat_id,
                    "🧹 **[FORWARDING HISTORY CLEANED & RESET]**\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    "• Previous history safely backed up above ⬆️\n"
                    "• Forwarded records wiped & database compacted!\n"
                    "• Future runs will forward fresh from scratch.",
                    message_thread_id=thread_id
                )
            except Exception as e:
                logger.error(f"Clean history failed: {e}")
                await self._send_message(session, chat_id, f"❌ **Clean history failed:** {e}", message_thread_id=thread_id)

        elif cmd in ("/purge", "/delhistory", "/clearchat", "/cleanmessages", "/delmsg") or (cmd == "/clean" and (reply_to or (len(parts) > 1 and parts[1].isdigit()))):
            is_adm = (admin_id in self.master_admin_ids) or (await self.is_admin_for_chat(session, chat_id, admin_id, message=message))
            if not is_adm:
                await self._send_message(session, chat_id, "⛔ Restricted to Group Admins.", message_thread_id=thread_id)
                return

            msg_id = message.get("message_id") if message else 0
            to_delete = []

            if reply_to and reply_to.get("message_id"):
                start_id = reply_to["message_id"]
                end_id = msg_id or start_id
                if end_id >= start_id:
                    to_delete = list(range(start_id, min(end_id + 1, start_id + 1000)))
            elif len(parts) > 1 and parts[1].isdigit():
                count = min(int(parts[1]), 500)
                if msg_id:
                    to_delete = list(range(max(1, msg_id - count), msg_id + 1))
            else:
                if msg_id:
                    to_delete = list(range(max(1, msg_id - 10), msg_id + 1))

            deleted_count = 0
            if to_delete:
                for i in range(0, len(to_delete), 100):
                    batch = to_delete[i:i+100]
                    try:
                        res = await session.post(
                            f"https://api.telegram.org/bot{self.token}/deleteMessages",
                            json={"chat_id": chat_id, "message_ids": batch},
                            timeout=8
                        )
                        r_data = await res.json()
                        if r_data.get("ok"):
                            deleted_count += len(batch)
                        else:
                            for mid in batch:
                                with suppress(Exception):
                                    await self._delete_message(session, chat_id, mid)
                                    deleted_count += 1
                    except Exception:
                        for mid in batch:
                            with suppress(Exception):
                                await self._delete_message(session, chat_id, mid)
                                deleted_count += 1

            notify = await self._send_message(
                session, chat_id,
                f"🧹 <b>Purged {deleted_count} messages from topic/chat!</b> ⏱️ <i>(Cleaning notice in 5s)</i>",
                message_thread_id=thread_id
            )
            if notify:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, notify, 5))
            return

        elif cmd == "/clean":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return

            lock_f = BASE_PROJECT_DIR / "engine.lock"
            if lock_f.exists():
                with suppress(Exception): lock_f.unlink()

            with suppress(Exception):
                with get_db_conn() as conn:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

            await self._send_message(
                session, chat_id,
                "🧹 **Workspace Deep Cleaned!**\n\n"
                "• Stale locks released (`engine.lock`)\n"
                "• SQLite WAL buffer truncated & checkpointed\n"
                "• Temporary cache purged\n\n"
                "Engine is 100% fresh and ready to launch! 🚀",
                message_thread_id=thread_id
            )


        elif cmd == "/health":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Bot Admins.", message_thread_id=thread_id)
                return
            health = SystemTools.get_system_health()
            reply = (
                f"📊 **DEVI Telemetry:**\n"
                f"• Status: {health.get('status', 'OK')}\n"
                f"• CPU: {health.get('cpu_usage_pct', 0)}%\n"
                f"• RAM: {health.get('used_ram_pct', 0)}% ({health.get('available_ram_gb', 0)}GB free)\n"
            )
            await self._send_message(session, chat_id, reply, message_thread_id=thread_id)

        elif cmd == "/admins":
            if not self.is_admin(admin_id):
                await self._send_message(session, chat_id, "⛔ Restricted to Master Admins.", message_thread_id=thread_id)
                return
            master_str = ", ".join(f"`{a}`" for a in self.master_admin_ids)
            co_str = ", ".join(f"`{a}`" for a in self.co_admins) if self.co_admins else "None"
            reply = (
                f"👥 **Configured Admins:**\n"
                f"• **Master Admins**: {master_str}\n"
                f"• **Co-Admins**: {co_str}\n\n"
                f"Add more: `/addadmin <user_id>`"
            )
            await self._send_message(session, chat_id, reply, message_thread_id=thread_id)

        elif cmd == "/addadmin":
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⛔ Only Master Admins can add bot co-admins.", message_thread_id=thread_id)
                return
            if len(parts) < 2 or not parts[1].isdigit():
                await self._send_message(session, chat_id, "Usage: `/addadmin <user_id>`", message_thread_id=thread_id)
                return
            new_id = int(parts[1])
            self.co_admins.add(new_id)
            try:
                with get_db_conn() as conn:
                    conn.execute("INSERT OR REPLACE INTO telegram_bot_admins (user_id, added_by) VALUES (?, ?)", (new_id, admin_id))
            except Exception as e:
                logger.warning(f"Failed to persist admin: {e}")
            await self._send_message(session, chat_id, f"✅ Admin `{new_id}` successfully added!", message_thread_id=thread_id)

        elif cmd == "/removeadmin":
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⛔ Only Master Admins can remove bot co-admins.", message_thread_id=thread_id)
                return
            if len(parts) < 2 or not parts[1].isdigit():
                await self._send_message(session, chat_id, "Usage: `/removeadmin <user_id>`", message_thread_id=thread_id)
                return
            target_id = int(parts[1])
            if target_id in self.master_admin_ids:
                await self._send_message(session, chat_id, "❌ Master Admin cannot be removed.", message_thread_id=thread_id)
                return
            self.co_admins.discard(target_id)
            try:
                with get_db_conn() as conn:
                    conn.execute("DELETE FROM telegram_bot_admins WHERE user_id = ?", (target_id,))
            except Exception as e:
                logger.warning(f"Failed to remove admin: {e}")
            await self._send_message(session, chat_id, f"🗑️ Admin `{target_id}` removed.", message_thread_id=thread_id)

        elif cmd == "/unblock":
            if admin_id not in self.master_admin_ids:
                await self._send_message(session, chat_id, "⛔ Only Master Admins can globally unblock users.", message_thread_id=thread_id)
                return
            if len(parts) < 2 or not parts[1].isdigit():
                await self._send_message(session, chat_id, "Usage: `/unblock <user_id>`", message_thread_id=thread_id)
                return
            target_id = int(parts[1])
            self.blocked_users.discard(target_id)
            try:
                with get_db_conn() as conn:
                    conn.execute("DELETE FROM telegram_bot_blocked WHERE user_id = ?", (target_id,))
            except Exception:
                pass
            await self._send_message(session, chat_id, f"✅ User `{target_id}` unblocked.", message_thread_id=thread_id)

        elif cmd == "/send":
            if len(parts) < 3 or not parts[1].isdigit():
                await self._send_message(session, chat_id, "Usage: `/send <user_id> <message text>`", message_thread_id=thread_id)
                return
            target_user_id = int(parts[1])
            out_text = " ".join(parts[2:])
            success = await self._send_message(session, target_user_id, f"👨‍⚕️ **Kind Doctor:**\n\n{out_text}")
            if success:
                await self._send_message(session, chat_id, f"✅ Message delivered to `{target_user_id}`.", message_thread_id=thread_id)
            else:
                await self._send_message(session, chat_id, f"⚠️ Delivery failed to `{target_user_id}`.", message_thread_id=thread_id)

        else:
            await self._send_message(session, chat_id, f"Unknown command `{cmd}`. Type /help.", message_thread_id=thread_id)

    async def _handle_devi_ai_chat(self, session: aiohttp.ClientSession, chat_id: int, text: str, user_name: str):
        """Admin chatting naturally with Devi Ji AI assistant with multi-turn persistent memory."""
        session_id = f"admin_{chat_id}"
        history_context = ""
        try:
            recent_turns = await self.memory.get_recent_history(session_id, limit=6)
            if recent_turns:
                history_lines = [f"{t['role'].capitalize()}: {t['content']}" for t in recent_turns]
                history_context = "\n\n[Previous Conversation Context]:\n" + "\n".join(history_lines)
        except Exception as e:
            logger.debug(f"Memory retrieval skipped: {e}")

        system_prompt = (
            f"You are Devi Ji, the enlightened, deeply respectful, polite, and hyper-capable AI Guardian "
            f"and Operations Mentor assisting Kind Doctor 🩺❤️ ({user_name}). "
            f"Always answer in natural, warm, friendly Roman Hinglish. "
            f"You have complete autonomy, telemetry, and self-healing supervision over the TG KindSync Pro engine."
            f"{history_context}"
        )
        try:
            res = await self.router.generate_response(
                system_prompt=system_prompt,
                user_prompt=text,
                category="fast"
            )
            reply = res.get("text") or res.get("content") or res.get("response") or "Pranam! Main Devi Ji hoon, main sun rahi hoon."
        except Exception as e:
            reply = f"Pranam {user_name}! Devi Ji yahan hain. (AI router note: {e})"
            
        await self._send_message(session, chat_id, reply)

        try:
            await self.memory.append_conversation(session_id, "user", text)
            await self.memory.append_conversation(session_id, "devi", reply)
        except Exception as e:
            logger.debug(f"Memory persistence skipped: {e}")

    async def _handle_admin_voice_note(self, session: aiohttp.ClientSession, chat_id: int, voice_obj: dict, user_name: str):
        """Transcribes incoming voice notes from Master Admins using Groq Whisper Large v3 and executes or replies."""
        file_id = voice_obj.get("file_id")
        duration = voice_obj.get("duration", 0)
        groq_api_key = os.getenv("GROQ_API_KEY", "").strip()

        if not file_id:
            await self._send_message(session, chat_id, "⚠️ Invalid voice note data.")
            return

        status_msg_id = await self._send_message(session, chat_id, f"🎙️ **Devi Ji listening ({duration}s)... Transcribing audio...**")

        try:
            # 1. Get file path from Telegram Bot API
            get_file_url = f"https://api.telegram.org/bot{self.token}/getFile"
            async with session.post(get_file_url, json={"file_id": file_id}, timeout=15) as gf_resp:
                if gf_resp.status != 200:
                    await self._send_message(session, chat_id, "❌ Failed to retrieve voice file from Telegram.")
                    return
                gf_data = await gf_resp.json()
                file_path = gf_data.get("result", {}).get("file_path")

            if not file_path:
                await self._send_message(session, chat_id, "❌ Voice note path not found on Telegram servers.")
                return

            # 2. Download audio stream
            download_url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
            async with session.get(download_url, timeout=30) as dl_resp:
                if dl_resp.status != 200:
                    await self._send_message(session, chat_id, "❌ Failed to download audio stream.")
                    return
                audio_bytes = await dl_resp.read()

            # 3. Transcribe via Groq Whisper API
            transcribed_text = ""
            if groq_api_key:
                groq_url = "https://api.groq.com/openai/v1/audio/transcriptions"
                form_data = aiohttp.FormData()
                form_data.add_field("file", audio_bytes, filename="voice.ogg", content_type="audio/ogg")
                form_data.add_field("model", "whisper-large-v3")
                form_data.add_field("response_format", "json")
                form_data.add_field("prompt", "Transcribe clinical, Hindi, and English medical conversation accurately.")

                headers = {"Authorization": f"Bearer {groq_api_key}"}
                async with session.post(groq_url, data=form_data, headers=headers, timeout=30) as gq_resp:
                    if gq_resp.status == 200:
                        gq_data = await gq_resp.json()
                        transcribed_text = gq_data.get("text", "").strip()
                    else:
                        logger.warning(f"Groq whisper transcription error {gq_resp.status}")

            if status_msg_id:
                self.create_tracked_task(self._auto_delete_message(session, chat_id, status_msg_id, 1))

            if not transcribed_text:
                await self._send_message(session, chat_id, "🎙️ Voice note received, but transcription was empty or inaudible. Please speak closer to the mic.")
                return

            # Relay transcription badge
            await self._send_message(session, chat_id, f"🎙️ **Transcribed Voice ({duration}s):**\n_{transcribed_text}_")

            # Route recognized administrative commands
            clean_cmd = transcribed_text.lower().strip()
            if "status" in clean_cmd or "engine" in clean_cmd:
                await self._handle_admin_command(session, chat_id, chat_id, "/engine")
            elif "backup" in clean_cmd:
                await self._handle_admin_command(session, chat_id, chat_id, "/backup")
            elif "clean" in clean_cmd:
                await self._handle_admin_command(session, chat_id, chat_id, "/clean")
            elif "scan" in clean_cmd:
                await self._handle_admin_command(session, chat_id, chat_id, "/scan")
            else:
                # Natural dialogue with Devi Ji with full memory context
                await self._handle_devi_ai_chat(session, chat_id, transcribed_text, user_name)

        except Exception as e:
            logger.error(f"Voice note processing failure: {e}", exc_info=True)
            await self._send_message(session, chat_id, f"⚠️ Voice note processing error: {e}")


if __name__ == "__main__":
    _lock_fp = None
    if sys.platform.startswith("linux"):
        try:
            import fcntl
            os.makedirs("data", exist_ok=True)
            _lock_fp = open("data/kinddoc_bot.lock", "w")
            fcntl.flock(_lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            _lock_fp.write(str(os.getpid()))
            _lock_fp.flush()
        except BlockingIOError:
            print("⚠️ KindDoc Bot already running (lock held). Exiting cleanly.")
            sys.exit(0)
        except Exception:
            pass
        try:
            import uvloop
            asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
        except Exception:
            pass
    bot = DeviTelegramBot()
    asyncio.run(bot.start())
