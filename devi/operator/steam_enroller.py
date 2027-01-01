"""
Dedicated Hybrid Steam Auto-Enroller Engine (ASF IPC + OAuth2 JWT Refresh + IStoreService + Community Feeds).

Combines:
1. ArchiSteamFarm (ASF) ARM64 + FreePackages IPC bridge (127.0.0.1:1242, read/command status).
2. Modern Steam OAuth2 JWT Refresh Token auto-rotation (IAuthenticationService/AccessTokenForRefreshToken).
3. Incremental IStoreService/GetAppList/v1 discovery (if_modified_since cursor).
4. Keyless r/FreeGameFindings.json & GamerPower /rss/steam instant drop triggers.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Optional

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session
from devi.operator.crypto_utils import decrypt_secret, encrypt_secret

logger = logging.getLogger("DEVI.SteamEnroller")

STEAM_AUTH_REFRESH_URL = "https://login.steampowered.com/jwt/refresh"
STEAM_ISTORE_APPLIST_URL = "https://api.steampowered.com/IStoreService/GetAppList/v1/"
GAMERPOWER_STEAM_RSS = "https://www.gamerpower.com/rss/steam"
REDDIT_FGF_JSON = "https://www.reddit.com/r/FreeGameFindings/new.json?limit=40"


@dataclass
class SteamDropItem:
    key: str
    title: str
    url: str
    source: str
    app_id: Optional[str] = None
    sub_id: Optional[str] = None
    kind: str = "promo"


def ensure_steam_enroller_tables(db_path=DEFAULT_DB_PATH) -> None:
    with sqlite_session(db_path, timeout=20.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_refresh_auth (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                steam_id TEXT DEFAULT '',
                client_id TEXT DEFAULT '',
                refresh_token_enc TEXT DEFAULT '',
                access_token_enc TEXT DEFAULT '',
                updated_at REAL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_enroller_cursor (
                cursor_key TEXT PRIMARY KEY,
                cursor_val TEXT DEFAULT '',
                updated_at REAL DEFAULT 0
            )
            """
        )
        conn.commit()


