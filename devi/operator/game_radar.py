"""
Free Games Radar (Epic Games PC & Android + Steam) with 1-Click Claim Links & SQLite Dedup.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass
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


def fetch_steam_100_off_specials(sess) -> list[FreeGameItem]:
    """Fetches live 100%-off limited-time Steam store specials."""
    items: list[FreeGameItem] = []
    try:
        r = sess.get(
            "https://store.steampowered.com/search/results/?query&maxprice=free&specials=1&cc=in&l=english&infinite=1",
            timeout=15,
        )
        if r.status_code != 200:
            return items
        html_txt = r.json().get("results_html") or ""
        for m in re.finditer(r'data-ds-appid="(\d+)"[^>]*>.*?<span class="title">([^<]+)</span>', html_txt, flags=re.S):
            appid, title = m.group(1), html.unescape(m.group(2).strip())
            items.append(
                FreeGameItem(
                    giveaway_key=f"steam_app:{appid}",
                    title=title,
                    platform="PC (Steam)",
                    store="Steam",
                    worth="100% OFF",
                    end_date="Limited Promo",
                    claim_url=f"https://store.steampowered.com/app/{appid}/",
                )
            )
    except Exception as exc:
        logger.debug(f"Steam specials scan note: {exc}")
    return items


def auto_claim_steam_items(sess, items: list[FreeGameItem], db_path=DEFAULT_DB_PATH) -> list[str]:
    """Auto-claims Steam free-to-keep app/sub licenses into the user's Steam library."""
    creds = load_steam_credentials(db_path)
    if not creds.get("steamLoginSecure"):
        return []
    claimed: list[str] = []
    cookies = {"steamLoginSecure": creds["steamLoginSecure"], "sessionid": creds.get("sessionid", "")}
    for it in items:
        if "steam" not in it.store.lower() and "steam" not in it.platform.lower():
            continue
        m_app = re.search(r"store\.steampowered\.com/app/(\d+)", it.claim_url or "")
        if not m_app and it.giveaway_key.startswith("steam_app:"):
            appid = it.giveaway_key.split(":", 1)[1]
        elif m_app:
            appid = m_app.group(1)
        else:
            continue
        try:
            r = sess.post(
                f"https://store.steampowered.com/freelicense/addfreelicense/{appid}",
                data={"ajax": "true", "sessionid": creds.get("sessionid", "")},
                headers={"Referer": f"https://store.steampowered.com/app/{appid}/", "Origin": "https://store.steampowered.com"},
                cookies=cookies,
                timeout=15,
            )
            if r.status_code == 200 and ('"success":1' in r.text or '"rgAddedPackages"' in r.text or "added" in r.text.lower()):
                claimed.append(f"{it.title} (app/{appid})")
        except Exception:
            pass
    return claimed


def _make_http_session():
    from curl_cffi import requests as cffi_requests
    return cffi_requests.Session(impersonate="chrome")


def fetch_epic_free_games(sess) -> list[FreeGameItem]:
    items: list[FreeGameItem] = []
    try:
        r = sess.get(EPIC_PROMO_URL, timeout=15)
        if r.status_code != 200:
            return items
        elements = (r.json().get("data") or {}).get("Catalog", {}).get("searchStore", {}).get("elements") or []
        for el in elements:
            price = ((el.get("price") or {}).get("totalPrice")) or {}
            if int(price.get("discountPrice", -1)) != 0:
                continue
            promos = ((el.get("promotions") or {}).get("promotionalOffers")) or []
            active_offer = None
            for block in promos:
                offers = block.get("promotionalOffers") or []
                if offers:
                    active_offer = offers[0]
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
            items.append(
                FreeGameItem(
                    giveaway_key=f"epic:{gid}",
                    title=title,
                    platform="PC (Epic)",
                    store="Epic Games Store",
                    worth=orig_fmt,
                    end_date=end_dt,
                    claim_url=url,
                )
            )
    except Exception as exc:
        logger.debug(f"Epic promo fetch note: {exc}")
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
                if k.strip() in ("DEVI_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN"):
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
    kb = {"inline_keyboard": [[{"text": "🎁 Claim Free Game Now", "url": item.claim_url}]]} if item.claim_url else None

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

    tid = _resolve_game_hq_topic(token, hq_id, db_path=db_path)
    if tid:
        _post(hq_id, thread_id=tid)
    for adm in ADMIN_IDS:
        _post(adm)


