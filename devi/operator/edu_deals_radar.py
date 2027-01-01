"""
Unified Legal Multi-Platform Freebies, Medical Courses, CME & eBooks Radar.

Covers (100% read-only official APIs/RSS/JSON + optional GOG claim endpoint):
- Games: IndieGala RSS, r/FreeGameFindings (Humble/Fanatical/Alienware/SteelSeries/Ubisoft/EA), GOG Giveaway claim
- Courses & Certs: Microsoft Learn Official Catalog JSON API, r/udemyfreebies.json
- Free Medical & Tech Books: NCBI Bookshelf RSS, r/FreeEBOOKS.json
- Smart Personalization Scoring (Medical/FMGE/USMLE/NEET-PG/Python/AI/Security + urgency/worth)
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session
from devi.operator.crypto_utils import decrypt_secret, encrypt_secret
from devi.operator.session_watchdog import (
    ADMIN_IDS,
    DEFAULT_GAMES_HUB_ID,
    format_watchdog_status_lines,
    get_all_session_health,
    get_telegram_bot_token,
    report_session_state,
    send_telegram_html_chunks,
)

logger = logging.getLogger("DEVI.EduDealsRadar")

INDIEGALA_SALE_RSS = "https://www.indiegala.com/store_games_rss?page=1&sale=true"
INDIEGALA_FREEBIES_URL = "https://freebies.indiegala.com/"
INDIEGALA_LIBRARY_URL = "https://www.indiegala.com/library"
MSLEARN_CATALOG_API = "https://learn.microsoft.com/api/catalog/?locale=en-us&type=modules,learningPaths,certifications"
NCBI_BOOKSHELF_RSS = "https://www.ncbi.nlm.nih.gov/books/rss/new/"
REDDIT_UDEMY_FREE_JSON = "https://www.reddit.com/r/udemyfreebies/new.json?limit=35"
REDDIT_FREE_EBOOKS_JSON = "https://www.reddit.com/r/FreeEBOOKS/new.json?limit=35"
GOG_CLAIM_URL = "https://www.gog.com/giveaway/claim"
GOG_USERDATA_URL = "https://embed.gog.com/userData.json"
_CAPTCHA_RE = re.compile(r"h-?captcha|turnstile|g-recaptcha|captcha-delivery", re.I)
_IG_RESERVED_SLUGS = frozenset({
    "css", "js", "static", "imgs", "login", "logout", "library", "giveaways",
    "store", "bundles", "showcase", "dev", "search", "page", "support", "terms",
    "privacy", "cookie", "about", "faq", "profile", "account", "cart", "checkout",
})

PRIORITY_TAGS = (
    "medical", "medicine", "clinical", "pharma", "pathology", "anatomy",
    "physiology", "surgery", "fmge", "usmle", "neet", "mbbs", "health", "fhir",
    "python", "ai", "llm", "machine learning", "security", "cyber", "fastapi", "rust", "docker",
)


@dataclass
class EduFreebieItem:
    item_key: str
    category: str  # "game_rss" | "course_cert" | "medical_book" | "ebook" | "udemy_feed"
    platform: str
    title: str
    url: str
    worth_usd: float = 0.0
    score: int = 0
    summary: str = ""


def score_freebie(title: str, category: str, worth_usd: float = 0.0) -> int:
    tl = (title or "").lower()
    sc = 10
    if category in ("medical_book", "course_cert"):
        sc += 25
    elif category == "game_rss":
        sc += 15
    hits = sum(1 for kw in PRIORITY_TAGS if kw in tl)
    sc += min(hits * 15, 60)
    if worth_usd >= 50:
        sc += 20
    elif worth_usd >= 10:
        sc += 10
    return sc


def ensure_edu_radar_tables(db_path=DEFAULT_DB_PATH) -> None:
    with sqlite_session(db_path, timeout=20.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS edu_freebies_history (
                item_key TEXT PRIMARY KEY,
                category TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                title TEXT DEFAULT '',
                url TEXT DEFAULT '',
                worth_usd REAL DEFAULT 0,
                score INTEGER DEFAULT 0,
                discovered_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS gog_auth_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                cookies_json_enc TEXT DEFAULT '',
                account_name TEXT DEFAULT '',
                updated_at REAL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS indiegala_auth_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                cookies_json_enc TEXT DEFAULT '',
                account_name TEXT DEFAULT '',
                updated_at REAL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS edu_claimed_history (
                item_key TEXT PRIMARY KEY,
                platform TEXT DEFAULT '',
                title TEXT DEFAULT '',
                url TEXT DEFAULT '',
                claimed_at REAL NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_edu_freebies_cat_at ON edu_freebies_history(category, discovered_at DESC)")
        conn.commit()


def save_gog_credentials(account_name: str, cookies: dict[str, str], db_path=DEFAULT_DB_PATH) -> bool:
    ensure_edu_radar_tables(db_path)
    enc = encrypt_secret(json.dumps(cookies or {}))
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            "INSERT INTO gog_auth_config (id, cookies_json_enc, account_name, updated_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET cookies_json_enc=excluded.cookies_json_enc, account_name=excluded.account_name, updated_at=excluded.updated_at",
            (enc, account_name.strip(), time.time()),
        )
        conn.commit()
    return True


def save_indiegala_credentials(account_name: str, cookies: dict[str, str], db_path=DEFAULT_DB_PATH) -> bool:
    ensure_edu_radar_tables(db_path)
    enc = encrypt_secret(json.dumps(cookies or {}))
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            "INSERT INTO indiegala_auth_config (id, cookies_json_enc, account_name, updated_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET cookies_json_enc=excluded.cookies_json_enc, account_name=excluded.account_name, updated_at=excluded.updated_at",
            (enc, account_name.strip(), time.time()),
        )
        conn.commit()
    return True


def _load_platform_cookies(table_name: str, db_path=DEFAULT_DB_PATH) -> tuple[str, dict[str, str]]:
    if table_name not in ("gog_auth_config", "indiegala_auth_config"):
        raise ValueError(f"Unsupported auth table: {table_name}")
    ensure_edu_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        row = conn.execute(f"SELECT account_name, cookies_json_enc FROM {table_name} WHERE id = 1").fetchone()
    if not row or not row[1]:
        return "", {}
    try:
        cookies = json.loads(decrypt_secret(row[1]))
        return str(row[0] or ""), (cookies if isinstance(cookies, dict) else {})
    except Exception:
        return str(row[0] or ""), {}


def check_gog_session_live(sess, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    acc_saved, cookies = _load_platform_cookies("gog_auth_config", db_path)
    if not cookies:
        return {"state": "not_linked", "logged_in": False, "account_name": ""}
    try:
        r = sess.get(GOG_USERDATA_URL, cookies=cookies, headers={"Referer": "https://www.gog.com/"}, timeout=15)
        if r.status_code in (401, 403):
            return {"state": "expired", "logged_in": False, "account_name": acc_saved, "reason": f"GOG userData HTTP {r.status_code}"}
        if r.status_code >= 500 or r.status_code == 429:
            return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"GOG HTTP {r.status_code}"}
        if r.status_code == 200 and r.text.strip().startswith("{"):
            data = r.json()
            uid = data.get("userId")
            uname = str(data.get("username") or acc_saved or "")
            if uid:
                return {"state": "active", "logged_in": True, "account_name": uname}
            return {"state": "expired", "logged_in": False, "account_name": acc_saved, "reason": "GOG userData returned logged-out payload"}
        return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"GOG unexpected HTTP {r.status_code}"}
    except Exception as exc:
        return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"GOG check error: {exc}"}


def attempt_gog_giveaway_claim(sess, db_path=DEFAULT_DB_PATH, *, notify_telegram: bool = True) -> dict[str, Any]:
    """Checks GOG session health and calls official GOG giveaway claim endpoint."""
    acc_saved, cookies = _load_platform_cookies("gog_auth_config", db_path)
    if not cookies:
        report_session_state("gog", "not_linked", db_path=db_path, notify_telegram=notify_telegram)
        return {"ok": False, "status": "not_linked"}

    live = check_gog_session_live(sess, db_path=db_path)
    report_session_state(
        "gog",
        live["state"],
        account_name=live.get("account_name") or acc_saved,
        reason=live.get("reason", ""),
        db_path=db_path,
        notify_telegram=notify_telegram,
    )
    if live["state"] != "active":
        return {"ok": False, "status": live["state"], "reason": live.get("reason", "")}

    try:
        r = sess.get(GOG_CLAIM_URL, cookies=cookies, headers={"Referer": "https://www.gog.com/"}, timeout=15)
        body = (r.text or "").strip()
        if r.status_code in (401, 403):
            report_session_state("gog", "expired", account_name=live.get("account_name") or acc_saved, reason=f"GOG giveaway HTTP {r.status_code}", db_path=db_path, notify_telegram=notify_telegram)
            return {"ok": False, "status": "expired"}
        if r.status_code == 409 or "already claimed" in body.lower():
            return {"ok": True, "status": "already_claimed", "account_name": live.get("account_name", "")}
        if r.status_code == 404:
            return {"ok": True, "status": "no_active_giveaway", "account_name": live.get("account_name", "")}
        if r.status_code == 200 and body.startswith("{"):
            data = r.json()
            return {"ok": True, "status": "claimed", "account_name": live.get("account_name", ""), "response": data}
        return {"ok": False, "status": f"http_{r.status_code}"}
    except Exception as exc:
        return {"ok": False, "status": f"error:{exc}"}


def check_indiegala_session_live(sess, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    acc_saved, cookies = _load_platform_cookies("indiegala_auth_config", db_path)
    if not cookies:
        return {"state": "not_linked", "logged_in": False, "account_name": ""}
    try:
        r = sess.get(
            INDIEGALA_LIBRARY_URL,
            cookies=cookies,
            headers={"Referer": "https://www.indiegala.com/"},
            timeout=15,
            allow_redirects=False,
        )
        loc = str((getattr(r, "headers", None) or {}).get("location") or "").lower()
        body = (getattr(r, "text", None) or "").lower()
        if r.status_code in (301, 302, 303, 307, 308) and "login" in loc:
            return {"state": "expired", "logged_in": False, "account_name": acc_saved, "reason": "IndieGala /library redirected to /login"}
        if r.status_code in (401, 403):
            return {"state": "expired", "logged_in": False, "account_name": acc_saved, "reason": f"IndieGala /library HTTP {r.status_code}"}
        if r.status_code >= 500 or r.status_code == 429:
            return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"IndieGala HTTP {r.status_code}"}
        if r.status_code == 200:
            if "/logout" in body or "logout" in body or "log out" in body or "sign out" in body:
                return {"state": "active", "logged_in": True, "account_name": acc_saved or "IndieGala Member"}
            return {"state": "expired", "logged_in": False, "account_name": acc_saved, "reason": "IndieGala /library missing logged-in session marker"}
        return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"IndieGala unexpected HTTP {r.status_code}"}
    except Exception as exc:
        return {"state": "transient", "logged_in": False, "account_name": acc_saved, "reason": f"IndieGala check error: {exc}"}


def attempt_indiegala_freebies_claim(
    sess,
    db_path=DEFAULT_DB_PATH,
    *,
    max_claims: int = 10,
    delay_sec: float = 1.2,
    notify_telegram: bool = True,
) -> dict[str, Any]:
    """
    Claims active DRM-free games on freebies.indiegala.com via IndieGala's official
    CSRF-authenticated AJAX endpoint (/developers/ajax/add-to-library/{uuid}/{slug}/freebies).
    Skips any page containing CAPTCHA/anti-bot challenges cleanly (zero bypass).
    """
    acc_saved, cookies = _load_platform_cookies("indiegala_auth_config", db_path)
    if not cookies:
        report_session_state("indiegala", "not_linked", db_path=db_path, notify_telegram=notify_telegram)
        return {"ok": False, "status": "not_linked", "claimed": [], "already_owned": 0, "captcha_skipped": 0}

    live = check_indiegala_session_live(sess, db_path=db_path)
    report_session_state(
        "indiegala",
        live["state"],
        account_name=live.get("account_name") or acc_saved,
        reason=live.get("reason", ""),
        db_path=db_path,
        notify_telegram=notify_telegram,
    )
    if live["state"] != "active":
        return {"ok": False, "status": live["state"], "claimed": [], "already_owned": 0, "captcha_skipped": 0, "reason": live.get("reason", "")}

    csrf = str(cookies.get("csrftoken") or "")
    claimed: list[dict[str, str]] = []
    already_owned = 0
    captcha_skipped = 0
    errors = 0

    try:
        r_idx = sess.get(INDIEGALA_FREEBIES_URL, cookies=cookies, headers={"Referer": "https://www.indiegala.com/"}, timeout=15)
        if r_idx.status_code != 200:
            return {"ok": False, "status": f"index_http_{r_idx.status_code}", "claimed": [], "already_owned": 0, "captcha_skipped": 0}
        slugs = sorted({
            m for m in re.findall(r"https://freebies\.indiegala\.com/([a-z0-9][a-z0-9-]{1,120})", r_idx.text or "")
            if m not in _IG_RESERVED_SLUGS
        })
    except Exception as exc:
        return {"ok": False, "status": f"index_error:{exc}", "claimed": [], "already_owned": 0, "captcha_skipped": 0}

    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        done_keys = {
            r[0] for r in conn.execute("SELECT item_key FROM edu_claimed_history WHERE platform = 'IndieGala'").fetchall()
        }

    to_process = [sl for sl in slugs if f"indiegala_claimed:{sl}" not in done_keys][:max_claims]
    now = time.time()
    for i, slug in enumerate(to_process):
        if i > 0 and delay_sec > 0:
            time.sleep(delay_sec)
        page_url = f"https://freebies.indiegala.com/{slug}"
        try:
            rp = sess.get(page_url, cookies=cookies, headers={"Referer": INDIEGALA_FREEBIES_URL}, timeout=15)
            page_html = rp.text or ""
            if rp.status_code in (401, 403):
                report_session_state("indiegala", "expired", account_name=live.get("account_name") or acc_saved, reason=f"IndieGala freebie page HTTP {rp.status_code}", db_path=db_path, notify_telegram=notify_telegram)
                break
            if rp.status_code != 200:
                errors += 1
                continue
            if _CAPTCHA_RE.search(page_html):
                captcha_skipped += 1
                continue
            m_ajax = re.search(r"(/developers/ajax/add-to-library/[0-9a-fA-F-]+/[a-z0-9-]+/freebies)", page_html)
            if not m_ajax:
                continue
            title_m = re.search(r"<title>([^<]+)</title>", page_html, re.I)
            title = (title_m.group(1).split("|")[0].strip() if title_m else slug.replace("-", " ").title())[:180]
            ajax_url = f"https://freebies.indiegala.com{m_ajax.group(1)}"
            hdrs = {
                "Referer": page_url,
                "Origin": "https://freebies.indiegala.com",
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/json",
            }
            if csrf:
                hdrs["X-CSRFToken"] = csrf
                hdrs["X-CSRF-Token"] = csrf
            rc = sess.post(ajax_url, cookies=cookies, headers=hdrs, data="{}", timeout=15)
            if rc.status_code in (401, 403):
                report_session_state("indiegala", "expired", account_name=live.get("account_name") or acc_saved, reason=f"IndieGala claim HTTP {rc.status_code}", db_path=db_path, notify_telegram=notify_telegram)
                break
            body = (rc.text or "").strip()
            if rc.status_code == 200 and body.startswith("{"):
                data = rc.json()
                st_val = str(data.get("status") or "").lower()
                msg_val = str(data.get("message") or data.get("msg") or "").lower()
                if st_val == "ok":
                    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
                        conn.execute(
                            "INSERT OR IGNORE INTO edu_claimed_history (item_key, platform, title, url, claimed_at) VALUES (?, 'IndieGala', ?, ?, ?)",
                            (f"indiegala_claimed:{slug}", title, page_url, now),
                        )
                        conn.commit()
                    claimed.append({"slug": slug, "title": title, "url": page_url})
                elif "already" in st_val or "already" in msg_val or "owned" in st_val:
                    already_owned += 1
                    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
                        conn.execute(
                            "INSERT OR IGNORE INTO edu_claimed_history (item_key, platform, title, url, claimed_at) VALUES (?, 'IndieGala', ?, ?, ?)",
                            (f"indiegala_claimed:{slug}", title, page_url, now),
                        )
                        conn.commit()
                else:
                    errors += 1
            else:
                errors += 1
        except Exception as exc:
            logger.debug(f"IndieGala claim note ({slug}): {exc}")
            errors += 1

    return {
        "ok": True,
        "status": "checked",
        "account_name": live.get("account_name", ""),
        "available": len(slugs),
        "processed": len(to_process),
        "claimed": claimed,
        "already_owned": already_owned,
        "captcha_skipped": captcha_skipped,
        "errors": errors,
    }


def _make_http_session():
    from curl_cffi import requests as cffi_requests
    return cffi_requests.Session(impersonate="chrome")


def fetch_indiegala_free_rss(sess) -> list[EduFreebieItem]:
    items: list[EduFreebieItem] = []
    try:
        r = sess.get(INDIEGALA_SALE_RSS, timeout=15)
        if r.status_code != 200 or "<item>" not in r.text:
            return items
        root = ET.fromstring(r.text)
        for node in root.findall(".//item"):
            title = (node.findtext("title") or "").strip()
            link = (node.findtext("link") or "").strip()
            desc = (node.findtext("description") or "").lower()
            if not title or not link:
                continue
            if "100%" in desc or "$0" in desc or "free" in title.lower():
                k = f"indiegala:{link[-80:]}"
                items.append(EduFreebieItem(k, "game_rss", "IndieGala", title[:200], link[:300], 0.0, score_freebie(title, "game_rss")))
    except Exception as exc:
        logger.debug(f"IndieGala RSS note: {exc}")
    return items


def fetch_mslearn_catalog_highlights(sess, max_items: int = 25) -> list[EduFreebieItem]:
    """Fetches official free Microsoft Learn modules/certifications matching Dr. Amit's AI/Health/Security tags."""
    items: list[EduFreebieItem] = []
    try:
        r = sess.get(MSLEARN_CATALOG_API, timeout=20)
        if r.status_code != 200 or not r.text.strip().startswith("{"):
            return items
        data = r.json()
        pool = (data.get("certifications") or []) + (data.get("learningPaths") or [])
        for entry in pool:
            title = str(entry.get("title") or "").strip()
            url = str(entry.get("url") or "").strip()
            uid = str(entry.get("uid") or url[-60:])
            if not title or not url:
                continue
            sc = score_freebie(title, "course_cert")
            if sc < 50:
                continue
            items.append(EduFreebieItem(f"mslearn:{uid[:80]}", "course_cert", "Microsoft Learn", title[:200], url[:300], 0.0, sc))
            if len(items) >= max_items:
                break
    except Exception as exc:
        logger.debug(f"MS Learn API note: {exc}")
    return items


