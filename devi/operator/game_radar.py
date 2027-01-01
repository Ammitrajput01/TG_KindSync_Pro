"""
Free Games Radar (Epic Games PC & Android + Steam) with 1-Click Claim Links & SQLite Dedup.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import random
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session

logger = logging.getLogger("DEVI.GameRadar")

ADMIN_IDS = (1553619403, 759038032)
EPIC_PROMO_URL = (
    "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
    "?locale=en-US&country=IN&allowCountries=IN"
)
GAMERPOWER_GAMES_URL = "https://www.gamerpower.com/api/giveaways?type=game"
GAMERPOWER_ANDROID_URL = "https://www.gamerpower.com/api/giveaways?platform=android"
GAMERPOWER_DLC_URL = "https://www.gamerpower.com/api/giveaways?type=dlc"
FREETOGAME_PC_URL = "https://www.freetogame.com/api/games?platform=pc"


@dataclass
class FreeGameItem:
    giveaway_key: str
    title: str
    platform: str
    store: str
    worth: str
    end_date: str
    claim_url: str
    namespace: str = ""
    offer_id: str = ""


def ensure_game_radar_tables(db_path=DEFAULT_DB_PATH) -> None:
    with sqlite_session(db_path, timeout=20.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS game_freebies_history (
                giveaway_key TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                platform TEXT DEFAULT '',
                store TEXT DEFAULT '',
                worth TEXT DEFAULT '',
                claim_url TEXT DEFAULT '',
                notified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_auth_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                account_name TEXT DEFAULT '',
                steam_id TEXT DEFAULT '',
                sessionid_enc TEXT DEFAULT '',
                login_secure_enc TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS epic_auth_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                account_name TEXT DEFAULT '',
                account_id TEXT DEFAULT '',
                cookies_json_enc TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS game_claimed_history (
                giveaway_key TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                store TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                claim_url TEXT DEFAULT '',
                claimed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS game_radar_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discovered INTEGER DEFAULT 0,
                new_found INTEGER DEFAULT 0,
                steam_claimed INTEGER DEFAULT 0,
                steam_logged_in INTEGER DEFAULT 0,
                epic_logged_in INTEGER DEFAULT 0,
                run_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_probe_cache (
                giveaway_key TEXT PRIMARY KEY,
                status TEXT DEFAULT 'unclaimable',
                probed_at REAL NOT NULL
            )
            """
        )
        conn.commit()


def save_steam_credentials(account_name: str, steam_id: str, sessionid: str, steam_login_secure: str, db_path=DEFAULT_DB_PATH) -> bool:
    ensure_game_radar_tables(db_path)
    from devi.operator.udemy_enroller import _encrypt_val
    sid_enc = _encrypt_val(sessionid.strip()) if sessionid else ""
    sec_enc = _encrypt_val(steam_login_secure.strip()) if steam_login_secure else ""
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO steam_auth_config (id, account_name, steam_id, sessionid_enc, login_secure_enc, updated_at)
            VALUES (1, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                account_name = excluded.account_name,
                steam_id = excluded.steam_id,
                sessionid_enc = excluded.sessionid_enc,
                login_secure_enc = excluded.login_secure_enc,
                updated_at = CURRENT_TIMESTAMP
            """,
            (account_name.strip(), str(steam_id).strip(), sid_enc, sec_enc),
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_probe_cache (
                giveaway_key TEXT PRIMARY KEY,
                status TEXT DEFAULT 'unclaimable',
                probed_at REAL NOT NULL
            )
            """
        )
        conn.commit()
    return True


def load_steam_credentials(db_path=DEFAULT_DB_PATH) -> dict[str, str]:
    ensure_game_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0) as conn:
        row = conn.execute(
            "SELECT account_name, steam_id, sessionid_enc, login_secure_enc FROM steam_auth_config WHERE id = 1"
        ).fetchone()
    if not row or not row[3]:
        return {}
    from devi.operator.udemy_enroller import _decrypt_val
    try:
        sid = _decrypt_val(row[2]) if row[2] else ""
        sec = _decrypt_val(row[3])
        return {"account_name": row[0] or "", "steam_id": row[1] or "", "sessionid": sid, "steamLoginSecure": sec}
    except Exception:
        return {}


def save_epic_credentials(account_name: str, account_id: str, cookies_dict: dict[str, str], db_path=DEFAULT_DB_PATH) -> bool:
    ensure_game_radar_tables(db_path)
    from devi.operator.udemy_enroller import _encrypt_val
    cj_enc = _encrypt_val(json.dumps(cookies_dict or {}))
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO epic_auth_config (id, account_name, account_id, cookies_json_enc, updated_at)
            VALUES (1, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                account_name = excluded.account_name,
                account_id = excluded.account_id,
                cookies_json_enc = excluded.cookies_json_enc,
                updated_at = CURRENT_TIMESTAMP
            """,
            (account_name.strip(), str(account_id).strip(), cj_enc),
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_probe_cache (
                giveaway_key TEXT PRIMARY KEY,
                status TEXT DEFAULT 'unclaimable',
                probed_at REAL NOT NULL
            )
            """
        )
        conn.commit()
    return True


def load_epic_credentials(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_game_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0) as conn:
        row = conn.execute(
            "SELECT account_name, account_id, cookies_json_enc FROM epic_auth_config WHERE id = 1"
        ).fetchone()
    if not row or not row[2]:
        return {}
    from devi.operator.udemy_enroller import _decrypt_val
    try:
        cookies = json.loads(_decrypt_val(row[2]))
        return {"account_name": row[0] or "", "account_id": row[1] or "", "cookies": cookies}
    except Exception:
        return {}


