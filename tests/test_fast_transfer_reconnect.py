import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
AGENTS_DIR = ROOT / ".agents"
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

import fast_transfer
from free_ai_hub.client import FreeAIClient, FreeAIResponse


class _DummySender:
    def __init__(self, fail_first: bool = False):
        self.fail_first = fail_first
        self.disconnected = False

    async def disconnect(self):
        self.disconnected = True


class _DummyClient:
    def __init__(self, exc_to_raise: Exception):
        self.exc_to_raise = exc_to_raise
        self.calls = 0

    async def _call(self, sender, request):
        self.calls += 1
        if getattr(sender, "fail_first", False):
            raise self.exc_to_raise
        return SimpleNamespace(bytes=b"ok-chunk")


@pytest.mark.asyncio
async def test_download_sender_reconnects_on_connection_error(monkeypatch):
    async def _no_sleep(_):
        return None

    monkeypatch.setattr(fast_transfer.asyncio, "sleep", _no_sleep)
    bad_sender = _DummySender(fail_first=True)
    good_sender = _DummySender(fail_first=False)
    reconnects = 0

    async def _reconnect():
        nonlocal reconnects
        reconnects += 1
        return good_sender

    client = _DummyClient(ConnectionError("Cannot send requests while disconnected"))
    ds = fast_transfer.DownloadSender(
        client, bad_sender, file=SimpleNamespace(), offset=0, limit=512, stride=512, count=1, reconnect_fn=_reconnect
    )
    chunk = await ds.next()
    assert chunk == b"ok-chunk"
    assert bad_sender.disconnected is True
    assert reconnects == 1
    assert ds.remaining == 0


@pytest.mark.asyncio
async def test_upload_sender_reconnects_on_value_error(monkeypatch):
    async def _no_sleep(_):
        return None

    monkeypatch.setattr(fast_transfer.asyncio, "sleep", _no_sleep)
    bad_sender = _DummySender(fail_first=True)
    good_sender = _DummySender(fail_first=False)

    async def _reconnect():
        return good_sender

    client = _DummyClient(ValueError("Request was unsuccessful 6 time(s)"))
    loop = asyncio.get_running_loop()
    us = fast_transfer.UploadSender(
        client, bad_sender, file_id=123, part_count=1, big=False, index=0, stride=1, loop=loop
    )
    us.reconnect_fn = _reconnect
    await us.next(b"payload")
    await us.wait_done()
    assert bad_sender.disconnected is True
    assert us.request.file_part == 1


@pytest.mark.asyncio
async def test_free_ai_hub_health_check_handles_none_text(monkeypatch):
    client = FreeAIClient()

    async def _fake_query(**kwargs):
        return FreeAIResponse(
            provider=kwargs["provider"],
            model=kwargs["model"],
            text=None,
            latency_ms=12.5,
        )

    monkeypatch.setattr(client.config, "get_api_key", lambda _: "dummy-key")
    monkeypatch.setattr(client, "query", _fake_query)
    res = await client.benchmark_provider("openrouter")
    assert res["status"] == "online"
    assert res["sample_response"] == ""

