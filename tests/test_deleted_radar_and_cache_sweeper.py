import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from devi.operator import deleted_radar
from devi.operator import media_downloader


def test_sweep_stale_cache_respects_24h_and_protected(tmp_path, monkeypatch):
    monkeypatch.setattr(media_downloader, "DOWNLOADS_DIR", tmp_path)
    old_file = tmp_path / "stale_orphan.part"
    fresh_file = tmp_path / "active_download.mp4"
    protected_old = tmp_path / "protected_old.mp4"

    old_file.write_bytes(b"123456")
    fresh_file.write_bytes(b"abcdef")
    protected_old.write_bytes(b"xyz")

    stale_ts = time.time() - (26 * 3600)
    os.utime(old_file, (stale_ts, stale_ts))
    os.utime(protected_old, (stale_ts, stale_ts))

    res = media_downloader.MediaDownloaderEngine.sweep_stale_cache(
        max_age_hours=24.0, active_paths={str(protected_old)}
    )
    assert res["deleted_count"] == 1
    assert res["freed_bytes"] == 6
    assert not old_file.exists()
    assert fresh_file.exists()
    assert protected_old.exists()


def test_deleted_radar_record_and_pop(tmp_path, monkeypatch):
    import sqlite3

    db_file = tmp_path / "radar_test.sqlite"
    monkeypatch.setattr(deleted_radar, "get_db_conn", lambda: sqlite3.connect(db_file))

    deleted_radar.record_message(
        chat_id=-10012345,
        msg_id=42,
        sender_id=999,
        sender_name="@student",
        chat_title="Study Group",
        text="Important message before delete",
        media_type="text",
    )
    popped = deleted_radar.pop_deleted_records(-10012345, [42, 999])
    assert len(popped) == 1
    assert popped[0]["text"] == "Important message before delete"
    assert popped[0]["sender_name"] == "@student"
    # Second pop returns empty (no duplicate alerts)
    assert deleted_radar.pop_deleted_records(-10012345, [42]) == []


def test_per_chat_deleted_topic_meta():
    k1, t1 = deleted_radar.format_deleted_topic_meta(-100111, "Study Help 2.0")
    k2, t2 = deleted_radar.format_deleted_topic_meta(-100222, "BE Mine")
    assert k1 == "deleted_radar:-100111"
    assert k2 == "deleted_radar:-100222"
    assert k1 != k2
    assert "Study Help 2.0" in t1
    assert len(t1) <= 64 and len(t2) <= 64


def test_bot_security_delete_hq_relay(monkeypatch):
    import asyncio
    from devi.operator import telegram_bot as tb

    sent_calls = []

    class DummyBot:
        token = "dummy-tok"
        master_admin_ids = (1553619403, 759038032)

        async def _send_message(self, session, chat_id, text, message_thread_id=None, parse_mode=None):
            sent_calls.append((chat_id, message_thread_id, text))
            return 1

    async def _fake_resolve(session, tok, hq_id, t_key, t_title):
        assert t_key == "deleted_radar:-100999"
        return 777

    monkeypatch.setattr(deleted_radar, "resolve_hq_topic", _fake_resolve)
    bot = DummyBot()
    asyncio.run(
        tb.DeviTelegramBot._log_bot_security_delete_to_hq(
            bot,
            session=None,
            chat_id=-100999,
            chat_title="Study Help 2.0",
            sender={"id": 555, "username": "student1"},
            msg_id=88,
            reason="Phone Number / Contact Leak",
            content="Call me at 9876543210",
        )
    )
    assert len(sent_calls) == 3  # HQ topic + 2 Admin DMs
    assert sent_calls[0][1] == 777
    assert "9876543210" in sent_calls[0][2]
    assert "Phone Number / Contact Leak" in sent_calls[0][2]


def test_cross_account_delete_dedup():
    from devi.operator.deleted_radar import _is_duplicate_relay

    assert _is_duplicate_relay(-100999888, 4242, ttl_sec=5.0) is False
    assert _is_duplicate_relay(-100999888, 4242, ttl_sec=5.0) is True
    assert _is_duplicate_relay(-100999888, 4243, ttl_sec=5.0) is False

