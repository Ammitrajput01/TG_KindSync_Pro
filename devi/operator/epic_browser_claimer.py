"""
Kind Doctor Persistent Mini-Browser Hub & Safe Epic Games Claimer (Windows/Desktop).
Uses `nodriver` with an anchored persistent profile (`<repo>/data/kind_doctor_browser_profile`)
so Epic Games, Steam, and Udemy stay signed in. Never bypasses CAPTCHA/anti-bot gates;
pauses visibly for user completion if Epic renders a visible hCaptcha iframe.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from pathlib import Path
from typing import Any

from devi.memory.sqlite_factory import DEFAULT_DB_PATH, sqlite_session
from devi.operator.game_radar import (
    FreeGameItem,
    _make_http_session,
    ensure_game_radar_tables,
    fetch_epic_android_free_games,
    fetch_epic_free_games,
)

logger = logging.getLogger("DEVI.EpicBrowserClaimer")

DEFAULT_PROFILE_DIR = DEFAULT_DB_PATH.parent / "data" / "kind_doctor_browser_profile"


def get_unclaimed_epic_items(db_path=DEFAULT_DB_PATH) -> list[FreeGameItem]:
    """Fetches active Epic PC & weekly Android freebies (non-region-locked) not yet claimed."""
    ensure_game_radar_tables(db_path)
    sess = _make_http_session()
    try:
        candidates = fetch_epic_free_games(sess) + [
            it for it in fetch_epic_android_free_games(sess) if it.store == "Epic Games Mobile"
        ]
    finally:
        with suppress(Exception):
            sess.close()
    with sqlite_session(db_path, timeout=15.0, read_only=True) as conn:
        claimed_keys = {
            r[0] for r in conn.execute(
                "SELECT giveaway_key FROM game_claimed_history WHERE giveaway_key LIKE 'epic%'"
            ).fetchall()
        }
    return [
        it for it in candidates
        if "·" not in (it.platform or "")
        and it.giveaway_key not in claimed_keys
        and f"epic_claimed:{it.title}" not in claimed_keys
    ]


def mark_epic_claimed(item: FreeGameItem, db_path=DEFAULT_DB_PATH) -> None:
    ensure_game_radar_tables(db_path)
    with sqlite_session(db_path, timeout=15.0, immediate=True) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO game_claimed_history (giveaway_key, title, store, platform, claim_url) "
            "VALUES (?, ?, ?, ?, ?)",
            (item.giveaway_key, item.title[:200], item.store[:60], item.platform[:80], item.claim_url[:300]),
        )
        conn.commit()


async def open_login_hub(profile_dir: Path = DEFAULT_PROFILE_DIR) -> None:
    """Opens the persistent Kind Doctor mini-browser with Epic, Steam, and Udemy tabs."""
    import nodriver as uc

    profile_dir.mkdir(parents=True, exist_ok=True)
    browser = await uc.start(user_data_dir=str(profile_dir.resolve()), headless=False)
    try:
        tab = await browser.get("https://store.epicgames.com/en-US/free-games")
        await tab.sleep(1.0)
        await browser.get("https://store.steampowered.com/login/", new_tab=True)
        await browser.get("https://www.udemy.com/", new_tab=True)
        print("LOGIN_HUB_OPEN:", str(profile_dir.resolve()))
        print("Sign in once in this browser; press Ctrl+C here when finished.")
        while True:
            await asyncio.sleep(5)
    finally:
        with suppress(Exception):
            browser.stop()


async def _find_exact_button(tab, labels: tuple[str, ...]):
    """Checks visible button elements by exact normalized label (avoids fuzzy raw-HTML false positives)."""
    want = [lb.lower() for lb in labels]
    try:
        res = await tab.evaluate(
            f"""(() => {{
                const targets = {want!r};
                const els = Array.from(document.querySelectorAll('button, [role="button"], a'));
                for (const el of els) {{
                    const rect = el.getBoundingClientRect();
                    if (!rect || rect.width === 0 || rect.height === 0) continue;
                    const t = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ').toLowerCase();
                    if (targets.includes(t)) return t;
                }}
                return '';
            }})()"""
        )
        return str(res or "").strip().lower()
    except Exception:
        return ""


async def _has_visible_hcaptcha_iframe(tab) -> bool:
    try:
        return bool(await tab.evaluate(
            """(() => {
                const f = document.querySelector('iframe[src*="hcaptcha.com"]');
                if (!f) return false;
                const r = f.getBoundingClientRect();
                return !!(r && r.width > 50 && r.height > 50);
            })()"""
        ))
    except Exception:
        return False


async def _click_exact_button(tab, labels: tuple[str, ...]) -> bool:
    want = [lb.lower() for lb in labels]
    try:
        return bool(await tab.evaluate(
            f"""(() => {{
                const targets = {want!r};
                const els = Array.from(document.querySelectorAll('button, [role="button"]'));
                for (const el of els) {{
                    const rect = el.getBoundingClientRect();
                    if (!rect || rect.width === 0 || rect.height === 0) continue;
                    const t = (el.innerText || el.textContent || '').trim().replace(/\\s+/g, ' ').toLowerCase();
                    if (targets.includes(t) && !el.disabled) {{
                        el.click();
                        return true;
                    }}
                }}
                return false;
            }})()"""
        ))
    except Exception:
        return False


async def claim_epic_via_browser(
    profile_dir: Path = DEFAULT_PROFILE_DIR,
    db_path=DEFAULT_DB_PATH,
    wait_for_captcha_sec: int = 90,
) -> dict[str, Any]:
    """Opens unclaimed Epic freebies in persistent Chrome profile with visible DOM checks (no CAPTCHA bypass)."""
    import nodriver as uc

    items = get_unclaimed_epic_items(db_path=db_path)
    if not items:
        return {"ok": True, "checked": 0, "claimed": [], "captcha_pending": [], "login_required": False, "errors": []}

    profile_dir.mkdir(parents=True, exist_ok=True)
    browser = await uc.start(user_data_dir=str(profile_dir.resolve()), headless=False)
    claimed: list[str] = []
    captcha_pending: list[str] = []
    errors: list[str] = []
    login_required = False

    try:
        for it in items:
            try:
                target_url = (
                    f"https://store.epicgames.com/purchase?offers=1-{it.namespace}-{it.offer_id}"
                    if (it.namespace and it.offer_id)
                    else it.claim_url
                )
                tab = await browser.get(target_url)
                await tab.sleep(3.5)

                cur_url = str(await tab.evaluate("location.href") or "").lower()
                if "/id/login" in cur_url:
                    login_required = True
                    captcha_pending.append(f"{it.title} (Login required)")
                    break

                if await _find_exact_button(tab, ("in library", "owned")):
                    mark_epic_claimed(it, db_path=db_path)
                    claimed.append(f"{it.title} (Already in Library)")
                    continue

                if await _click_exact_button(tab, ("get", "add to library")):
                    await tab.sleep(3.0)

                if await _has_visible_hcaptcha_iframe(tab):
                    logger.info(f"CAPTCHA_VISIBLE for {it.title}: waiting up to {wait_for_captcha_sec}s for manual solve.")
                    waited = 0
                    while waited < max(1, wait_for_captcha_sec):
                        await tab.sleep(3.0)
                        waited += 3
                        if not await _has_visible_hcaptcha_iframe(tab):
                            break

                if await _click_exact_button(tab, ("place order",)):
                    await tab.sleep(4.0)

                body_txt = str(await tab.evaluate("(document.body && document.body.innerText) || ''") or "").lower()
                if (
                    "thank you for buying" in body_txt
                    or "thank you for your order" in body_txt
                    or await _find_exact_button(tab, ("in library", "owned"))
                ):
                    mark_epic_claimed(it, db_path=db_path)
                    claimed.append(it.title)
                else:
                    captcha_pending.append(it.title)
            except Exception as exc:
                logger.warning(f"Epic browser claim error for {it.title}: {exc}")
                errors.append(f"{it.title}: {exc}")
    finally:
        with suppress(Exception):
            browser.stop()

    return {
        "ok": not login_required and not errors,
        "checked": len(items),
        "claimed": claimed,
        "captcha_pending": captcha_pending,
        "login_required": login_required,
        "errors": errors,
    }


if __name__ == "__main__":
    import argparse
    import json
    import sys

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    p = argparse.ArgumentParser(description="Kind Doctor Persistent Mini-Browser & Epic Claimer")
    p.add_argument("--login-hub", action="store_true", help="Open persistent mini-browser for Epic/Steam/Udemy sign-in")
    p.add_argument("--claim-epic", action="store_true", help="Auto-claim unclaimed Epic freebies in persistent browser")
    p.add_argument("--db", default=str(DEFAULT_DB_PATH), help="Path to SQLite database")
    p.add_argument("--profile", default=str(DEFAULT_PROFILE_DIR), help="Path to persistent browser profile directory")
    p.add_argument("--wait-captcha", type=int, default=90, help="Seconds to pause visibly for manual hCaptcha completion")
    args = p.parse_args()
    if args.login_hub:
        asyncio.run(open_login_hub(profile_dir=Path(args.profile)))
    elif args.claim_epic:
        res = asyncio.run(
            claim_epic_via_browser(
                profile_dir=Path(args.profile),
                db_path=Path(args.db),
                wait_for_captcha_sec=args.wait_captcha,
            )
        )
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("ok") else 1)