def fetch_ncbi_bookshelf_rss(sess, max_items: int = 20) -> list[EduFreebieItem]:
    """Fetches newly published free biomedical & clinical textbooks from NCBI Bookshelf RSS."""
    items: list[EduFreebieItem] = []
    try:
        r = sess.get(NCBI_BOOKSHELF_RSS, timeout=15)
        if r.status_code != 200 or "<item>" not in r.text:
            return items
        root = ET.fromstring(r.text)
        for node in root.findall(".//item")[:max_items]:
            title = (node.findtext("title") or "").strip()
            link = (node.findtext("link") or "").strip()
            if not title or not link:
                continue
            items.append(
                EduFreebieItem(
                    f"ncbi:{link[-80:]}", "medical_book", "NCBI Bookshelf", title[:200], link[:300], 0.0, score_freebie(title, "medical_book")
                )
            )
    except Exception as exc:
        logger.debug(f"NCBI Bookshelf RSS note: {exc}")
    return items


def _fetch_reddit_json(sess, url: str, prefix: str, category: str, platform: str, min_score: int = 0) -> list[EduFreebieItem]:
    items: list[EduFreebieItem] = []
    try:
        r = sess.get(url, headers={"User-Agent": "KindDoctor-EduRadar/2.0 (personal study use)"}, timeout=15)
        if r.status_code != 200 or not r.text.strip().startswith("{"):
            return items
        for ch in ((r.json().get("data") or {}).get("children")) or []:
            d = ch.get("data") or {}
            title = str(d.get("title") or "").strip()
            link = str(d.get("url") or "").strip()
            pid = str(d.get("id") or "")
            if not title or not link or "expired" in str(d.get("link_flair_text") or "").lower():
                continue
            sc = score_freebie(title, category)
            if sc < min_score:
                continue
            items.append(EduFreebieItem(f"{prefix}:{pid}", category, platform, title[:200], link[:300], 0.0, sc))
    except Exception as exc:
        logger.debug(f"Reddit feed note ({prefix}): {exc}")
    return items


