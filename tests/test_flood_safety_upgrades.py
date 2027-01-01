import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from telethon.tl.types import InputPeerChannel

import tg_kindsync_pro as tgk


@pytest.mark.asyncio
async def test_token_bucket_rate_budgeter_caps_cooldown():
    rb = tgk.RateBudgeter(max_per_minute=180, burst=2)
    assert rb.tokens == 2.0
    await rb.pace()
    await rb.pace()
    assert rb.tokens < 1.0
    rb.record_flood_wait(900)
    assert rb.tokens == 0.0
    assert (rb.cooldown_until - time.time()) <= 61.0


@pytest.mark.asyncio
async def test_resolve_cached_input_peer_ram_and_sqlite(tmp_path):
    dbp = str(tmp_path / "peer_cache.sqlite")
    tgk._INPUT_PEER_RAM_CACHE.clear()
    fake_peer = InputPeerChannel(channel_id=123456, access_hash=987654321)
    client = MagicMock()
    client.get_input_entity = AsyncMock(return_value=fake_peer)

    p1 = await tgk.resolve_cached_input_peer(client, "@testchannel", db_path=dbp)
    assert isinstance(p1, InputPeerChannel)
    assert p1.channel_id == 123456
    assert client.get_input_entity.call_count == 1

    # Second lookup hits RAM cache
    p2 = await tgk.resolve_cached_input_peer(client, "@testchannel", db_path=dbp)
    assert isinstance(p2, InputPeerChannel)
    assert p2.access_hash == 987654321
    assert client.get_input_entity.call_count == 1

    # Clear RAM and verify SQLite persistence avoids Telegram API lookup
    tgk._INPUT_PEER_RAM_CACHE.clear()
    p3 = await tgk.resolve_cached_input_peer(client, "@testchannel", db_path=dbp)
    assert isinstance(p3, InputPeerChannel)
    assert p3.channel_id == 123456
    assert client.get_input_entity.call_count == 1


@pytest.mark.asyncio
async def test_deferred_flood_queue_roundtrip(tmp_path):
    sm = tgk.StateManager(str(tmp_path / "defer.sqlite"))
    await sm.start()
    try:
        await sm.defer_flood_item("-100111", 42, "-100222", 7, 120.0, "FloodWait 120s")
        not_ready = await sm.pop_ready_deferred_items(now_ts=time.time() + 10)
        assert not_ready == []
        ready = await sm.pop_ready_deferred_items(now_ts=time.time() + 200)
        assert len(ready) == 1
        assert ready[0][1] == 42
        assert ready[0][3] == 7
        assert await sm.pop_ready_deferred_items(now_ts=time.time() + 200) == []
    finally:
        await sm.close()


def test_balanced_safe_concurrency_defaults(monkeypatch):
    monkeypatch.delenv("UPLOAD_PARALLELISM", raising=False)
    monkeypatch.setattr(tgk.os, "cpu_count", lambda: 1)
    cc = tgk.AdaptiveSpeedCruiseControl()
    assert cc.current_concurrency == 12
    assert cc.max_concurrency == 16
    assert tgk.PerformanceConfig().upload_parallelism == 12
    monkeypatch.setenv("UPLOAD_PARALLELISM", "40")
    assert cc.get_concurrency() == 16

