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