def save_steam_refresh_token(steam_id: str, client_id: str, refresh_token: str, db_path=DEFAULT_DB_PATH) -> bool:
    """Stores Fernet-encrypted Steam JWT refresh token (never plaintext)."""
    ensure_steam_enroller_tables(db_path)
    rt_enc = encrypt_secret(refresh_token.strip())
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO steam_refresh_auth (id, steam_id, client_id, refresh_token_enc, updated_at)
            VALUES (1, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                steam_id = excluded.steam_id,
                client_id = excluded.client_id,
                refresh_token_enc = excluded.refresh_token_enc,
                updated_at = excluded.updated_at
            """,
            (str(steam_id).strip(), str(client_id).strip(), rt_enc, time.time()),
        )
        conn.commit()
    return True


def load_steam_refresh_token(db_path=DEFAULT_DB_PATH) -> dict[str, str]:
    ensure_steam_enroller_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        row = conn.execute(
            "SELECT steam_id, client_id, refresh_token_enc, access_token_enc FROM steam_refresh_auth WHERE id = 1"
        ).fetchone()
    if not row or not row[2]:
        return {}
    return {
        "steam_id": str(row[0] or ""),
        "client_id": str(row[1] or ""),
        "refresh_token": decrypt_secret(row[2]),
        "access_token": decrypt_secret(row[3]) if row[3] else "",
    }


def refresh_steam_access_token(sess, db_path=DEFAULT_DB_PATH) -> tuple[bool, str]:
    """Refreshes Steam store web cookies (steamLoginSecure + sessionid) via official login.steampowered.com/jwt/refresh."""
    auth = load_steam_refresh_token(db_path)
    if not auth.get("refresh_token") or not auth.get("steam_id"):
        return False, "No Steam refresh_token configured."
    try:
        ref_cookie = urllib.parse.quote(f"{auth['steam_id']}||{auth['refresh_token']}", safe="")
        r = sess.get(
            f"{STEAM_AUTH_REFRESH_URL}?redir=https%3A%2F%2Fstore.steampowered.com%2Faccount%2Flicenses%2F",
            cookies={"steamRefresh_steam": ref_cookie},
            allow_redirects=True,
            timeout=15,
        )
        txt = (r.text or "").lower()
        jar = getattr(sess, "cookies", None) or {}
        sec_new = jar.get("steamLoginSecure") or ""
        sid_new = jar.get("sessionid") or ""
        if r.status_code == 200 and sec_new and ("account_pulldown" in txt or "kind_doctor" in txt or "licenses" in str(r.url).lower()):
            from devi.operator.game_radar import save_steam_credentials
            save_steam_credentials("kind_doctor4u1", auth["steam_id"], sid_new, sec_new, db_path=db_path)
            at_enc = encrypt_secret(sec_new)
            with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
                conn.execute(
                    "UPDATE steam_refresh_auth SET access_token_enc = ?, updated_at = ? WHERE id = 1",
                    (at_enc, time.time()),
                )
                conn.commit()
            return True, sid_new
        return False, f"HTTP {r.status_code} (login redirect)"
    except Exception as exc:
        return False, str(exc)


def get_asf_ipc_status(ipc_url: Optional[str] = None, timeout: float = 2.5) -> dict[str, Any]:
    """Queries optional ArchiSteamFarm (ARM64 + FreePackages) REST IPC API bound on 127.0.0.1:1242."""
    base = (ipc_url or os.getenv("ASF_IPC_URL", "http://127.0.0.1:1242")).rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        return {"online": False, "reason": "ASF IPC restricted to loopback only for security."}
    password = os.getenv("ASF_IPC_PASSWORD", "").strip()
    headers = {"Accept": "application/json"}
    if password:
        headers["Authentication"] = password
    try:
        req = urllib.request.Request(f"{base}/Api/ASF", headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        res = payload.get("Result") or {}
        return {
            "online": True,
            "version": str(res.get("Version") or ""),
            "memory_mb": round(float(res.get("MemoryUsage") or 0) / 1024.0, 1) if res.get("MemoryUsage") else None,
            "build_variant": str(res.get("BuildVariant") or ""),
        }
    except Exception as exc:
        return {"online": False, "reason": str(exc)[:120]}


def fetch_steam_rss_and_reddit_drops(sess) -> list[SteamDropItem]:
    """Fetches real-time Steam/key giveaway drops from r/FreeGameFindings.json & GamerPower Steam RSS."""
    out: list[SteamDropItem] = []
    seen_keys: set[str] = set()

    # 1. r/FreeGameFindings JSON (catches Steam, Humble, Fanatical, Alienware, GOG, Itch!)
    try:
        r = sess.get(
            REDDIT_FGF_JSON,
            headers={"User-Agent": "KindDoctor-FreebieRadar/2.0 (personal educational use)"},
            timeout=15,
        )
        if r.status_code == 200 and r.text.strip().startswith("{"):
            children = ((r.json().get("data") or {}).get("children")) or []
            for ch in children:
                d = ch.get("data") or {}
                title = str(d.get("title") or "").strip()
                url = str(d.get("url") or "").strip()
                pid = str(d.get("id") or "")
                flair = str(d.get("link_flair_text") or "").lower()
                if not title or not url or "expired" in flair:
                    continue
                m_app = re.search(r"store\.steampowered\.com/app/(\d+)", url)
                m_sub = re.search(r"store\.steampowered\.com/sub/(\d+)", url)
                key = f"steam_app:{m_app.group(1)}" if m_app else (f"steam_sub:{m_sub.group(1)}" if m_sub else f"fgf:{pid}")
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                out.append(
                    SteamDropItem(
                        key=key,
                        title=title[:200],
                        url=url[:300],
                        source="r/FreeGameFindings",
                        app_id=m_app.group(1) if m_app else None,
                        sub_id=m_sub.group(1) if m_sub else None,
                        kind="steam" if (m_app or m_sub or "[steam]" in title.lower()) else "key_promo",
                    )
                )
    except Exception as exc:
        logger.debug(f"r/FreeGameFindings fetch note: {exc}")

    # 2. GamerPower Steam RSS
    try:
        import xml.etree.ElementTree as ET
        r_rss = sess.get(GAMERPOWER_STEAM_RSS, timeout=15)
        if r_rss.status_code == 200 and "<item>" in r_rss.text:
            root = ET.fromstring(r_rss.text)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                guid = (item.findtext("guid") or link).strip()
                if not title or not link:
                    continue
                key = f"gp_rss:{guid[-60:]}"
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                out.append(SteamDropItem(key=key, title=title[:200], url=link[:300], source="GamerPower Steam RSS", kind="steam"))
    except Exception as exc:
        logger.debug(f"GamerPower RSS note: {exc}")

    return out


def fetch_istore_new_apps(sess, api_key: Optional[str] = None, db_path=DEFAULT_DB_PATH, max_results: int = 100) -> list[SteamDropItem]:
    """Incremental Steam IStoreService/GetAppList/v1 fetch using persisted if_modified_since cursor."""
    key = (api_key or os.getenv("STEAM_WEB_API_KEY", "")).strip()
    if not key:
        return []
    ensure_steam_enroller_tables(db_path)
    since_ts = 0
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        row = conn.execute("SELECT cursor_val FROM steam_enroller_cursor WHERE cursor_key='istore_modified_since'").fetchone()
        if row and str(row[0]).isdigit():
            since_ts = int(row[0])
    try:
        params = {
            "key": key,
            "include_games": "true",
            "include_dlc": "true",
            "include_software": "true",
            "max_results": str(max(1, min(max_results, 1000))),
        }
        if since_ts > 0:
            params["if_modified_since"] = str(since_ts)
        r = sess.get(f"{STEAM_ISTORE_APPLIST_URL}?{urllib.parse.urlencode(params)}", timeout=15)
        if r.status_code != 200:
            return []
        apps = ((r.json().get("response") or {}).get("apps")) or []
        out = [
            SteamDropItem(
                key=f"steam_app:{a['appid']}",
                title=str(a.get("name") or f"Steam App {a['appid']}")[:200],
                url=f"https://store.steampowered.com/app/{a['appid']}/",
                source="IStoreService",
                app_id=str(a["appid"]),
                kind="steam",
            )
            for a in apps
            if a.get("appid")
        ]
        now_ts = int(time.time())
        with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
            conn.execute(
                "INSERT INTO steam_enroller_cursor (cursor_key, cursor_val, updated_at) VALUES ('istore_modified_since', ?, ?) "
                "ON CONFLICT(cursor_key) DO UPDATE SET cursor_val=excluded.cursor_val, updated_at=excluded.updated_at",
                (str(now_ts), float(now_ts)),
            )
            conn.commit()
        return out
    except Exception as exc:
        logger.debug(f"IStoreService fetch note: {exc}")
        return []

