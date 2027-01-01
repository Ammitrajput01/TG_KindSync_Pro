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

logger = logging.getLogger("DEVI.EduDealsRadar")

INDIEGALA_SALE_RSS = "https://www.indiegala.com/store_games_rss?page=1&sale=true"
MSLEARN_CATALOG_API = "https://learn.microsoft.com/api/catalog/?locale=en-us&type=modules,learningPaths,certifications"
NCBI_BOOKSHELF_RSS = "https://www.ncbi.nlm.nih.gov/books/rss/new/"
REDDIT_UDEMY_FREE_JSON = "https://www.reddit.com/r/udemyfreebies/new.json?limit=35"
REDDIT_FREE_EBOOKS_JSON = "https://www.reddit.com/r/FreeEBOOKS/new.json?limit=35"
GOG_CLAIM_URL = "https://www.gog.com/giveaway/claim"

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


def attempt_gog_giveaway_claim(sess, db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    """Calls official GOG giveaway claim endpoint when encrypted GOG session cookies exist."""
    ensure_edu_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        row = conn.execute("SELECT cookies_json_enc FROM gog_auth_config WHERE id = 1").fetchone()
    if not row or not row[0]:
        return {"ok": False, "status": "not_linked"}
    try:
        cookies = json.loads(decrypt_secret(row[0]))
        if not isinstance(cookies, dict) or not cookies:
            return {"ok": False, "status": "invalid_cookies"}
        r = sess.get(GOG_CLAIM_URL, cookies=cookies, headers={"Referer": "https://www.gog.com/"}, timeout=15)
        if r.status_code == 200 and r.text.strip().startswith("{"):
            data = r.json()
            return {"ok": True, "status": "claimed_or_checked", "response": data}
        return {"ok": False, "status": f"http_{r.status_code}"}
    except Exception as exc:
        return {"ok": False, "status": f"error:{exc}"}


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
        top_rows = conn.execute(
            "SELECT platform, title, url, category, score FROM edu_freebies_history ORDER BY score DESC, discovered_at DESC LIMIT 12"
        ).fetchall()
    return {
        "total_tracked": total,
        "by_category": {str(c): int(n) for c, n in cat_rows},
        "top_items": [
            {"platform": r[0], "title": r[1], "url": r[2], "category": r[3], "score": int(r[4] or 0)}
            for r in top_rows
        ],
    }


def run_edu_deals_radar_sync(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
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
        gog_claim = attempt_gog_giveaway_claim(sess, db_path=db_path)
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

    return {
        "ok": True,
        "discovered": len(discovered),
        "new_found": len(new_items),
        "gog_claim": gog_claim,
        "top_new": [
            {"platform": it.platform, "title": it.title, "score": it.score, "url": it.url}
            for it in new_items[:10]
        ],
        "stats": get_edu_radar_stats(db_path=db_path),
    }


async def run_edu_deals_radar_async(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    return await asyncio.to_thread(run_edu_deals_radar_sync, db_path)

