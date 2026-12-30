"""
Next-Gen Headless Udemy 100%-Off Auto-Enroller (curl_cffi + SQLite + Telegram Alerts).

Scrapes 7 verified coupon aggregators using Chrome TLS impersonation (curl_cffi),
verifies 100% free status via Udemy's course-landing-components API before checkout,
deduplicates via SQLite WAL, and reports results / cookie expiry to Telegram Admins.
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
from typing import Any, Optional

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session

logger = logging.getLogger("DEVI.UdemyEnroller")

ADMIN_IDS = (1553619403, 759038032)
UDEMY_API_BASE = "https://www.udemy.com/api-2.0"
COUPON_URL_RE = re.compile(
    r"https?://(?:www\.)?udemy\.com/course/([a-zA-Z0-9_-]+)/?\?[^\"'\s<>]*couponCode=([a-zA-Z0-9_-]+)",
    re.IGNORECASE,
)
GENERIC_UDEMY_LINK_RE = re.compile(
    r"https?://(?:www\.)?udemy\.com/course/[^\s\"'<>]+",
    re.IGNORECASE,
)


@dataclass
class CouponCandidate:
    course_id: Optional[int]
    slug: str
    coupon_code: str
    title: str
    source: str
    url: str
    category: str = ""
    language: str = ""
    rating: float = 0.0
    currency: str = "INR"


def _get_fernet():
    """Reuse session_vault's Fernet cipher for encrypted token storage."""
    from devi.operator.session_vault import _get_cipher
    return _get_cipher()


def _encrypt_val(val: str) -> str:
    if not val:
        return ""
    try:
        return _get_fernet().encrypt(val.encode("utf-8")).decode("utf-8")
    except Exception:
        return val


def _decrypt_val(val: str) -> str:
    if not val:
        return ""
    try:
        return _get_fernet().decrypt(val.encode("utf-8")).decode("utf-8")
    except Exception:
        return val


def ensure_udemy_tables(db_path=DEFAULT_DB_PATH) -> None:
    with sqlite_session(db_path, timeout=30.0) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS udemy_slug_cache (
                slug TEXT PRIMARY KEY,
                course_id INTEGER NOT NULL,
                cached_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS udemy_auth_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                access_token_enc TEXT,
                client_id_enc TEXT,
                csrf_token_enc TEXT,
                account_name TEXT DEFAULT '',
                status TEXT DEFAULT 'missing',
                last_run_summary TEXT DEFAULT '',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS udemy_enrolled_history (
                course_id INTEGER PRIMARY KEY,
                slug TEXT DEFAULT '',
                title TEXT DEFAULT '',
                coupon_code TEXT DEFAULT '',
                source TEXT DEFAULT '',
                status TEXT DEFAULT 'enrolled',
                enrolled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def parse_udemy_cookie_input(raw_input: str) -> tuple[str, str, str]:
    """
    Parses access_token, client_id, and optional csrftoken from either:
    - Full Cookie header ('access_token=...; client_id=...; csrftoken=...')
    - Space/newline separated '<access_token> <client_id>'
    - JSON dict string
    """
    raw = (raw_input or "").strip()
    if not raw:
        return "", "", ""
    if raw.startswith("{"):
        try:
            d = json.loads(raw)
            return (
                str(d.get("access_token") or "").strip(),
                str(d.get("client_id") or "").strip(),
                str(d.get("csrftoken") or d.get("csrf_token") or "").strip(),
            )
        except Exception:
            pass
    if "access_token=" in raw:
        at = re.search(r"access_token=([^;\s]+)", raw)
        cid = re.search(r"client_id=([^;\s]+)", raw)
        csrf = re.search(r"csrftoken=([^;\s]+)", raw)
        return (
            at.group(1) if at else "",
            cid.group(1) if cid else "",
            csrf.group(1) if csrf else "",
        )
    parts = [p.strip() for p in re.split(r"[\s,;]+", raw) if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[1], (parts[2] if len(parts) >= 3 else "")
    return parts[0] if parts else "", "", ""


def save_udemy_credentials(
    access_token: str,
    client_id: str = "",
    csrf_token: str = "",
    account_name: str = "",
    status: str = "active",
    db_path=DEFAULT_DB_PATH,
) -> bool:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=30.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT INTO udemy_auth_config
                (id, access_token_enc, client_id_enc, csrf_token_enc, account_name, status, updated_at)
            VALUES (1, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET
                access_token_enc = excluded.access_token_enc,
                client_id_enc = excluded.client_id_enc,
                csrf_token_enc = excluded.csrf_token_enc,
                account_name = CASE WHEN excluded.account_name != '' THEN excluded.account_name ELSE udemy_auth_config.account_name END,
                status = excluded.status,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                _encrypt_val(access_token.strip()),
                _encrypt_val(client_id.strip()),
                _encrypt_val(csrf_token.strip()),
                account_name.strip(),
                status,
            ),
        )
        conn.commit()
    return True


def load_udemy_credentials(db_path=DEFAULT_DB_PATH) -> dict[str, str]:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=20.0) as conn:
        row = conn.execute(
            "SELECT access_token_enc, client_id_enc, csrf_token_enc, account_name, status, last_run_summary, updated_at "
            "FROM udemy_auth_config WHERE id = 1"
        ).fetchone()
    if row:
        return {
            "access_token": _decrypt_val(row[0] or ""),
            "client_id": _decrypt_val(row[1] or ""),
            "csrf_token": _decrypt_val(row[2] or ""),
            "account_name": row[3] or "",
            "status": row[4] or "missing",
            "last_run_summary": row[5] or "",
            "updated_at": str(row[6] or ""),
        }
    env_at = os.getenv("UDEMY_ACCESS_TOKEN", "").strip()
    env_cid = os.getenv("UDEMY_CLIENT_ID", "").strip()
    return {
        "access_token": env_at,
        "client_id": env_cid,
        "csrf_token": os.getenv("UDEMY_CSRF_TOKEN", "").strip(),
        "account_name": "",
        "status": "active" if env_at else "missing",
        "last_run_summary": "",
        "updated_at": "",
    }


def _update_udemy_status(status: str, summary: str = "", account_name: str = "", db_path=DEFAULT_DB_PATH) -> None:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        if account_name and summary:
            conn.execute(
                "UPDATE udemy_auth_config SET status=?, account_name=?, last_run_summary=?, updated_at=CURRENT_TIMESTAMP WHERE id=1",
                (status, account_name, summary),
            )
        elif summary:
            conn.execute(
                "UPDATE udemy_auth_config SET status=?, last_run_summary=?, updated_at=CURRENT_TIMESTAMP WHERE id=1",
                (status, summary),
            )
        else:
            conn.execute(
                "UPDATE udemy_auth_config SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=1",
                (status,),
            )
        conn.commit()


def _get_known_course_ids(db_path=DEFAULT_DB_PATH) -> set[int]:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=20.0) as conn:
        rows = conn.execute("SELECT course_id FROM udemy_enrolled_history").fetchall()
    return {int(r[0]) for r in rows if r and r[0]}