def get_edu_radar_stats(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_edu_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        total = int((conn.execute("SELECT COUNT(*) FROM edu_freebies_history").fetchone() or (0,))[0] or 0)
        cat_rows = conn.execute("SELECT category, COUNT(*) FROM edu_freebies_history GROUP BY category").fetchall()
        claimed_total = int((conn.execute("SELECT COUNT(*) FROM edu_claimed_history").fetchone() or (0,))[0] or 0)
        top_rows = conn.execute(
            "SELECT platform, title, url, category, score FROM edu_freebies_history ORDER BY score DESC, discovered_at DESC LIMIT 12"
        ).fetchall()
    gog_acc, gog_ck = _load_platform_cookies("gog_auth_config", db_path)
    ig_acc, ig_ck = _load_platform_cookies("indiegala_auth_config", db_path)
    return {
        "total_tracked": total,
        "total_claimed": claimed_total,
        "gog_linked": bool(gog_ck),
        "gog_account": gog_acc,
        "indiegala_linked": bool(ig_ck),
        "indiegala_account": ig_acc,
        "session_health": get_all_session_health(db_path=db_path),
        "by_category": {str(c): int(n) for c, n in cat_rows},
        "top_items": [
            {"platform": r[0], "title": r[1], "url": r[2], "category": r[3], "score": int(r[4] or 0)}
            for r in top_rows
        ],
    }


def _send_hub_topic_digest(new_items: list[EduFreebieItem], db_path=DEFAULT_DB_PATH) -> None:
    """Routes ALL newly found Edu/CME/Books/IndieGala items cleanly via chunked HTML messages."""
    import html as _html

    token = get_telegram_bot_token()
    if not token or not new_items:
        return

    cat_to_key = {
        "course_cert": ("games_hub_edu_certs", "🩺 <b>NEW FREE CERTS &amp; MEDICAL CME</b>"),
        "medical_book": ("games_hub_books", "📚 <b>NEW FREE MEDICAL BOOKS (NCBI)</b>"),
        "ebook": ("games_hub_books", "📚 <b>NEW FREE EBOOKS</b>"),
        "game_rss": ("games_hub_other", "🆓 <b>NEW INDIEGALA / PC KEY FREEBIES</b>"),
        "udemy_feed": ("games_hub_udemy", "🎓 <b>NEW r/udemyfreebies SIGNALS</b>"),
    }
    grouped: dict[str, list[EduFreebieItem]] = {}
    for it in new_items:
        grouped.setdefault(it.category, []).append(it)

    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        for cat, batch in grouped.items():
            meta = cat_to_key.get(cat)
            if not meta:
                continue
            topic_key, header = meta
            try:
                row = conn.execute(
                    "SELECT chat_id, topic_id FROM telegram_hq_system_topics WHERE topic_key = ? LIMIT 1",
                    (topic_key,),
                ).fetchone()
            except Exception:
                row = None
            if not row or not row[0] or not row[1]:
                continue
            lines = [f"{header} ({len(batch)})", "━━━━━━━━━━━━━━━━━━━━━━━━━━━━"]
            for it in batch:
                safe_url = it.url if it.url.startswith(("http://", "https://")) else ""
                title_h = _html.escape(it.title)
                if safe_url:
                    lines.append(f'• <a href="{_html.escape(safe_url)}">{title_h}</a> [<code>{_html.escape(it.platform)}</code> · ⭐{it.score}]')
                else:
                    lines.append(f"• {title_h} [<code>{_html.escape(it.platform)}</code> · ⭐{it.score}]")
            send_telegram_html_chunks(
                [(int(row[0]), int(row[1]))],
                "\n".join(lines),
                token=token,
                header_prefix=header,
            )


def _send_store_claim_alert(gog_claim: dict[str, Any], ig_claim: dict[str, Any], db_path=DEFAULT_DB_PATH) -> None:
    import html as _html

    lines: list[str] = []
    if gog_claim.get("status") == "claimed":
        lines.append("🎁 <b>GOG Giveaway Auto-Claimed!</b>")
    ig_claimed = ig_claim.get("claimed") or []
    if ig_claimed:
        lines.append(f"✅ <b>IndieGala Auto-Claimed ({len(ig_claimed)} Games):</b>")
        for g in ig_claimed:
            safe_u = g["url"] if str(g.get("url", "")).startswith(("http://", "https://")) else ""
            t_h = _html.escape(str(g.get("title", "")))
            lines.append(f'• <a href="{_html.escape(safe_u)}">{t_h}</a>' if safe_u else f"• {t_h}")
    if not lines:
        return
    token = get_telegram_bot_token()
    if not token:
        return
    try:
        with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
            row = conn.execute(
                "SELECT chat_id, topic_id FROM telegram_hq_system_topics WHERE topic_key = 'games_hub_other' LIMIT 1"
            ).fetchone()
    except Exception:
        row = None
    if not row or not row[0] or not row[1]:
        return
    send_telegram_html_chunks(
        [(int(row[0]), int(row[1]))],
        "\n".join(lines),
        token=token,
        header_prefix="🆓 <b>STORE AUTO-CLAIM</b>",
    )


def _send_edu_radar_run_report(
    *,
    discovered: list[EduFreebieItem],
    new_items: list[EduFreebieItem],
    gog_claim: dict[str, Any],
    ig_claim: dict[str, Any],
    duration_sec: int,
    db_path=DEFAULT_DB_PATH,
    sender=None,
) -> int:
    """Sends a full, zero-truncation 4h GOG + IndieGala + CME + Books report to Hub #3 + Admin DMs."""
    import html as _html
    from datetime import datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    next_ist = now_ist + timedelta(hours=4)
    dur_str = f"{duration_sec // 60}m {duration_sec % 60}s" if duration_sec >= 60 else f"{duration_sec}s"
    stats = get_edu_radar_stats(db_path=db_path)
    by_cat = stats.get("by_category") or {}
    cat_line = " · ".join(f"{_html.escape(k)}: <code>{v}</code>" for k, v in sorted(by_cat.items())) or "None"

    disc_src: dict[str, int] = {}
    for it in discovered:
        disc_src[it.platform] = disc_src.get(it.platform, 0) + 1
    src_line = " · ".join(f"{_html.escape(k)}: <code>{v}</code>" for k, v in sorted(disc_src.items())) or "None"

    ig_claimed = ig_claim.get("claimed") or []
    ig_lines = (
        "\n".join(
            f'  • ✅ <a href="{_html.escape(g["url"])}"><b>{_html.escape(g["title"])}</b></a>'
            if str(g.get("url", "")).startswith(("http://", "https://"))
            else f'  • ✅ <b>{_html.escape(str(g.get("title", "")))}</b>'
            for g in ig_claimed
        )
        if ig_claimed
        else "  • <i>0 new unclaimed IndieGala freebies (already caught up)</i>"
    )

    top_items = stats.get("top_items") or []
    top_lines = "\n".join(
        f'  • <a href="{_html.escape(t["url"])}">{_html.escape(t["title"])}</a> [<code>{_html.escape(t["platform"])}</code> · ⭐{t["score"]}]'
        if str(t.get("url", "")).startswith(("http://", "https://"))
        else f'  • {_html.escape(t["title"])} [<code>{_html.escape(t["platform"])}</code> · ⭐{t["score"]}]'
        for t in top_items
    ) or "  • <i>No items indexed yet</i>"

    wd_lines = "\n".join(format_watchdog_status_lines(db_path=db_path))
    report = (
        f"📚 <b>GOG · INDIEGALA · CME &amp; BOOKS — FULL 4H REPORT</b>\n"
        f"📅 <code>{now_ist.strftime('%A, %d %B %Y | %I:%M %p IST')}</code> | ⏱️ <code>{dur_str}</code>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔐 <b>All Linked Accounts Watchdog (5/5)</b>\n"
        f"{wd_lines}\n\n"
        f"🎁 <b>Store Auto-Claim Telemetry</b>\n"
        f"  • <b>GOG</b>       : <code>{_html.escape(str(gog_claim.get('status', 'unknown')))}</code> (<code>{_html.escape(str(gog_claim.get('account_name') or stats.get('gog_account') or '—'))}</code>)\n"
        f"  • <b>IndieGala</b> : <code>{_html.escape(str(ig_claim.get('status', 'unknown')))}</code> | Avail <code>{ig_claim.get('available', 0)}</code> · Proc <code>{ig_claim.get('processed', 0)}</code> · Claimed <code>{len(ig_claimed)}</code> · Owned <code>{ig_claim.get('already_owned', 0)}</code> · Captcha-Skip <code>{ig_claim.get('captcha_skipped', 0)}</code> · Errors <code>{ig_claim.get('errors', 0)}</code>\n\n"
        f"⚡ <b>IndieGala Games Claimed This Run ({len(ig_claimed)})</b>\n"
        f"{ig_lines}\n\n"
        f"📊 <b>Multi-Platform Discovery Telemetry</b>\n"
        f"  • <b>This Run</b> : Scanned <code>{len(discovered)}</code> | New <code>{len(new_items)}</code>\n"
        f"  • <b>By Source</b>: {src_line}\n"
        f"  • <b>Lifetime</b> : 📦 <code>{stats['total_tracked']}</code> tracked | 🏆 <code>{stats['total_claimed']}</code> claimed\n"
        f"  • <b>Category</b> : {cat_line}\n\n"
        f"⭐ <b>Top High-ROI Certs, Books &amp; Deals ({len(top_items)})</b>\n"
        f"{top_lines}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⏭️ <b>Next 4h Run</b>: <code>{next_ist.strftime('%A, %d %b | %I:%M %p IST')}</code> · <i>Kind Doctor Mission Control</i>"
    )

    hub_chat, hub_topic = DEFAULT_GAMES_HUB_ID, 3
    try:
        with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
            row = conn.execute(
                "SELECT chat_id, topic_id FROM telegram_hq_system_topics WHERE topic_key = 'games_hub_summary' LIMIT 1"
            ).fetchone()
            if row and row[0] and row[1]:
                hub_chat, hub_topic = int(row[0]), int(row[1])
    except Exception:
        pass
    targets: list[tuple[int, int | None]] = [(hub_chat, hub_topic)] + [(int(a), None) for a in ADMIN_IDS]
    if sender is not None:
        return int(sender(targets, report) or 0)
    return send_telegram_html_chunks(
        targets,
        report,
        header_prefix="📚 <b>GOG · INDIEGALA · CME REPORT</b>",
    )


def run_edu_deals_radar_sync(db_path=DEFAULT_DB_PATH, notify_telegram: bool = True) -> dict[str, Any]:
    run_started_t = time.monotonic()
    ensure_edu_radar_tables(db_path)
    sess = _make_http_session()
    try:
        fetchers = [
            lambda: fetch_indiegala_free_rss(sess),
            lambda: fetch_mslearn_catalog_highlights(sess),
            lambda: fetch_ncbi_bookshelf_rss(sess),
            lambda: _fetch_reddit_json(sess, REDDIT_UDEMY_FREE_JSON, "rudemy", "udemy_feed", "r/udemyfreebies"),
            lambda: _fetch_reddit_json(sess, REDDIT_FREE_EBOOKS_JSON, "rebook", "ebook", "r/FreeEBOOKS", min_score=25),
        ]
        discovered: list[EduFreebieItem] = []
        with ThreadPoolExecutor(max_workers=5) as pool:
            for fut in [pool.submit(fn) for fn in fetchers]:
                with suppress(Exception):
                    discovered.extend(fut.result() or [])
        gog_claim = attempt_gog_giveaway_claim(sess, db_path=db_path, notify_telegram=notify_telegram)
        ig_claim = attempt_indiegala_freebies_claim(sess, db_path=db_path, notify_telegram=notify_telegram)
    finally:
        if hasattr(sess, "close"):
            with suppress(Exception):
                sess.close()

    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        seen = {r[0] for r in conn.execute("SELECT item_key FROM edu_freebies_history").fetchall()}

    new_items = [it for it in discovered if it.item_key not in seen]
    new_items.sort(key=lambda x: x.score, reverse=True)
    now = time.time()
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        for it in new_items:
            conn.execute(
                "INSERT OR IGNORE INTO edu_freebies_history (item_key, category, platform, title, url, worth_usd, score, discovered_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (it.item_key, it.category, it.platform, it.title, it.url, it.worth_usd, it.score, now),
            )
        conn.commit()

    if notify_telegram and new_items:
        _send_hub_topic_digest(new_items, db_path=db_path)
    if notify_telegram:
        _send_store_claim_alert(gog_claim, ig_claim, db_path=db_path)
        _send_edu_radar_run_report(
            discovered=discovered,
            new_items=new_items,
            gog_claim=gog_claim,
            ig_claim=ig_claim,
            duration_sec=int(time.monotonic() - run_started_t),
            db_path=db_path,
        )

    return {
        "ok": True,
        "discovered": len(discovered),
        "new_found": len(new_items),
        "gog_claim": gog_claim,
        "indiegala_claim": ig_claim,
        "top_new": [
            {"platform": it.platform, "title": it.title, "score": it.score, "url": it.url}
            for it in new_items[:10]
        ],
        "stats": get_edu_radar_stats(db_path=db_path),
    }


async def run_edu_deals_radar_async(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    return await asyncio.to_thread(run_edu_deals_radar_sync, db_path)