def check_epic_session_live(sess, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    """Verifies whether saved Epic Games cookies are still authenticated on store.epicgames.com."""
    creds = load_epic_credentials(db_path)
    if not creds.get("cookies"):
        return {"logged_in": False, "not_linked": True, "account_name": ""}
    proxy_candidates: list[dict[str, str] | None] = [None]
    warp_proxy = os.getenv("WARP_SOCKS_PROXY", "socks5h://127.0.0.1:40000").strip()
    if warp_proxy:
        proxy_candidates.append({"https": warp_proxy, "http": warp_proxy})
    saw_http = False
    for px in proxy_candidates:
        try:
            kw: dict[str, Any] = {
                "cookies": creds["cookies"],
                "headers": {"Referer": "https://store.epicgames.com/en-US/"},
                "timeout": 15,
            }
            if px:
                kw["proxies"] = px
            r = sess.get("https://store.epicgames.com/proxy/api/account?locale=en-US", **kw)
            saw_http = True
            if r.status_code == 200 and r.text.strip().startswith("{"):
                data = r.json()
                disp = data.get("displayName") or creds.get("account_name") or ""
                aid = data.get("id") or creds.get("account_id") or ""
                if disp or aid:
                    return {"logged_in": True, "account_name": disp, "account_id": aid}
        except Exception as exc:
            logger.debug(f"Epic session check note: {exc}")
    return {"logged_in": False, "transient": not saw_http, "account_name": creds.get("account_name", "")}


def get_game_radar_stats(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    """Returns today's (IST) and lifetime Free Games Radar metrics for Telegram & Sentinel digests."""
    ensure_game_radar_tables(db_path)
    ist = timezone(timedelta(hours=5, minutes=30))
    today_utc_start = datetime.now(ist).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    steam_c = load_steam_credentials(db_path)
    epic_c = load_epic_credentials(db_path)
    with sqlite_session(db_path, timeout=15.0) as conn:
        total_tracked = int((conn.execute("SELECT COUNT(*) FROM game_freebies_history").fetchone() or (0,))[0] or 0)
        today_discovered = int(
            (conn.execute("SELECT COUNT(*) FROM game_freebies_history WHERE notified_at >= ?", (today_utc_start,)).fetchone() or (0,))[0] or 0
        )
        total_claimed = int((conn.execute("SELECT COUNT(*) FROM game_claimed_history").fetchone() or (0,))[0] or 0)
        today_claimed = int(
            (conn.execute("SELECT COUNT(*) FROM game_claimed_history WHERE claimed_at >= ?", (today_utc_start,)).fetchone() or (0,))[0] or 0
        )
        recent_claimed = [
            r[0] for r in conn.execute(
                "SELECT title FROM game_claimed_history WHERE claimed_at >= ? ORDER BY claimed_at DESC",
                (today_utc_start,),
            ).fetchall()
        ]
        recent_claimed_detail = [
            {"title": str(r[0] or ""), "store": str(r[1] or ""), "platform": str(r[2] or ""), "claimed_at": str(r[3] or "")}
            for r in conn.execute(
                "SELECT title, store, platform, claimed_at FROM game_claimed_history WHERE claimed_at >= ? ORDER BY claimed_at DESC",
                (today_utc_start,),
            ).fetchall()
        ]
        store_rows = conn.execute("SELECT store, COUNT(*) FROM game_freebies_history GROUP BY store").fetchall()
        total_runs = int((conn.execute("SELECT COUNT(*) FROM game_radar_runs").fetchone() or (0,))[0] or 0)
    stores: dict[str, int] = {}
    for st_name, cnt in store_rows:
        s_l = (st_name or "").lower()
        key = (
            "Android" if "android" in s_l or "mobile" in s_l else
            "Epic" if "epic" in s_l else
            "Steam" if "steam" in s_l else
            "Other"
        )
        stores[key] = stores.get(key, 0) + int(cnt or 0)
    return {
        "total_tracked": total_tracked,
        "today_discovered": today_discovered,
        "total_claimed": total_claimed,
        "today_claimed": today_claimed,
        "recent_claimed": recent_claimed,
        "recent_claimed_detail": recent_claimed_detail,
        "stores": stores,
        "total_runs": total_runs,
        "steam_account": steam_c.get("account_name", ""),
        "epic_account": epic_c.get("account_name", ""),
    }


def fetch_steam_owned_ids(sess, creds: dict[str, str]) -> tuple[set[str], set[str], bool]:
    """Returns (owned_app_ids, owned_package_ids, session_verified) from Steam dynamicstore userdata."""
    owned_apps: set[str] = set()
    owned_pkgs: set[str] = set()
    if not creds.get("steamLoginSecure"):
        return owned_apps, owned_pkgs, False
    try:
        r = sess.get(
            "https://store.steampowered.com/dynamicstore/userdata/",
            cookies={"steamLoginSecure": creds["steamLoginSecure"], "sessionid": creds.get("sessionid", "")},
            timeout=15,
        )
        if r.status_code == 200 and r.text.strip().startswith("{"):
            data = r.json()
            owned_apps = {str(x) for x in (data.get("rgOwnedApps") or [])}
            owned_pkgs = {str(x) for x in (data.get("rgOwnedPackages") or [])}
            # Logged-in Steam userdata always includes rgWishlist/rgOwnedApps/rgCurators keys with non-empty account context
            has_auth = bool(owned_apps or owned_pkgs or data.get("rgWishlist") or data.get("rgOwnedApps"))
            return owned_apps, owned_pkgs, has_auth
    except Exception as exc:
        logger.debug(f"Steam userdata check note: {exc}")
    return owned_apps, owned_pkgs, False


def _parse_steam_search_rows(html_txt: str, require_100_off: bool = False) -> list[tuple[str, str]]:
    """Splits Steam search result HTML per-row so appid and title never cross card boundaries."""
    out: list[tuple[str, str]] = []
    for row in html_txt.split("<a "):
        if "data-ds-appid=" not in row or '<span class="title">' not in row:
            continue
        if require_100_off and "-100%" not in row:
            continue
        m_id = re.search(r'data-ds-appid="(\d+)"', row)
        m_t = re.search(r'<span class="title">([^<]+)</span>', row)
        if m_id and m_t:
            out.append((m_id.group(1), html.unescape(m_t.group(1).strip())))
    return out


def fetch_steam_100_off_specials(sess) -> list[FreeGameItem]:
    """Fetches live verified -100% Steam store specials across IN, US, DE, JP (read-only)."""
    items: list[FreeGameItem] = []
    seen_apps: set[str] = set()
    region_pages = [("in", 0), ("in", 50), ("us", 0), ("de", 0), ("jp", 0)]
    for cc, start in region_pages:
        try:
            r = sess.get(
                f"https://store.steampowered.com/search/results/?query&maxprice=free&specials=1&cc={cc}&l=english&infinite=1&start={start}&count=50",
                timeout=15,
            )
            if r.status_code != 200:
                continue
            html_txt = r.json().get("results_html") or ""
            for appid, title in _parse_steam_search_rows(html_txt, require_100_off=True):
                if appid in seen_apps:
                    continue
                seen_apps.add(appid)
                plat = "PC (Steam)" if cc == "in" else f"PC (Steam · {cc.upper()})"
                items.append(
                    FreeGameItem(
                        giveaway_key=f"steam_app:{appid}",
                        title=title,
                        platform=plat,
                        store="Steam",
                        worth="100% OFF",
                        end_date="Limited Promo",
                        claim_url=f"https://store.steampowered.com/app/{appid}/",
                    )
                )
        except Exception as exc:
            logger.debug(f"Steam specials scan note ({cc}): {exc}")
    return items


def fetch_steam_free_games_catalog(sess) -> list[FreeGameItem]:
    """Fetches newest free Steam Software (994), DLCs (21), and Games (998) for safe auto-claim."""
    items: list[FreeGameItem] = []
    seen_apps: set[str] = set()
    targets = [
        ("994", "PC (Steam Software)", "Steam", "Free Software", 0),
        ("994", "PC (Steam Software)", "Steam", "Free Software", 50),
        ("21", "PC (Steam DLC)", "Steam", "Free DLC", 0),
        ("21", "PC (Steam DLC)", "Steam", "Free DLC", 50),
        ("998", "PC (Steam)", "Steam", "Free Game", 0),
    ]
    for cat, plat, store, worth_lbl, start in targets:
        try:
            r = sess.get(
                f"https://store.steampowered.com/search/results/?query&maxprice=free&category1={cat}&sort_by=Released_DESC&cc=in&l=english&infinite=1&start={start}&count=50",
                timeout=15,
            )
            if r.status_code != 200:
                continue
            html_txt = r.json().get("results_html") or ""
            for appid, title in _parse_steam_search_rows(html_txt, require_100_off=False):
                if appid in seen_apps:
                    continue
                seen_apps.add(appid)
                items.append(
                    FreeGameItem(
                        giveaway_key=f"steam_app:{appid}",
                        title=title,
                        platform=plat,
                        store=store,
                        worth=worth_lbl,
                        end_date="Free License",
                        claim_url=f"https://store.steampowered.com/app/{appid}/",
                    )
                )
        except Exception as exc:
            logger.debug(f"Steam free catalog note (cat={cat}): {exc}")
    return items


def fetch_cheapshark_free_deals(sess) -> list[FreeGameItem]:
    """Fetches 100%-off ($0.00) Steam, GOG & Epic deals from CheapShark public API."""
    items: list[FreeGameItem] = []
    try:
        r = sess.get(
            "https://www.cheapshark.com/api/1.0/deals?storeID=1,7,25&upperPrice=0&pageSize=60",
            headers={"User-Agent": "KindDoctorGameRadar/2.0 (personal-tracker)"},
            timeout=15,
        )
        if r.status_code != 200:
            return items
        data = r.json()
        if not isinstance(data, list):
            return items
        for d in data:
            if float(d.get("salePrice") or 1) > 0:
                continue
            sid = str(d.get("storeID") or "")
            appid = str(d.get("steamAppID") or "").strip()
            title = str(d.get("title") or "Free Deal")
            norm = str(d.get("normalPrice") or "Free")
            if sid == "1" and appid:
                items.append(
                    FreeGameItem(
                        giveaway_key=f"steam_app:{appid}",
                        title=title,
                        platform="PC (Steam)",
                        store="Steam",
                        worth=f"${norm}",
                        end_date="Limited Promo",
                        claim_url=f"https://store.steampowered.com/app/{appid}/",
                    )
                )
            elif sid in ("7", "25"):
                deal_id = str(d.get("dealID") or title)
                is_gog = sid == "7"
                items.append(
                    FreeGameItem(
                        giveaway_key=f"{'cs_gog' if is_gog else 'cs_epic'}:{deal_id[:32]}",
                        title=title,
                        platform="PC (GOG)" if is_gog else "PC (Epic)",
                        store="GOG" if is_gog else "Epic Games Store",
                        worth=f"${norm}",
                        end_date="Limited Promo",
                        claim_url=f"https://www.cheapshark.com/redirect?dealID={urllib.parse.quote(deal_id)}",
                    )
                )
    except Exception as exc:
        logger.debug(f"CheapShark fetch note: {exc}")
    return items


def _is_steam_claim_success(status_code: int, raw_text: str) -> tuple[bool, bool]:
    """Returns (is_claimed, is_rate_limited) using strict JSON validation (no HTML substring false positives)."""
    if status_code in (429, 403):
        return False, True
    if status_code != 200:
        return False, False
    stripped = (raw_text or "").strip()
    if stripped == "[]":
        # Steam's AddFreeLicense endpoint returns literal JSON array `[]` on silent success
        return True, False
    if not stripped.startswith("{"):
        return False, False
    try:
        j = json.loads(stripped)
    except Exception:
        return False, False
    prd = j.get("purchaseresultdetail")
    if prd in (53, 84):
        return False, True
    if prd not in (None, 0):
        return False, False
    if j.get("error"):
        return False, False
    if j.get("success") == 1 or isinstance(j.get("rgAddedPackages"), list):
        return True, False
    return False, False


def _load_recent_steam_probes(db_path=DEFAULT_DB_PATH, ttl_sec: float = 48 * 3600) -> set[str]:
    cutoff = time.time() - ttl_sec
    try:
        with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
            rows = conn.execute("SELECT giveaway_key FROM steam_probe_cache WHERE probed_at >= ?", (cutoff,)).fetchall()
        return {str(r[0]) for r in rows if r and r[0]}
    except Exception:
        return set()


def _mark_steam_probe(giveaway_key: str, status: str, db_path=DEFAULT_DB_PATH) -> None:
    try:
        with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
            conn.execute(
                "INSERT INTO steam_probe_cache (giveaway_key, status, probed_at) VALUES (?, ?, ?) "
                "ON CONFLICT(giveaway_key) DO UPDATE SET status=excluded.status, probed_at=excluded.probed_at",
                (giveaway_key, status, time.time()),
            )
            conn.commit()
    except Exception:
        pass


def auto_claim_steam_items(sess, items: list[FreeGameItem], db_path=DEFAULT_DB_PATH, max_claims: int = 10, max_probes: int = 25) -> list[str]:
    """Safely auto-claims Steam free-to-keep app/sub licenses with ownership skip, negative TTL cache, jitter & 429 guard."""
    creds = load_steam_credentials(db_path)
    if not creds.get("steamLoginSecure"):
        return []
    ensure_game_radar_tables(db_path)
    owned_res = fetch_steam_owned_ids(sess, creds)
    owned_apps, owned_pkgs = owned_res[0], owned_res[1]
    recent_probes = _load_recent_steam_probes(db_path)
    claimed: list[str] = []
    probes = 0
    cookies = {"steamLoginSecure": creds["steamLoginSecure"], "sessionid": creds.get("sessionid", "")}
    for it in items:
        if len(claimed) >= max_claims or probes >= max_probes:
            break
        if "steam" not in it.store.lower() and "steam" not in it.platform.lower():
            continue
        if "·" in (it.platform or ""):
            continue
        if it.giveaway_key in recent_probes:
            continue
        url = it.claim_url or ""
        m_app = re.search(r"store\.steampowered\.com/app/(\d+)", url)
        m_sub = re.search(r"store\.steampowered\.com/sub/(\d+)", url)
        if m_app:
            target_id, kind = m_app.group(1), "app"
            if target_id in owned_apps:
                continue
        elif it.giveaway_key.startswith("steam_app:") and it.giveaway_key.split(":", 1)[1].isdigit():
            target_id, kind = it.giveaway_key.split(":", 1)[1], "app"
            if target_id in owned_apps:
                continue
        elif m_sub:
            target_id, kind = m_sub.group(1), "sub"
            if target_id in owned_pkgs:
                continue
        else:
            continue
        try:
            claim_id = target_id
            req_sid = creds.get("sessionid", "")
            if kind == "app":
                probes += 1
                r_page = sess.get(f"https://store.steampowered.com/app/{target_id}/", cookies=cookies, timeout=15)
                if r_page.status_code in (429, 403):
                    logger.warning(f"Steam probe circuit breaker (HTTP {r_page.status_code})")
                    break
                if r_page.status_code != 200:
                    _mark_steam_probe(it.giveaway_key, f"http_{r_page.status_code}", db_path)
                    continue
                req_sid = (getattr(r_page, "cookies", None) or {}).get("sessionid") or req_sid
                if "already in your steam library" in r_page.text.lower():
                    _mark_steam_probe(it.giveaway_key, "owned", db_path)
                    continue
                m_sub_id = re.search(r"AddFreeLicense\(\s*(\d+)", r_page.text)
                if not m_sub_id:
                    _mark_steam_probe(it.giveaway_key, "no_add_btn", db_path)
                    time.sleep(random.uniform(0.7, 1.5))
                    continue
                claim_id = m_sub_id.group(1)
            r = sess.post(
                f"https://store.steampowered.com/freelicense/addfreelicense/{claim_id}",
                data={"ajax": "true", "sessionid": req_sid},
                headers={
                    "Referer": f"https://store.steampowered.com/{kind}/{target_id}/",
                    "Origin": "https://store.steampowered.com",
                },
                cookies={"steamLoginSecure": creds["steamLoginSecure"], "sessionid": req_sid},
                timeout=15,
            )
            ok_claim, is_rl = _is_steam_claim_success(r.status_code, r.text)
            if is_rl:
                logger.warning(f"Steam auto-claim circuit breaker triggered (HTTP {r.status_code})")
                break
            if ok_claim:
                claimed.append(f"{it.title} ({kind}/{target_id})")
                _mark_steam_probe(it.giveaway_key, "claimed", db_path)
                time.sleep(random.uniform(2.0, 4.0))
            else:
                _mark_steam_probe(it.giveaway_key, "declined", db_path)
                time.sleep(random.uniform(0.8, 1.6))
        except Exception as exc:
            logger.debug(f"Steam claim probe error for {it.title}: {exc}")
    return claimed


def auto_claim_epic_items(sess, items: list[FreeGameItem], db_path=DEFAULT_DB_PATH) -> tuple[list[str], bool]:
    """Checks saved Epic session for active freebies; Epic web checkout enforces hCaptcha/Talon so headless bypass is skipped."""
    creds = load_epic_credentials(db_path)
    if not creds.get("cookies"):
        return [], False
    has_active = any(it.namespace and it.offer_id for it in items)
    return [], has_active


def _make_http_session():
    from curl_cffi import requests as cffi_requests
    return cffi_requests.Session(impersonate="chrome")


def fetch_epic_free_games(sess) -> list[FreeGameItem]:
    """Fetches Epic Games free promos across IN, US, DE, JP (read-only)."""
    items: list[FreeGameItem] = []
    seen_gids: set[str] = set()
    for cc in ("IN", "US", "DE", "JP"):
        url_api = (
            f"https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions"
            f"?locale=en-US&country={cc}&allowCountries={cc}"
        )
        try:
            r = sess.get(url_api, timeout=15)
            if r.status_code != 200:
                continue
            elements = (r.json().get("data") or {}).get("Catalog", {}).get("searchStore", {}).get("elements") or []
            for el in elements:
                price = ((el.get("price") or {}).get("totalPrice")) or {}
                raw_dp = price.get("discountPrice")
                if raw_dp is None or int(raw_dp) != 0:
                    continue
                promos = ((el.get("promotions") or {}).get("promotionalOffers")) or []
                now_iso = datetime.now(timezone.utc).isoformat()
                active_offer = None
                for block in promos:
                    for offer in (block.get("promotionalOffers") or []):
                        sd = str(offer.get("startDate") or "")
                        ed = str(offer.get("endDate") or "")
                        if (not sd or sd <= now_iso) and (not ed or now_iso <= ed):
                            active_offer = offer
                            break
                    if active_offer:
                        break
                if not active_offer:
                    continue
                slug = el.get("productSlug") or el.get("urlSlug") or ""
                mappings = (el.get("catalogNs") or {}).get("mappings") or []
                if not slug and mappings:
                    slug = mappings[0].get("pageSlug") or ""
                title = str(el.get("title") or "Epic Free Game")
                orig_fmt = str(((price.get("fmtPrice") or {}).get("originalPrice")) or "Paid")
                end_dt = str(active_offer.get("endDate") or "")[:10] or "Limited Time"
                url = f"https://store.epicgames.com/en-US/p/{slug}" if slug else "https://store.epicgames.com/en-US/free-games"
                gid = str(el.get("id") or slug or title)
                if gid in seen_gids:
                    continue
                seen_gids.add(gid)
                items.append(
                    FreeGameItem(
                        giveaway_key=f"epic:{gid}",
                        title=title,
                        platform="PC (Epic)" if cc == "IN" else f"PC (Epic · {cc})",
                        store="Epic Games Store",
                        worth=orig_fmt,
                        end_date=end_dt,
                        claim_url=url,
                        namespace=str(el.get("namespace") or ""),
                        offer_id=str(el.get("id") or ""),
                    )
                )
        except Exception as exc:
            logger.debug(f"Epic promo fetch note ({cc}): {exc}")
    return items


def _epic_proxy_candidates() -> list[dict[str, str] | None]:
    warp_proxy = os.getenv("WARP_SOCKS_PROXY", "socks5h://127.0.0.1:40000").strip()
    out: list[dict[str, str] | None] = []
    if warp_proxy:
        out.append({"https": warp_proxy, "http": warp_proxy})
    out.append(None)
    return out


def fetch_epic_full_free_catalog(sess, pages: int = 3) -> list[FreeGameItem]:
    """Fetches ₹0 / $0.00 Epic Games Store base-game catalog via GraphQL searchStore (WARP -> direct fallback)."""
    items: list[FreeGameItem] = []
    q = (
        "query searchStoreQuery($allowCountries: String, $category: String, $count: Int, $country: String!, $locale: String, $priceRange: String, $start: Int) {"
        "  Catalog {"
        "    searchStore(allowCountries: $allowCountries, category: $category, count: $count, country: $country, locale: $locale, priceRange: $priceRange, start: $start) {"
        "      elements { id namespace title productSlug urlSlug catalogNs { mappings(pageType: \"productHome\") { pageSlug } } price(country: $country) { totalPrice { discountPrice } } }"
        "    }"
        "  }"
        "}"
    )
    for page in range(pages):
        r = None
        for px in _epic_proxy_candidates():
            try:
                kw: dict[str, Any] = {
                    "json": {
                        "query": q,
                        "variables": {
                            "allowCountries": "IN",
                            "category": "games/edition/base",
                            "count": 40,
                            "country": "IN",
                            "locale": "en-US",
                            "priceRange": "[,0]",
                            "start": page * 40,
                        },
                    },
                    "timeout": 15,
                }
                if px:
                    kw["proxies"] = px
                resp = sess.post("https://store.epicgames.com/graphql", **kw)
                if resp.status_code == 200:
                    r = resp
                    break
            except Exception as exc:
                logger.debug(f"Epic free catalog note (page={page}): {exc}")
        if r is None:
            break
        try:
            elements = (r.json().get("data") or {}).get("Catalog", {}).get("searchStore", {}).get("elements") or []
            if not elements:
                break
            for el in elements:
                price = ((el.get("price") or {}).get("totalPrice")) or {}
                raw_dp = price.get("discountPrice")
                if raw_dp is None or int(raw_dp) != 0:
                    continue
                slug = el.get("productSlug") or el.get("urlSlug") or ""
                mappings = (el.get("catalogNs") or {}).get("mappings") or []
                if not slug and mappings:
                    slug = mappings[0].get("pageSlug") or ""
                gid = str(el.get("id") or slug or el.get("title") or "")
                title = str(el.get("title") or "Epic Free Game")
                if not gid:
                    continue
                items.append(
                    FreeGameItem(
                        giveaway_key=f"epic_cat:{gid}",
                        title=title,
                        platform="PC (Epic Free)",
                        store="Epic Games Store",
                        worth="FREE (₹0)",
                        end_date="Free Catalog",
                        claim_url=f"https://store.epicgames.com/en-US/p/{slug}" if slug else "https://store.epicgames.com/en-US/free-games",
                        namespace=str(el.get("namespace") or ""),
                        offer_id=str(el.get("id") or ""),
                    )
                )
        except Exception as exc:
            logger.debug(f"Epic free catalog parse note (page={page}): {exc}")
            break
    return items


def fetch_epic_android_free_games(sess) -> list[FreeGameItem]:
    """Fetches Epic Games Mobile/Android weekly Free Games & Free-to-Play drops (WARP -> direct fallback)."""
    items: list[FreeGameItem] = []
    url = "https://egs-platform-service.store.epicgames.com/api/v2/public/discover/home?count=10&country=IN&locale=en&platform=android&start=0&store=EGS"
    r = None
    for px in _epic_proxy_candidates():
        try:
            kw: dict[str, Any] = {"timeout": 15}
            if px:
                kw["proxies"] = px
            resp = sess.get(url, **kw)
            if resp.status_code == 200:
                r = resp
                break
        except Exception as exc:
            logger.debug(f"Epic Android fetch note: {exc}")
    if r is None:
        return items
    try:
        for blk in (r.json().get("data") or []):
            blk_title = str(blk.get("title") or "")
            blk_l = blk_title.lower()
            if "free" not in blk_l or "drm-free" in blk_l:
                continue
            is_weekly = blk_l == "free games"
            for o in (blk.get("offers") or []):
                c = o.get("content") or {}
                title = str(c.get("title") or "").strip()
                slug = str(((c.get("mapping") or {}).get("slug")) or "").strip()
                if not title or not slug:
                    continue
                items.append(
                    FreeGameItem(
                        giveaway_key=f"epic_android:{slug}",
                        title=title,
                        platform="Android (Epic Mobile)",
                        store="Epic Games Mobile" if is_weekly else "Epic Android F2P",
                        worth="FREE Promo" if is_weekly else "Free-to-Play",
                        end_date="Weekly Drop" if is_weekly else "Always Free",
                        claim_url=f"https://store.epicgames.com/en-US/p/{slug}",
                    )
                )
    except Exception as exc:
        logger.debug(f"Epic Android parse note: {exc}")
    return items


def fetch_gamerpower_free_games(sess) -> list[FreeGameItem]:
    items: list[FreeGameItem] = []
    seen_ids: set[str] = set()
    for url in (GAMERPOWER_GAMES_URL, GAMERPOWER_ANDROID_URL, GAMERPOWER_DLC_URL):
        try:
            r = sess.get(url, timeout=15)
            if r.status_code != 200:
                continue
            data = r.json()
            if not isinstance(data, list):
                continue
            for g in data:
                plat = str(g.get("platforms") or "")
                plat_l = plat.lower()
                if not any(k in plat_l for k in ("steam", "epic", "android", "pc", "gog", "itch")):
                    continue
                gid = str(g.get("id") or g.get("title"))
                if gid in seen_ids:
                    continue
                seen_ids.add(gid)
                store = (
                    "Steam" if "steam" in plat_l else
                    "Epic Games" if "epic" in plat_l else
                    "Android" if "android" in plat_l else
                    "GOG" if "gog" in plat_l else "PC"
                )
                items.append(
                    FreeGameItem(
                        giveaway_key=f"gp:{gid}",
                        title=str(g.get("title") or "Free Game"),
                        platform=plat or store,
                        store=store,
                        worth=str(g.get("worth") or "Free"),
                        end_date=str(g.get("end_date") or "Limited")[:10],
                        claim_url=str(g.get("open_giveaway_url") or ""),
                    )
                )
        except Exception as exc:
            logger.debug(f"GamerPower fetch note ({url}): {exc}")
    return items


def fetch_gog_free_catalog(sess) -> list[FreeGameItem]:
    """Fetches ₹0 / Free games & packs from GOG official catalog API."""
    items: list[FreeGameItem] = []
    try:
        r = sess.get(
            "https://catalog.gog.com/v1/catalog?limit=24&price=between:0,0&order=desc:trending&productType=in:game,pack&countryCode=IN&currencyCode=INR",
            timeout=15,
        )
        if r.status_code != 200:
            return items
        for p in (r.json().get("products") or []):
            gid = str(p.get("id") or p.get("slug") or "")
            title = str(p.get("title") or "GOG Free Game").strip()
            slug = str(p.get("slug") or "").strip()
            if not gid or not slug:
                continue
            items.append(
                FreeGameItem(
                    giveaway_key=f"gog:{gid}",
                    title=title,
                    platform="PC (GOG)",
                    store="GOG",
                    worth="FREE (₹0)",
                    end_date="Free on GOG",
                    claim_url=f"https://www.gog.com/en/game/{slug}",
                )
            )
    except Exception as exc:
        logger.debug(f"GOG catalog note: {exc}")
    return items


def fetch_itch_100_off_sales(sess) -> list[FreeGameItem]:
    """Fetches 100%-off paid-to-free indie games from Itch.io per-card (no cross-card greedy regex)."""
    items: list[FreeGameItem] = []
    try:
        r = sess.get("https://itch.io/games/on-sale", timeout=15)
        if r.status_code != 200:
            return items
        for card in r.text.split('class="game_cell '):
            if 'sale_tag">-100%<' not in card:
                continue
            m = re.search(
                r'<a[^>]+href="(https://[^"]+\.itch\.io/[^"]+)"[^>]*class="title[^"]*"[^>]*>([^<]+)</a>',
                card,
            )
            if not m:
                continue
            url, title = m.group(1).strip(), html.unescape(m.group(2).strip())
            items.append(
                FreeGameItem(
                    giveaway_key=f"itch:{url[:120]}",
                    title=title,
                    platform="PC (Itch.io)",
                    store="Itch.io",
                    worth="100% OFF",
                    end_date="Limited Sale",
                    claim_url=url,
                )
            )
    except Exception as exc:
        logger.debug(f"Itch.io sale note: {exc}")
    return items


def fetch_freetogame_pc(sess) -> list[FreeGameItem]:
    items: list[FreeGameItem] = []
    try:
        r = sess.get(FREETOGAME_PC_URL, timeout=15)
        if r.status_code != 200:
            return items
        data = r.json()
        if not isinstance(data, list):
            return items
        for g in data:
            gid = str(g.get("id") or g.get("title"))
            items.append(
                FreeGameItem(
                    giveaway_key=f"ftg:{gid}",
                    title=str(g.get("title") or "Free PC Game"),
                    platform=str(g.get("platform") or "PC"),
                    store=str(g.get("genre") or "FreeToGame PC"),
                    worth="Free-to-Play",
                    end_date="Always Free",
                    claim_url=str(g.get("game_url") or ""),
                )
            )
    except Exception as exc:
        logger.debug(f"FreeToGame fetch note: {exc}")
    return items


def _get_bot_token() -> str:
    for k in ("DEVI_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "KIND_DOC_BOT_TOKEN"):
        v = os.getenv(k, "").strip().strip('"').strip("'")
        if v:
            return v
    env_p = DEFAULT_DB_PATH.parent / ".env"
    if env_p.is_file():
        for raw in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in raw and not raw.strip().startswith("#"):
                k, v = raw.split("=", 1)
                if k.strip() in ("DEVI_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "KIND_DOC_BOT_TOKEN"):
                    val = v.strip().strip('"').strip("'")
                    if val:
                        return val
    return ""


def _resolve_game_hq_topic(token: str, hq_chat_id: int, db_path=DEFAULT_DB_PATH) -> int | None:
    try:
        with sqlite_session(db_path, timeout=15.0) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS telegram_hq_system_topics ("
                "topic_key TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, "
                "topic_id INTEGER NOT NULL, topic_title TEXT, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            row = conn.execute(
                "SELECT topic_id FROM telegram_hq_system_topics WHERE topic_key = 'free_games_radar' AND chat_id = ?",
                (int(hq_chat_id),),
            ).fetchone()
            if row and row[0]:
                return int(row[0])
    except Exception:
        pass

    try:
        payload = json.dumps(
            {"chat_id": int(hq_chat_id), "name": "🎮 Free Games Radar (PC & Android)", "icon_color": 9367192}
        ).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/createForumTopic",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            if resp.status == 200:
                tid = (json.loads(resp.read().decode("utf-8")).get("result") or {}).get("message_thread_id")
                if tid:
                    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
                        conn.execute(
                            "INSERT OR REPLACE INTO telegram_hq_system_topics "
                            "(topic_key, chat_id, topic_id, topic_title, updated_at) "
                            "VALUES ('free_games_radar', ?, ?, '🎮 Free Games Radar (PC & Android)', CURRENT_TIMESTAMP)",
                            (int(hq_chat_id), int(tid)),
                        )
                        conn.commit()
                    return int(tid)
    except Exception:
        pass
    return None


def _resolve_games_hub_target(topic_key: str, db_path=DEFAULT_DB_PATH) -> tuple[int, int | None]:
    """Resolves (chat_id, topic_id) for the dedicated Games & Enrollers Hub topic_key."""
    try:
        with sqlite_session(db_path, timeout=15.0) as conn:
            row = conn.execute(
                "SELECT chat_id, topic_id FROM telegram_hq_system_topics WHERE topic_key = ? LIMIT 1",
                (topic_key,),
            ).fetchone()
            if row and row[0] and row[1]:
                return int(row[0]), int(row[1])
    except Exception:
        pass
    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
    return hq_id, None


def _topic_key_for_item(item: FreeGameItem) -> str:
    gk = (item.giveaway_key or "").lower()
    st = (item.store or "").lower()
    pl = (item.platform or "").lower()
    if gk.startswith("epic") or "epic" in st or "epic" in pl:
        return "games_hub_epic"
    if gk.startswith("steam") or "steam" in st or "steam" in pl:
        return "games_hub_steam"
    if "android" in st or "android" in pl:
        return "games_hub_android"
    return "games_hub_other"


def _send_game_alert(item: FreeGameItem, db_path=DEFAULT_DB_PATH) -> None:
    token = _get_bot_token()
    if not token:
        return
    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
    text = (
        f"🎮 <b>FREE GAME ALERT ({html.escape(item.store)})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🕹️ <b>Title:</b> <b>{html.escape(item.title)}</b>\n"
        f"💻 <b>Platform:</b> <code>{html.escape(item.platform)}</code>\n"
        f"💰 <b>Original Worth:</b> <code>{html.escape(item.worth)}</code> ➔ <b>FREE ✅</b>\n"
        f"⏳ <b>Ends:</b> <code>{html.escape(item.end_date)}</code>"
    )
    buttons: list[list[dict[str, str]]] = []
    if item.claim_url:
        buttons.append([{"text": "🎁 Open Store Page", "url": item.claim_url}])
    if item.namespace and item.offer_id:
        checkout_url = f"https://store.epicgames.com/purchase?offers=1-{item.namespace}-{item.offer_id}"
        buttons.append([{"text": "⚡ Direct Checkout (If Unowned)", "url": checkout_url}])
    kb = {"inline_keyboard": buttons} if buttons else None

    def _post(chat_id: int, thread_id: int | None = None) -> None:
        body: dict[str, Any] = {
            "chat_id": int(chat_id),
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
        if thread_id:
            body["message_thread_id"] = int(thread_id)
        if kb:
            body["reply_markup"] = kb
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12):
                pass
        except Exception:
            pass

    hub_cid, hub_tid = _resolve_games_hub_target(_topic_key_for_item(item), db_path=db_path)
    if hub_tid:
        _post(hub_cid, thread_id=hub_tid)
    else:
        tid = _resolve_game_hq_topic(token, hq_id, db_path=db_path)
        if tid:
            _post(hq_id, thread_id=tid)
    for adm in ADMIN_IDS:
        _post(adm)


def _send_batch_game_digest(items: list[FreeGameItem], db_path=DEFAULT_DB_PATH) -> None:
    """Routes bulk game drops cleanly into per-category topics inside Games & Enrollers Hub."""
    token = _get_bot_token()
    if not token or not items:
        return
    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)

    def _post(chat_id: int, msg_text: str, thread_id: int | None = None) -> None:
        body: dict[str, Any] = {
            "chat_id": int(chat_id),
            "text": msg_text[:4000],
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if thread_id:
            body["message_thread_id"] = int(thread_id)
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12):
                pass
        except Exception:
            pass

    grouped: dict[str, list[FreeGameItem]] = {}
    for it in items:
        grouped.setdefault(_topic_key_for_item(it), []).append(it)

    for tkey, grp in grouped.items():
        rows = [
            f"• <a href=\"{html.escape(it.claim_url)}\"><b>{html.escape(it.title[:55])}</b></a> "
            f"[<code>{html.escape(it.store)}</code> · {html.escape(it.worth)}]"
            for it in grp[:15]
        ]
        extra = f"\n<i>...and {len(grp) - 15} more indexed in SQLite!</i>" if len(grp) > 15 else ""
        text = (
            f"🎮 <b>NEW FREE DROPS — {len(grp)} ITEMS</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            + "\n".join(rows)
            + extra
        )
        hub_cid, hub_tid = _resolve_games_hub_target(tkey, db_path=db_path)
        if hub_tid:
            _post(hub_cid, text, thread_id=hub_tid)
        else:
            tid = _resolve_game_hq_topic(token, hq_id, db_path=db_path)
            if tid:
                _post(hq_id, text, thread_id=tid)

    # Single compact summary to Admin DMs
    dm_rows = [
        f"• <a href=\"{html.escape(it.claim_url)}\"><b>{html.escape(it.title[:50])}</b></a> [<code>{html.escape(it.store)}</code>]"
        for it in items[:12]
    ]
    dm_text = f"🎮 <b>FREE GAMES RADAR — {len(items)} NEW GAMES FOUND!</b>\n" + "\n".join(dm_rows)
    for adm in ADMIN_IDS:
        _post(adm, dm_text)


def _send_game_radar_run_report(
    discovered_items: list[FreeGameItem],
    new_items: list[FreeGameItem],
    steam_claimed: list[str],
    epic_status: dict[str, Any],
    steam_logged_in: bool,
    db_path=DEFAULT_DB_PATH,
    *,
    epic_claimed: list[str] | None = None,
    epic_captcha: int = 0,
    duration_sec: int = 0,
    source_counts: dict[str, int] | None = None,
) -> None:
    """Sends a full, zero-truncation executive 4h & Daily Games Summary to Hub #3 + Admin DMs."""
    token = _get_bot_token()
    if not token:
        return
    from devi.operator.session_watchdog import format_watchdog_status_lines, send_telegram_html_chunks

    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    next_ist = now_ist + timedelta(hours=4)
    stats = get_game_radar_stats(db_path=db_path)
    stores = stats.get("stores") or {}
    steam_acc = stats.get("steam_account") or "Not linked"
    epic_acc = epic_status.get("account_name") or stats.get("epic_account") or "Not linked"
    epic_ok = bool(epic_status.get("logged_in"))
    dur_str = f"{duration_sec // 60}m {duration_sec % 60}s" if duration_sec >= 60 else f"{duration_sec}s"
    epic_c_list = epic_claimed or []

    asf_line = "  • <b>ASF IPC</b>: <code>unavailable</code>"
    try:
        from devi.operator.steam_enroller import get_asf_ipc_status
        asf = get_asf_ipc_status()
        if asf.get("online"):
            asf_line = f"  • <b>ASF IPC</b>: 🟢 <code>v{html.escape(str(asf.get('version', '')))} ({asf.get('memory_mb', 0)} MB · {html.escape(str(asf.get('build_variant', '')))})</code>"
        else:
            asf_line = "  • <b>ASF IPC</b>: ⚪ <code>offline</code>"
    except Exception:
        pass

    watchdog_lines = "\n".join(format_watchdog_status_lines(db_path=db_path))

    # Full breakdown of sources scanned in this run
    if source_counts:
        src_line = " · ".join(f"{html.escape(k)}: <code>{v}</code>" for k, v in sorted(source_counts.items()))
    else:
        counts_map: dict[str, int] = {}
        for it in discovered_items:
            p = (it.store or "Other").strip()
            counts_map[p] = counts_map.get(p, 0) + 1
        src_line = " · ".join(f"{html.escape(k)}: <code>{v}</code>" for k, v in sorted(counts_map.items())) or "None"

    # ALL active Epic paid-to-free drops (no [:5] cap!)
    epic_active = [it for it in discovered_items if it.giveaway_key.startswith("epic:")]
    epic_lines = (
        "\n".join(
            f"  • <a href=\"{html.escape(it.claim_url)}\"><b>{html.escape(it.title)}</b></a> "
            f"(<code>{html.escape(it.worth)}</code> · Ends <code>{html.escape(it.end_date)}</code>)"
            for it in epic_active
        )
        if epic_active
        else "  • <i>No active paid-to-free Epic drops right now</i>"
    )

    # Full list of newly claimed games this run
    run_claimed_lines = (
        "\n".join(f"  • ✅ <b>{html.escape(t)}</b>" for t in steam_claimed)
        if steam_claimed
        else "  • <i>0 new auto-claims in this cycle (all live promos checked)</i>"
    )

    # Full list of ALL games auto-claimed today (IST)
    claimed_today_detail = stats.get("recent_claimed_detail") or []
    claimed_block = (
        "\n".join(
            f"  • ✅ <b>{html.escape(row['title'])}</b> [<code>{html.escape(row['store'] or 'Store')}</code>]"
            for row in claimed_today_detail
        )
        if claimed_today_detail
        else "  • <i>No auto-claims yet today — 24×7 Steam, Epic, GOG &amp; IndieGala watch active!</i>"
    )

    # Full list of new promo discoveries in this run (if reasonable count <= 40 show all; else group clearly)
    new_promo = [it for it in new_items if not it.giveaway_key.startswith("ftg:")]
    new_block_lines: list[str] = []
    if new_promo:
        new_block_lines.append(f"\n🆕 <b>New Freebies Discovered This Run ({len(new_promo)})</b>")
        for it in new_promo:
            if it.claim_url.startswith(("http://", "https://")):
                new_block_lines.append(
                    f"  • <a href=\"{html.escape(it.claim_url)}\">{html.escape(it.title)}</a> "
                    f"[<code>{html.escape(it.store)}</code> · <code>{html.escape(it.platform)}</code>]"
                )
            else:
                new_block_lines.append(f"  • {html.escape(it.title)} [<code>{html.escape(it.store)}</code>]")
    new_block = "\n".join(new_block_lines)

    text = (
        f"🎮 <b>FREE GAMES RADAR — FULL 4H &amp; DAILY REPORT</b>\n"
        f"📅 <code>{now_ist.strftime('%A, %d %B %Y | %I:%M %p IST')}</code> | ⏱️ <code>{dur_str}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔐 <b>All Linked Accounts Watchdog (5/5)</b>\n"
        f"{watchdog_lines}\n"
        f"{asf_line}\n\n"
        f"📊 <b>This Run Full Telemetry</b>\n"
        f"  • <b>Steam Live</b>   : {'🟢' if steam_logged_in else '🔴'} <code>{html.escape(steam_acc)}</code> | <b>Epic Live</b>: {'🟢' if epic_ok else '⚠️'} <code>{html.escape(epic_acc)}</code>\n"
        f"  • <b>Scanned</b>      : <code>{len(discovered_items)}</code> | <b>New Found</b>: <code>{len(new_items)}</code>\n"
        f"  • <b>Auto-Claimed</b> : Steam <code>{len(steam_claimed) - len(epic_c_list)}</code> · Epic <code>{len(epic_c_list)}</code> · Captcha-Gated <code>{epic_captcha}</code>\n"
        f"  • <b>By Source</b>    : {src_line}\n\n"
        f"📈 <b>Today (IST) &amp; Lifetime Totals</b>\n"
        f"  • <b>Today (IST)</b>  : <code>+{stats['today_discovered']}</code> new found | <code>✅ {stats['today_claimed']}</code> auto-enrolled\n"
        f"  • <b>Lifetime</b>     : <code>📦 {stats['total_tracked']}</code> tracked | <code>🏆 {stats['total_claimed']}</code> enrolled | <code>🔄 {stats['total_runs']}</code> runs\n"
        f"  • <b>Lifetime Store</b>: Epic <code>{stores.get('Epic', 0)}</code> · Steam <code>{stores.get('Steam', 0)}</code> · Android <code>{stores.get('Android', 0)}</code> · Other <code>{stores.get('Other', 0)}</code>\n\n"
        f"🎁 <b>Active Epic Paid-to-Free Drops ({len(epic_active)})</b>\n"
        f"{epic_lines}\n\n"
        f"⚡ <b>Claimed In This Run ({len(steam_claimed)})</b>\n"
        f"{run_claimed_lines}\n\n"
        f"🏆 <b>All Auto-Enrolled Games Today ({len(claimed_today_detail)})</b>\n"
        f"{claimed_block}\n"
        f"{new_block}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⏭️ <b>Next 4h Scan</b>: <code>{next_ist.strftime('%A, %d %b | %I:%M %p IST')}</code> · <i>Kind Doctor Mission Control</i>"
    )

    hub_cid, hub_tid = _resolve_games_hub_target("games_hub_summary", db_path=db_path)
    tid = hub_tid or _resolve_game_hq_topic(token, hq_id, db_path=db_path)
    target_chat = hub_cid if hub_tid else hq_id
    targets = [(target_chat, tid)] + [(a, None) for a in ADMIN_IDS]
    send_telegram_html_chunks(
        targets,
        text,
        token=token,
        header_prefix="🎮 <b>FREE GAMES RADAR — FULL REPORT</b>",
    )


def run_game_radar_sync(notify_telegram: bool = True, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    run_started_t = time.monotonic()
    ensure_game_radar_tables(db_path)
    sess = _make_http_session()
    try:
        from concurrent.futures import ThreadPoolExecutor

        fetchers = [
            lambda: fetch_epic_free_games(sess),
            lambda: fetch_epic_full_free_catalog(sess, pages=3),
            lambda: fetch_epic_android_free_games(sess),
            lambda: fetch_steam_100_off_specials(sess),
            lambda: fetch_steam_free_games_catalog(sess),
            lambda: fetch_gog_free_catalog(sess),
            lambda: fetch_itch_100_off_sales(sess),
            lambda: fetch_cheapshark_free_deals(sess),
            lambda: fetch_gamerpower_free_games(sess),
            lambda: fetch_freetogame_pc(sess),
        ]
        discovered: list[FreeGameItem] = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(fn) for fn in fetchers]
            for fut in futs:
                try:
                    discovered.extend(fut.result() or [])
                except Exception as exc:
                    logger.debug(f"Game radar fetcher error: {exc}")

        with sqlite_session(db_path, timeout=20.0, read_only=True) as conn:
            seen = {r[0] for r in conn.execute("SELECT giveaway_key FROM game_freebies_history").fetchall()}
            already_claimed = {r[0] for r in conn.execute("SELECT giveaway_key FROM game_claimed_history").fetchall()}

        new_items = []
        seen_new_keys: set[str] = set()
        for it in discovered:
            if it.giveaway_key not in seen and it.giveaway_key not in seen_new_keys:
                seen_new_keys.add(it.giveaway_key)
                new_items.append(it)
        claim_candidates = [
            it for it in discovered
            if not it.giveaway_key.startswith("ftg:")
            and it.giveaway_key not in already_claimed
            and f"steam_claimed:{it.title}" not in already_claimed
        ]
        title_to_item = {it.title: it for it in claim_candidates}
        steam_creds = load_steam_credentials(db_path)
        steam_logged_in = False
        steam_transient = False
        if steam_creds.get("steamLoginSecure"):
            steam_logged_in = fetch_steam_owned_ids(sess, steam_creds)[2]
            if not steam_logged_in:
                try:
                    from devi.operator.steam_enroller import refresh_steam_access_token
                    ok_ref, ref_msg = refresh_steam_access_token(sess, db_path=db_path)
                    if ok_ref:
                        steam_creds = load_steam_credentials(db_path)
                        steam_logged_in = fetch_steam_owned_ids(sess, steam_creds)[2]
                        logger.info(f"Auto-refreshed Steam web cookies via jwt/refresh (live_auth={steam_logged_in})")
                    elif any(k in str(ref_msg).lower() for k in ("timeout", "connection", "network", "unreachable")):
                        steam_transient = True
                except Exception as exc:
                    logger.debug(f"Steam jwt/refresh auto-rotation note: {exc}")
                    steam_transient = True
        steam_claimed = auto_claim_steam_items(sess, claim_candidates, db_path=db_path, max_claims=12, max_probes=30) if (claim_candidates and steam_logged_in) else []
        epic_status = check_epic_session_live(sess, db_path=db_path)
        try:
            from devi.operator.session_watchdog import report_session_state
            if not steam_creds.get("steamLoginSecure"):
                report_session_state("steam", "not_linked", db_path=db_path, notify_telegram=notify_telegram)
            elif steam_logged_in:
                report_session_state("steam", "active", account_name=steam_creds.get("account_name", ""), db_path=db_path, notify_telegram=notify_telegram)
            elif steam_transient:
                report_session_state("steam", "transient", db_path=db_path, notify_telegram=notify_telegram)
            else:
                report_session_state("steam", "expired", account_name=steam_creds.get("account_name", ""), reason="Steam session & jwt/refresh expired or rejected", db_path=db_path, notify_telegram=notify_telegram)

            if epic_status.get("not_linked"):
                report_session_state("epic", "not_linked", db_path=db_path, notify_telegram=notify_telegram)
            elif epic_status.get("logged_in"):
                report_session_state("epic", "active", account_name=epic_status.get("account_name", ""), db_path=db_path, notify_telegram=notify_telegram)
            elif epic_status.get("transient"):
                report_session_state("epic", "transient", db_path=db_path, notify_telegram=notify_telegram)
            else:
                report_session_state("epic", "expired", account_name=epic_status.get("account_name", ""), reason="Epic Games cookies expired or rejected", db_path=db_path, notify_telegram=notify_telegram)
        except Exception as exc:
            logger.debug(f"Session watchdog note (game_radar): {exc}")
        epic_candidates = [it for it in discovered if it.giveaway_key.startswith(("epic:", "epic_android:"))]
        epic_claimed, epic_captcha = auto_claim_epic_items(sess, epic_candidates, db_path=db_path)
        all_claimed = steam_claimed + epic_claimed
    finally:
        if hasattr(sess, "close"):
            try:
                sess.close()
            except Exception:
                pass
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        for it in new_items:
            conn.execute(
                "INSERT OR IGNORE INTO game_freebies_history (giveaway_key, title, platform, store, worth, claim_url) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (it.giveaway_key, it.title[:200], it.platform[:80], it.store[:60], it.worth[:40], it.claim_url[:300]),
            )
        for c_title in steam_claimed:
            base_title = re.sub(r"\s+\((?:app|sub)/\d+\)$", "", c_title)
            matched_it = title_to_item.get(base_title)
            canon_key = matched_it.giveaway_key if matched_it else f"steam_claimed:{base_title}"
            c_url = matched_it.claim_url if matched_it else ""
            conn.execute(
                "INSERT OR IGNORE INTO game_claimed_history (giveaway_key, title, store, platform, claim_url) "
                "VALUES (?, ?, 'Steam', 'PC (Steam)', ?)",
                (canon_key, c_title[:200], c_url[:300]),
            )
        for c_title in epic_claimed:
            matched_it = title_to_item.get(c_title)
            canon_key = matched_it.giveaway_key if matched_it else f"epic_claimed:{c_title}"
            c_url = matched_it.claim_url if matched_it else ""
            conn.execute(
                "INSERT OR IGNORE INTO game_claimed_history (giveaway_key, title, store, platform, claim_url) "
                "VALUES (?, ?, 'Epic Games Store', 'PC (Epic)', ?)",
                (canon_key, c_title[:200], c_url[:300]),
            )
        conn.execute(
            "INSERT INTO game_radar_runs (discovered, new_found, steam_claimed, steam_logged_in, epic_logged_in) "
            "VALUES (?, ?, ?, ?, ?)",
            (len(discovered), len(new_items), len(all_claimed), int(steam_logged_in), int(bool(epic_status.get("logged_in")))),
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steam_probe_cache (
                giveaway_key TEXT PRIMARY KEY,
                status TEXT DEFAULT 'unclaimable',
                probed_at REAL NOT NULL
            )
            """
        )
        conn.commit()

    if notify_telegram and new_items:
        # Prioritize limited-time paid giveaways (Epic/GamerPower) individually if <=6, else send clean digest
        promo_items = [it for it in new_items if not it.giveaway_key.startswith("ftg:")]
        to_show = promo_items if promo_items else new_items
        if len(to_show) <= 6:
            for it in to_show:
                _send_game_alert(it, db_path=db_path)
        else:
            _send_batch_game_digest(to_show, db_path=db_path)

    if notify_telegram and steam_claimed:
        token = _get_bot_token()
        if token:
            from devi.operator.session_watchdog import send_telegram_html_chunks
            hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
            c_txt = (
                f"✅ <b>STEAM AUTO-CLAIMED TO LIBRARY ({len(steam_claimed)} Games)!</b>\n"
                + "\n".join(f"• <b>{html.escape(t)}</b>" for t in steam_claimed)
            )
            st_cid, st_tid = _resolve_games_hub_target("games_hub_steam", db_path=db_path)
            tid = st_tid or _resolve_game_hq_topic(token, hq_id, db_path=db_path)
            target_cid = st_cid if st_tid else hq_id
            send_telegram_html_chunks(
                [(target_cid, tid)] + [(a, None) for a in ADMIN_IDS],
                c_txt,
                token=token,
                header_prefix="✅ <b>STEAM AUTO-CLAIMED</b>",
            )

    if notify_telegram:
        _send_game_radar_run_report(
            discovered_items=discovered,
            new_items=new_items,
            steam_claimed=all_claimed,
            epic_status=epic_status,
            steam_logged_in=steam_logged_in,
            db_path=db_path,
            epic_claimed=epic_claimed,
            epic_captcha=epic_captcha,
            duration_sec=int(time.monotonic() - run_started_t),
        )

    return {
        "ok": True,
        "discovered": len(discovered),
        "new_alerts": len(new_items),
        "steam_claimed": len(steam_claimed),
        "epic_claimed": len(epic_claimed),
        "epic_captcha": epic_captcha,
        "steam_logged_in": steam_logged_in,
        "epic_logged_in": bool(epic_status.get("logged_in")),
        "epic_account": epic_status.get("account_name", ""),
        "stats": get_game_radar_stats(db_path=db_path),
        "new_titles": [it.title for it in new_items[:10]],
    }


async def run_game_radar_async(notify_telegram: bool = True, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    return await asyncio.to_thread(run_game_radar_sync, notify_telegram, db_path)


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    p = argparse.ArgumentParser(description="Kind Doctor Free Games Radar (Epic PC/Android + Steam)")
    p.add_argument("--run", action="store_true", help="Run free games scan and send Telegram alerts")
    args = p.parse_args()
    if args.run:
        print(json.dumps(run_game_radar_sync(notify_telegram=True), indent=2))