def _record_course_result(
    course_id: int,
    slug: str,
    title: str,
    coupon_code: str,
    source: str,
    status: str,
    db_path=DEFAULT_DB_PATH,
) -> None:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO udemy_enrolled_history
                (course_id, slug, title, coupon_code, source, status, enrolled_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (int(course_id), slug[:120], title[:200], coupon_code[:80], source[:60], status),
        )
        conn.commit()


def clear_failed_udemy_history(db_path=DEFAULT_DB_PATH) -> int:
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        cur = conn.execute("DELETE FROM udemy_enrolled_history WHERE status='failed'")
        conn.commit()
        return int(cur.rowcount or 0)


def prune_udemy_dump(max_age_days: int = 30, max_log_bytes: int = 2 * 1024 * 1024, db_path=DEFAULT_DB_PATH) -> dict[str, int]:
    """
    Auto dump & log cleaner:
    - Prunes >30-day-old transient 'expired_or_paid'/'failed'/'skipped' rows (never deletes 'enrolled' or 'already_owned').
    - Truncates logs/udemy_enroller.log to last 500 lines if it exceeds 2 MB.
    """
    ensure_udemy_tables(db_path)
    pruned_rows = 0
    with sqlite_session(db_path, timeout=20.0, immediate=True) as conn:
        cur = conn.execute(
            "DELETE FROM udemy_enrolled_history "
            "WHERE status IN ('expired_or_paid', 'failed', 'skipped') "
            "AND enrolled_at < datetime('now', ?)",
            (f"-{int(max_age_days)} days",),
        )
        conn.commit()
        pruned_rows = int(cur.rowcount or 0)

    log_rotated = 0
    try:
        from pathlib import Path
        log_p = Path(__file__).resolve().parent.parent.parent / "logs" / "udemy_enroller.log"
        if log_p.is_file() and log_p.stat().st_size > max_log_bytes:
            tail_lines = log_p.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]
            log_p.write_text("\n".join(tail_lines) + "\n", encoding="utf-8")
            log_rotated = 1
    except Exception:
        pass
    return {"pruned_rows": pruned_rows, "log_rotated": log_rotated}


def get_udemy_stats(db_path=DEFAULT_DB_PATH) -> dict[str, Any]:
    ensure_udemy_tables(db_path)
    creds = load_udemy_credentials(db_path)
    with sqlite_session(db_path, timeout=20.0) as conn:
        counts = dict(
            conn.execute("SELECT status, COUNT(*) FROM udemy_enrolled_history GROUP BY status").fetchall()
        )
        by_src = conn.execute(
            "SELECT source, status, COUNT(*) FROM udemy_enrolled_history GROUP BY source, status"
        ).fetchall()
        recent = conn.execute(
            "SELECT title, source, enrolled_at FROM udemy_enrolled_history WHERE status='enrolled' "
            "ORDER BY enrolled_at DESC LIMIT 10"
        ).fetchall()
        total_tracked = conn.execute("SELECT COUNT(*) FROM udemy_enrolled_history").fetchone()[0]
    src_map: dict[str, dict[str, int]] = {}
    for src, st, cnt in by_src:
        src_map.setdefault(src or "Other", {})[st] = int(cnt)
    return {
        "has_token": bool(creds.get("access_token")),
        "status": creds.get("status", "missing"),
        "account_name": creds.get("account_name", ""),
        "last_run_summary": creds.get("last_run_summary", ""),
        "updated_at": creds.get("updated_at", ""),
        "total_enrolled": int(counts.get("enrolled", 0)),
        "total_owned": int(counts.get("already_owned", 0)),
        "total_expired": int(counts.get("expired_or_paid", 0)),
        "total_failed": int(counts.get("failed", 0)),
        "total_tracked": int(total_tracked or 0),
        "by_source": src_map,
        "recent_enrolled": [{"title": r[0], "source": r[1], "at": str(r[2])} for r in recent],
    }