def _send_batch_game_digest(items: list[FreeGameItem], db_path=DEFAULT_DB_PATH) -> None:
    """Sends 1 clean summary card when >6 new games drop at once (prevents Telegram flood)."""
    token = _get_bot_token()
    if not token or not items:
        return
    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
    rows = []
    for it in items[:15]:
        rows.append(
            f"• <a href=\"{html.escape(it.claim_url)}\"><b>{html.escape(it.title[:55])}</b></a> "
            f"[<code>{html.escape(it.store)}</code> · {html.escape(it.worth)}]"
        )
    extra = f"\n<i>...and {len(items) - 15} more indexed in SQLite!</i>" if len(items) > 15 else ""
    text = (
        f"🎮 <b>FREE GAMES RADAR — {len(items)} NEW GAMES FOUND!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        + "\n".join(rows)
        + extra
    )

    def _post(chat_id: int, thread_id: int | None = None) -> None:
        body: dict[str, Any] = {
            "chat_id": int(chat_id),
            "text": text[:4000],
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

    tid = _resolve_game_hq_topic(token, hq_id, db_path=db_path)
    if tid:
        _post(hq_id, thread_id=tid)
    for adm in ADMIN_IDS:
        _post(adm)


def run_game_radar_sync(notify_telegram: bool = True, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_game_radar_tables(db_path)
    sess = _make_http_session()
    discovered = (
        fetch_epic_free_games(sess)
        + fetch_steam_100_off_specials(sess)
        + fetch_gamerpower_free_games(sess)
        + fetch_freetogame_pc(sess)
    )

    with sqlite_session(db_path, timeout=20.0) as conn:
        seen = {r[0] for r in conn.execute("SELECT giveaway_key FROM game_freebies_history").fetchall()}

    new_items = [it for it in discovered if it.giveaway_key not in seen]
    steam_claimed = auto_claim_steam_items(sess, new_items, db_path=db_path) if new_items else []
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        for it in new_items:
            conn.execute(
                "INSERT OR IGNORE INTO game_freebies_history (giveaway_key, title, platform, store, worth, claim_url) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (it.giveaway_key, it.title[:200], it.platform[:80], it.store[:60], it.worth[:40], it.claim_url[:300]),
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
            hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
            c_txt = "✅ <b>STEAM AUTO-CLAIMED TO LIBRARY!</b>\n" + "\n".join(f"• <b>{html.escape(t)}</b>" for t in steam_claimed[:15])
            tid = _resolve_game_hq_topic(token, hq_id, db_path=db_path)
            for cid, t_id in [(hq_id, tid)] + [(a, None) for a in ADMIN_IDS]:
                try:
                    body = {"chat_id": int(cid), "text": c_txt[:4000], "parse_mode": "HTML"}
                    if t_id:
                        body["message_thread_id"] = int(t_id)
                    req = urllib.request.Request(
                        f"https://api.telegram.org/bot{token}/sendMessage",
                        data=json.dumps(body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=10):
                        pass
                except Exception:
                    pass

    return {
        "ok": True,
        "discovered": len(discovered),
        "new_alerts": len(new_items),
        "steam_claimed": len(steam_claimed),
        "new_titles": [it.title for it in new_items[:10]],
    }


async def run_game_radar_async(notify_telegram: bool = True) -> dict[str, Any]:
    return await asyncio.to_thread(run_game_radar_sync, notify_telegram)


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    p = argparse.ArgumentParser(description="Kind Doctor Free Games Radar (Epic PC/Android + Steam)")
    p.add_argument("--run", action="store_true", help="Run free games scan and send Telegram alerts")
    args = p.parse_args()
    if args.run:
        print(json.dumps(run_game_radar_sync(notify_telegram=True), indent=2))