def _make_http_session():
    from curl_cffi import requests as cffi_requests
    return cffi_requests.Session(impersonate="chrome")


def _extract_udemy_candidates_from_html(html_text: str, source: str) -> list[CouponCandidate]:
    found: list[CouponCandidate] = []
    seen: set[tuple[str, str]] = set()
    for m in COUPON_URL_RE.finditer(html_text or ""):
        slug = m.group(1)
        code = m.group(2)
        key = (slug.lower(), code)
        if key in seen:
            continue
        seen.add(key)
        cid = int(slug) if slug.isdigit() else None
        found.append(
            CouponCandidate(
                course_id=cid,
                slug=slug,
                coupon_code=code,
                title=slug.replace("-", " ").title(),
                source=source,
                url=f"https://www.udemy.com/course/{slug}/?couponCode={code}",
            )
        )
    return found


def scrape_real_discount(sess, pages: int = 20) -> list[CouponCandidate]:
    out: list[CouponCandidate] = []
    empty_streak = 0
    for p in range(1, pages + 1):
        try:
            r = sess.get(
                f"https://cdn.real.discount/api/courses?page={p}&limit=100&sortBy=sale_start",
                timeout=15,
            )
            if r.status_code != 200:
                empty_streak += 1
                if empty_streak >= 3:
                    break
                continue
            items = r.json().get("items") or []
            if not items:
                break
            page_added = 0
            for it in items:
                if float(it.get("sale_price") or 0) > 0:
                    continue
                url = str(it.get("url") or "")
                m = COUPON_URL_RE.search(url)
                if not m:
                    continue
                slug, code = m.group(1), m.group(2)
                cid = int(slug) if slug.isdigit() else None
                out.append(
                    CouponCandidate(
                        course_id=cid,
                        slug=slug,
                        coupon_code=code,
                        title=str(it.get("name") or slug),
                        source="RealDiscount",
                        url=url,
                        category=str(it.get("category") or ""),
                        language=str(it.get("language") or ""),
                        rating=float(it.get("rating") or 0.0),
                    )
                )
                page_added += 1
            empty_streak = 0 if page_added > 0 else empty_streak + 1
            if empty_streak >= 3:
                break
        except Exception as exc:
            logger.debug(f"RealDiscount page {p} note: {exc}")
    return out


_SKIP_PATH_RE = re.compile(
    r"/(?:all|page|category|tag|wp-|author|contact|about|privacy|terms|login|register|feed|comments|cart|checkout|cdn-cgi)(?:/|$)"
    r"|\.(?:css|js|png|jpe?g|gif|svg|webp|ico|pdf|zip)$",
    re.I,
)


def _scrape_single_html_source(src_name: str, index_urls: list[str], max_inner: int = 75) -> list[CouponCandidate]:
    """Scrapes paginated index pages + up to max_inner course pages + 2-hop /go/ links for one coupon site."""
    candidates: list[CouponCandidate] = []
    seen_inner: list[str] = []
    seen_inner_set: set[str] = set()
    try:
        sess = _make_http_session()
    except Exception:
        return candidates

    for index_url in index_urls:
        try:
            r = sess.get(index_url, timeout=12)
            if r.status_code != 200:
                continue
            candidates.extend(_extract_udemy_candidates_from_html(r.text, src_name))
            domain = urllib.parse.urlparse(index_url).netloc
            raw_hrefs = re.findall(r'href=["\']([^"\'#]+)["\']', r.text, flags=re.IGNORECASE)
            for h in raw_hrefs:
                full = urllib.parse.urljoin(index_url, h.strip())
                pu = urllib.parse.urlparse(full)
                if pu.netloc != domain or full.rstrip("/") == index_url.rstrip("/"):
                    continue
                if _SKIP_PATH_RE.search(pu.path) or len(pu.path.strip("/")) < 3:
                    continue
                if full not in seen_inner_set:
                    seen_inner_set.add(full)
                    seen_inner.append(full)
                if len(seen_inner) >= max_inner:
                    break
            if len(seen_inner) >= max_inner:
                break
        except Exception as exc:
            logger.debug(f"{src_name} index {index_url} note: {exc}")

    for lk in seen_inner[:max_inner]:
        try:
            ir = sess.get(lk, timeout=8, allow_redirects=True)
            if ir.status_code != 200:
                continue
            candidates.extend(_extract_udemy_candidates_from_html(ir.url, src_name))
            candidates.extend(_extract_udemy_candidates_from_html(ir.text, src_name))
            go_hrefs = re.findall(
                r'href=["\']([^"\']*(?:/go/|/out/|couponami\.com/go)[^"\']*)["\']',
                ir.text,
                flags=re.I,
            )
            for gh in go_hrefs[:3]:
                g_url = urllib.parse.urljoin(lk, gh.strip())
                try:
                    gr = sess.get(g_url, timeout=8, allow_redirects=True)
                    candidates.extend(_extract_udemy_candidates_from_html(gr.url, src_name))
                    if gr.status_code == 200:
                        candidates.extend(_extract_udemy_candidates_from_html(gr.text, src_name))
                except Exception:
                    pass
        except Exception:
            pass
    return candidates


def scrape_html_coupon_pages(sess) -> list[CouponCandidate]:
    """Parallel-scrapes DiscUdemy, Coursevania, TutorialBar, UdemyFreebies, CouponScorpion, IDownloadCoupon, and E-next."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    source_pages: list[tuple[str, list[str]]] = [
        ("DiscUdemy", [f"https://www.discudemy.com/all/{p}" for p in range(1, 6)]),
        ("UdemyFreebies", [f"https://www.udemyfreebies.com/free-udemy-courses/{p}" for p in range(1, 5)]),
        ("TutorialBar", ["https://www.tutorialbar.com/all-courses/"] + [f"https://www.tutorialbar.com/all-courses/page/{p}/" for p in range(2, 5)]),
        ("IDownloadCoupon", ["https://idownloadcoupon.com/"] + [f"https://idownloadcoupon.com/page/{p}/" for p in range(2, 5)]),
        ("CouponScorpion", ["https://couponscorpion.com/", "https://couponscorpion.com/page/2/", "https://couponscorpion.com/page/3/"]),
        ("Coursevania", ["https://coursevania.com/courses/"]),
        ("E-next", ["https://jobs.e-next.in/course/udemy", "https://jobs.e-next.in/course/udemy/2", "https://jobs.e-next.in/course/udemy/3"]),
        ("OnlineCourses", ["https://www.onlinecourses.ooo/"] + [f"https://www.onlinecourses.ooo/page/{p}/" for p in range(2, 6)]),
    ]
    candidates: list[CouponCandidate] = []
    with ThreadPoolExecutor(max_workers=len(source_pages)) as pool:
        futs = [pool.submit(_scrape_single_html_source, name, urls) for name, urls in source_pages]
        for fut in as_completed(futs):
            try:
                candidates.extend(fut.result())
            except Exception as exc:
                logger.debug(f"HTML source worker note: {exc}")
    return candidates


def _udemy_headers(creds: dict[str, str], referer: str = "https://www.udemy.com/") -> dict[str, str]:
    at = creds.get("access_token", "")
    headers = {
        "Referer": referer,
        "Origin": "https://www.udemy.com",
        "X-Requested-With": "XMLHttpRequest",
        "x-checkout-is-mobile-app": "false",
        "Accept": "application/json, text/plain, */*",
    }
    if at:
        headers["Authorization"] = f"Bearer {at}"
        headers["X-Udemy-Authorization"] = f"Bearer {at}"
    if creds.get("csrf_token"):
        headers["X-CSRF-Token"] = creds["csrf_token"]
    return headers


def _udemy_cookies(creds: dict[str, str]) -> dict[str, str]:
    ck = {"access_token": creds.get("access_token", "")}
    if creds.get("client_id"):
        ck["client_id"] = creds["client_id"]
    if creds.get("csrf_token"):
        ck["csrftoken"] = creds["csrf_token"]
    return ck


def verify_udemy_session(sess, creds: dict[str, str]) -> tuple[bool, str]:
    if not creds.get("access_token"):
        return False, "No Udemy access_token configured."
    try:
        r = sess.get(
            f"{UDEMY_API_BASE}/contexts/me/?header=true",
            headers=_udemy_headers(creds),
            cookies=_udemy_cookies(creds),
            timeout=15,
        )
        if r.status_code in (401, 403):
            return False, f"Udemy session expired or blocked (HTTP {r.status_code})."
        if r.status_code != 200:
            return False, f"Unexpected status HTTP {r.status_code}"
        data = r.json()
        user_obj = (data.get("header") or {}).get("user") or data.get("user") or {}
        if not user_obj or not user_obj.get("id"):
            return False, "Udemy cookie invalid or logged out (user id missing)."
        disp = str(user_obj.get("display_name") or user_obj.get("name") or user_obj.get("email") or "Udemy User")
        return True, disp
    except Exception as exc:
        return False, str(exc)


def _resolve_course_id_from_slug(sess, creds: dict[str, str], slug: str) -> Optional[int]:
    if slug.isdigit():
        return int(slug)
    try:
        r = sess.get(
            f"{UDEMY_API_BASE}/courses/{slug}/?fields[course]=id,title",
            headers=_udemy_headers(creds),
            cookies=_udemy_cookies(creds),
            timeout=12,
        )
        if r.status_code == 200:
            cid = r.json().get("id")
            if cid:
                return int(cid)
    except Exception:
        pass
    return None


def _extract_retry_after_sec(resp_text: str, default: int = 65) -> int:
    m = re.search(r"Expected available in (\d+) second", resp_text or "", flags=re.IGNORECASE)
    if m:
        return max(5, min(int(m.group(1)) + 2, 120))
    return default


def _get_cached_slug_course_id(slug: str, db_path=DEFAULT_DB_PATH) -> Optional[int]:
    if not slug:
        return None
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=15.0) as conn:
        row = conn.execute("SELECT course_id FROM udemy_slug_cache WHERE slug = ?", (slug.lower(),)).fetchone()
    return int(row[0]) if row and row[0] else None


def _save_cached_slug_course_id(slug: str, course_id: int, db_path=DEFAULT_DB_PATH) -> None:
    if not slug or not course_id:
        return
    ensure_udemy_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO udemy_slug_cache (slug, course_id, cached_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
            (slug.lower(), int(course_id)),
        )
        conn.commit()


def verify_candidate_free_unowned(
    sess,
    creds: dict[str, str],
    cand: CouponCandidate,
) -> tuple[str, str]:
    """Verifies course ID, ownership, and 100% free (0.0) coupon price before checkout."""
    cid = cand.course_id or _get_cached_slug_course_id(cand.slug) or _resolve_course_id_from_slug(sess, creds, cand.slug)
    if not cid:
        return "skipped", "Course ID resolve failed"
    if not cand.course_id and not cand.slug.isdigit():
        _save_cached_slug_course_id(cand.slug, cid)
    cand.course_id = cid

    referer = cand.url or f"https://www.udemy.com/course/{cand.slug}/?couponCode={cand.coupon_code}"
    clc_url = (
        f"{UDEMY_API_BASE}/course-landing-components/{cid}/me/"
        f"?components=purchase,buy_button&couponCode={urllib.parse.quote(cand.coupon_code)}"
    )
    r = sess.get(clc_url, headers=_udemy_headers(creds, referer=referer), cookies=_udemy_cookies(creds), timeout=15)
    if r.status_code in (401, 403):
        return "auth_expired", f"HTTP {r.status_code}"
    if r.status_code == 429:
        return "rate_limited", str(_extract_retry_after_sec(r.text))
    if r.status_code != 200:
        return "failed", f"CLC HTTP {r.status_code}"

    pdata = (r.json().get("purchase") or {}).get("data") or {}
    if pdata.get("is_valid_student") or pdata.get("purchase_date"):
        return "already_owned", "Already enrolled"

    pricing = pdata.get("pricing_result") or {}
    price_obj = pricing.get("price") or {}
    raw_amt = price_obj.get("amount")
    amount = float(raw_amt) if raw_amt is not None else -1.0
    if amount != 0.0:
        return "expired_or_paid", f"Price is {amount} (coupon expired/limited)"
    if price_obj.get("currency"):
        cand.currency = str(price_obj["currency"]).upper()
    return "ready", "Verified 0.0 free"


def submit_checkout_items(
    sess,
    creds: dict[str, str],
    batch: list[CouponCandidate],
) -> tuple[str, str]:
    """Submits 1..5 verified 0.0 courses in a single checkout-submit call."""
    if not batch:
        return "failed", "Empty batch"
    referer = "https://www.udemy.com/payment/checkout/"
    items_payload = [
        {
            "buyable": {"id": str(c.course_id), "type": "course"},
            "discountInfo": {"code": c.coupon_code},
            "price": {"amount": 0, "currency": (c.currency or "INR").upper()},
        }
        for c in batch
    ]
    payload = {
        "checkout_environment": "Marketplace",
        "checkout_event": "Submit",
        "payment_info": {
            "method_id": "0",
            "payment_method": "free-method",
            "payment_vendor": "Free",
        },
        "shopping_info": {"items": items_payload, "is_cart": True},
    }
    chk = sess.post(
        "https://www.udemy.com/payment/checkout-submit/",
        json=payload,
        headers=_udemy_headers(creds, referer=referer),
        cookies=_udemy_cookies(creds),
        timeout=25,
    )
    if chk.status_code == 400 and len(batch) == 1 and not batch[0].coupon_code:
        chk = sess.post(
            f"{UDEMY_API_BASE}/users/me/subscribed-courses/",
            json={"course_id": batch[0].course_id},
            headers=_udemy_headers(creds, referer=referer),
            cookies=_udemy_cookies(creds),
            timeout=20,
        )
    if chk.status_code == 504:
        return "failed", "Checkout HTTP 504 (gateway timeout — retryable)"
    if chk.status_code in (200, 201):
        try:
            j = chk.json()
            if isinstance(j, dict) and j.get("status") == "failed":
                return "failed", f"Checkout failed: {j.get('message') or 'unknown'}"
        except Exception:
            pass
        return "enrolled", f"Enrolled {len(batch)} item(s)"
    if chk.status_code in (401, 403):
        return "auth_expired", f"Checkout HTTP {chk.status_code}"
    if chk.status_code == 429:
        return "rate_limited", str(_extract_retry_after_sec(chk.text))
    return "failed", f"Checkout HTTP {chk.status_code}"


def check_and_enroll_course(
    sess,
    creds: dict[str, str],
    cand: CouponCandidate,
) -> tuple[str, str]:
    """Single-course verify + enroll wrapper."""
    st, det = verify_candidate_free_unowned(sess, creds, cand)
    if st != "ready":
        return st, det
    return submit_checkout_items(sess, creds, [cand])


def _get_bot_token() -> str:
    keys = ("DEVI_TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN", "KIND_DOC_BOT_TOKEN")
    for k in keys:
        v = os.getenv(k, "").strip()
        if v:
            return v
    try:
        from dotenv import dotenv_values
        vals = dotenv_values(".env")
        for k in keys:
            v = (vals.get(k) or "").strip()
            if v:
                return v
    except Exception:
        pass
    return ""


def _resolve_udemy_hq_topic(token: str, hq_chat_id: int) -> Optional[int]:
    if not token or not hq_chat_id:
        return None
    try:
        with sqlite_session(DEFAULT_DB_PATH, timeout=15.0) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS telegram_hq_system_topics ("
                "topic_key TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, topic_id INTEGER NOT NULL, "
                "topic_title TEXT DEFAULT '', updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            row = conn.execute(
                "SELECT topic_id FROM telegram_hq_system_topics WHERE topic_key='udemy_auto_enroller' AND chat_id=?",
                (int(hq_chat_id),),
            ).fetchone()
            if row and row[0]:
                return int(row[0])
        data = urllib.parse.urlencode(
            {"chat_id": int(hq_chat_id), "name": "🎓 Udemy Auto-Enroller", "icon_color": 7322096}
        ).encode("utf-8")
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/createForumTopic", data=data)
        with urllib.request.urlopen(req, timeout=12) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        tid = (res.get("result") or {}).get("message_thread_id")
        if tid:
            with sqlite_session(DEFAULT_DB_PATH, timeout=15.0, immediate=True) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO telegram_hq_system_topics (topic_key, chat_id, topic_id, topic_title, updated_at) "
                    "VALUES ('udemy_auto_enroller', ?, ?, '🎓 Udemy Auto-Enroller', CURRENT_TIMESTAMP)",
                    (int(hq_chat_id), int(tid)),
                )
                conn.commit()
            return int(tid)
    except Exception as exc:
        logger.debug(f"Udemy HQ topic resolve note: {exc}")
    return None


def _send_telegram_admin_alert(text: str, dm_admins: bool = True) -> None:
    token = _get_bot_token()
    if not token:
        return
    hq_id = int(os.getenv("ADMIN_HUB_CHAT_ID", "-1003942399840") or -1003942399840)
    try:
        tid = _resolve_udemy_hq_topic(token, hq_id)
        payload = {"chat_id": hq_id, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": "true"}
        if tid:
            payload["message_thread_id"] = tid
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=urllib.parse.urlencode(payload).encode("utf-8"),
        )
        with urllib.request.urlopen(req, timeout=12):
            pass
    except Exception as exc:
        logger.debug(f"Telegram HQ alert note: {exc}")

    if not dm_admins:
        return
    for adm in ADMIN_IDS:
        try:
            data = urllib.parse.urlencode(
                {"chat_id": adm, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": "true"}
            ).encode("utf-8")
            req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
            with urllib.request.urlopen(req, timeout=12):
                pass
        except Exception as exc:
            logger.debug(f"Telegram alert note ({adm}): {exc}")


def run_udemy_auto_enroll_sync(
    max_enrollments: int = 25,
    notify_telegram: bool = True,
    db_path=DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """
    Runs full multi-source scrape -> deduplicate -> verify 0.0 -> enroll cycle.
    """
    creds = load_udemy_credentials(db_path)
    sess = _make_http_session()
    ok, user_info = verify_udemy_session(sess, creds)
    if not ok:
        _update_udemy_status("expired", summary=user_info, db_path=db_path)
        if notify_telegram:
            _send_telegram_admin_alert(
                "⚠️ <b>Udemy Auto-Enroller: Login / Cookie Expired!</b>\n"
                f"Reason: <code>{html.escape(user_info)}</code>\n\n"
                "Refresh karne ke liye DM me bhejein:\n"
                "<code>/udemy_cookie access_token=...; client_id=...</code>"
            )
        return {"ok": False, "error": user_info, "enrolled": 0, "owned": 0, "expired": 0}

    _update_udemy_status("active", account_name=user_info, db_path=db_path)
    run_started_t = time.monotonic()
    known_ids = _get_known_course_ids(db_path)

    all_cands = scrape_real_discount(sess, pages=45) + scrape_html_coupon_pages(sess)
    dedup_cands: list[CouponCandidate] = []
    seen_keys: set[tuple[str, str]] = set()
    for c in all_cands:
        if c.course_id and c.course_id in known_ids:
            continue
        k = (c.slug.lower(), c.coupon_code)
        if k in seen_keys:
            continue
        seen_keys.add(k)
        dedup_cands.append(c)

    raw_src_counts: dict[str, int] = {}
    for c in all_cands:
        raw_src_counts[c.source] = raw_src_counts.get(c.source, 0) + 1
    fresh_src_counts: dict[str, int] = {}
    for c in dedup_cands:
        fresh_src_counts[c.source] = fresh_src_counts.get(c.source, 0) + 1

    if notify_telegram:
        raw_src_str = ", ".join(f"{k}:{v}" for k, v in sorted(raw_src_counts.items())) or "None"
        fresh_src_str = ", ".join(f"{k}:{v}" for k, v in sorted(fresh_src_counts.items())) or "None"
        _send_telegram_admin_alert(
            f"🚀 <b>Udemy 8h Auto-Enroller Run Started</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Account:</b> <code>{html.escape(user_info)}</code>\n"
            f"🌐 <b>Total Scraped:</b> <code>{len(all_cands)}</code> ({html.escape(raw_src_str)})\n"
            f"🆕 <b>Fresh (Unseen) Candidates:</b> <code>{len(dedup_cands)}</code> ({html.escape(fresh_src_str)})\n"
            f"🛡️ <b>Pacing:</b> <code>2.5-4.5s probe | 15-25s batch | 5-item cart</code>",
            dm_admins=False,
        )

    enrolled_titles: list[str] = []
    ready_batch: list[CouponCandidate] = []
    owned_cnt = 0
    expired_cnt = 0
    failed_cnt = 0
    consecutive_throttles = 0
    auth_broken = False
    BATCH_SIZE = 5
    MAX_CONSECUTIVE_THROTTLES = 5
    pace_delays = os.getenv("UDEMY_NO_SLEEP", "0") != "1" and "PYTEST_CURRENT_TEST" not in os.environ

    def _flush_batch() -> None:
        nonlocal failed_cnt, auth_broken, consecutive_throttles
        if not ready_batch or auth_broken:
            return
        b_status, b_detail = submit_checkout_items(sess, creds, ready_batch)
        if b_status == "rate_limited":
            consecutive_throttles += 1
            wait_s = int(b_detail) if str(b_detail).isdigit() else 65
            logger.info(f"⏳ Batch checkout 429 — sleeping {wait_s}s and retrying {len(ready_batch)} items...")
            if pace_delays:
                time.sleep(wait_s)
            b_status, b_detail = submit_checkout_items(sess, creds, ready_batch)
        if b_status == "auth_expired":
            auth_broken = True
            ready_batch.clear()
            return
        if b_status == "enrolled":
            consecutive_throttles = 0
            batch_lines = []
            for c in ready_batch:
                if c.course_id:
                    _record_course_result(c.course_id, c.slug, c.title, c.coupon_code, c.source, "enrolled", db_path=db_path)
                    known_ids.add(c.course_id)
                enrolled_titles.append(f"{c.title} [{c.source}]")
                batch_lines.append(f"• <b>{html.escape(c.title[:60])}</b> [<code>{html.escape(c.source)}</code>]")
            if notify_telegram and batch_lines:
                _send_telegram_admin_alert(
                    f"✅ <b>Enrolled Batch (+{len(batch_lines)} | Total: {len(enrolled_titles)})</b>\n" + "\n".join(batch_lines),
                    dm_admins=False,
                )
            if pace_delays:
                time.sleep(random.uniform(15.0, 25.0))
        else:
            # Fallback to single-item checkout so 1 bad coupon in a batch never blocks the other 4
            for c in ready_batch:
                s_st, s_det = submit_checkout_items(sess, creds, [c])
                if s_st == "rate_limited":
                    consecutive_throttles += 1
                    if pace_delays:
                        time.sleep(int(s_det) if str(s_det).isdigit() else 65)
                    s_st, s_det = submit_checkout_items(sess, creds, [c])
                if s_st == "auth_expired":
                    auth_broken = True
                    break
                if c.course_id and s_st != "rate_limited":
                    _record_course_result(c.course_id, c.slug, c.title, c.coupon_code, c.source, s_st, db_path=db_path)
                    known_ids.add(c.course_id)
                if s_st == "enrolled":
                    consecutive_throttles = 0
                    enrolled_titles.append(f"{c.title} [{c.source}]")
                    if pace_delays:
                        time.sleep(random.uniform(6.0, 10.0))
                else:
                    failed_cnt += 1
        ready_batch.clear()

    for cand in dedup_cands:
        if consecutive_throttles >= MAX_CONSECUTIVE_THROTTLES:
            logger.warning("🛡️ Circuit breaker triggered after 5 consecutive Udemy 429 throttles — stopping safely.")
            break
        if max_enrollments > 0 and (len(enrolled_titles) + len(ready_batch)) >= max_enrollments:
            break
        if pace_delays:
            time.sleep(random.uniform(2.5, 4.5))
        status, detail = verify_candidate_free_unowned(sess, creds, cand)
        if status == "rate_limited":
            consecutive_throttles += 1
            wait_s = int(detail) if str(detail).isdigit() else 65
            logger.info(f"⏳ Udemy 429 throttle hit — sleeping {wait_s}s and retrying {cand.slug}...")
            if pace_delays:
                time.sleep(wait_s)
            status, detail = verify_candidate_free_unowned(sess, creds, cand)
        if status == "auth_expired":
            auth_broken = True
            break
        if status == "rate_limited":
            continue
        consecutive_throttles = 0
        if status == "ready":
            ready_batch.append(cand)
            if len(ready_batch) >= BATCH_SIZE:
                _flush_batch()
            if auth_broken:
                break
            continue
        if cand.course_id:
            _record_course_result(
                cand.course_id, cand.slug, cand.title, cand.coupon_code, cand.source, status, db_path=db_path
            )
            known_ids.add(cand.course_id)
        if status == "already_owned":
            owned_cnt += 1
        elif status == "expired_or_paid":
            expired_cnt += 1
        else:
            failed_cnt += 1

    _flush_batch()

    summary = (
        f"Enrolled: {len(enrolled_titles)} | Already Owned: {owned_cnt} | "
        f"Expired/Paid: {expired_cnt} | Scanned: {len(dedup_cands)}"
    )
    if auth_broken:
        _update_udemy_status("expired", summary=f"Auth expired mid-run ({summary})", db_path=db_path)
    else:
        _update_udemy_status("active", summary=summary, account_name=user_info, db_path=db_path)
    prune_info = prune_udemy_dump(db_path=db_path)

    if notify_telegram:
        elapsed_s = int(time.monotonic() - run_started_t)
        dur_str = f"{elapsed_s // 60}m {elapsed_s % 60}s" if elapsed_s >= 60 else f"{elapsed_s}s"
        sample_list = "\n".join(f"• {html.escape(t[:65])}" for t in enrolled_titles[:15])
        extra = f"\n<i>...and {len(enrolled_titles) - 15} more</i>" if len(enrolled_titles) > 15 else ""
        src_counts: dict[str, int] = {}
        for c in dedup_cands:
            src_counts[c.source] = src_counts.get(c.source, 0) + 1
        src_summary = ", ".join(f"{k}:{v}" for k, v in sorted(src_counts.items())) or "None"
        life = get_udemy_stats(db_path=db_path)
        from datetime import datetime, timedelta, timezone
        ist_next = (datetime.now(timezone.utc) + timedelta(hours=13, minutes=30)).strftime("%d-%b %I:%M %p IST")
        cb_note = " ⚠️ (Paused early by 429 Circuit Breaker)" if consecutive_throttles >= MAX_CONSECUTIVE_THROTTLES else ""
        msg = (
            f"🎓 <b>Udemy 8h Auto-Enroller Deep Report</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>Account:</b> <code>{html.escape(user_info)}</code> | ⏱️ <b>Duration:</b> <code>{dur_str}</code>\n"
            f"✅ <b>New Enrolled (This Run):</b> <code>{len(enrolled_titles)}</code>{cb_note}\n"
            f"♻️ <b>Already Owned:</b> <code>{owned_cnt}</code> | ⏳ <b>Expired/Paid:</b> <code>{expired_cnt}</code>\n"
            f"⚠️ <b>Failed:</b> <code>{failed_cnt}</code> | 🔍 <b>Scanned:</b> <code>{len(dedup_cands)}</code>\n"
            f"📊 <b>Lifetime Totals:</b> ✅ <code>{life['total_enrolled']}</code> enrolled | ♻️ <code>{life['total_owned']}</code> owned | 📦 <code>{life['total_tracked']}</code> tracked\n"
            f"🌐 <b>Sources Scanned:</b> <code>{html.escape(src_summary)}</code>\n"
            f"🧹 <b>Auto-Clean:</b> <code>{prune_info['pruned_rows']} old rows | log_rot={prune_info['log_rotated']}</code>\n"
            f"⏰ <b>Next Auto-Run:</b> <code>{ist_next} (Every 8h)</code>\n"
        )
        if sample_list:
            msg += f"\n📚 <b>Newly Added:</b>\n{sample_list}{extra}\n"
        if auth_broken:
            msg += "\n⚠️ <b>Session expired mid-run!</b> Send <code>/udemy_cookie ...</code> to refresh."
        _send_telegram_admin_alert(msg)

    return {
        "ok": not auth_broken,
        "account_name": user_info,
        "enrolled": len(enrolled_titles),
        "owned": owned_cnt,
        "expired": expired_cnt,
        "failed": failed_cnt,
        "scanned": len(dedup_cands),
        "summary": summary,
    }


async def run_udemy_auto_enroll_async(max_enrollments: int = 25, notify_telegram: bool = True) -> dict[str, Any]:
    return await asyncio.to_thread(run_udemy_auto_enroll_sync, max_enrollments, notify_telegram)


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Kind Doctor Udemy Auto-Enroller")
    parser.add_argument("--run", action="store_true", help="Run full 8h coupon scrape & enrollment")
    parser.add_argument("--status", action="store_true", help="Print current Udemy status")
    parser.add_argument("--max", type=int, default=int(os.getenv("UDEMY_MAX_PER_RUN", "25")), help="Max enrollments per run (0=unlimited)")
    parser.add_argument("--no-notify", action="store_true", help="Suppress Telegram alert")
    args = parser.parse_args()

    if args.status:
        print(json.dumps(get_udemy_stats(), indent=2))
    else:
        res = run_udemy_auto_enroll_sync(max_enrollments=args.max, notify_telegram=not args.no_notify)
        print(json.dumps(res, indent=2))
