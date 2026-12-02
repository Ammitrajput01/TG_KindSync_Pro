import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_check_topic_complete_skips_completed_and_close_when_failed(monkeypatch):
    import tg_kindsync_pro as mod
    import devi.operator.deep_cloner as dc

    plat = mod.TerminalPlatform.__new__(mod.TerminalPlatform)
    plat.stop_evt = asyncio.Event()
    plat.session_mgr = SimpleNamespace(get_client=lambda: None)
    plat.log = lambda *a, **kw: None
    mark_mock = AsyncMock()
    plat.state = SimpleNamespace(mark_clone_topic_completed=mark_mock)
    plat._topic_tracker = {
        0: {
            "source_chat": "-100111",
            "source_topic": 65151,
            "target_chat": "-100222",
            "target_topic": 10332,
            "pending": 0,
            "enqueued": 778,
            "succeeded": 2,
            "failed": 776,
            "skipped": 0,
            "videos": 2,
            "docs": 0,
            "photos": 0,
            "bytes": 1024,
            "scan_done": True,
            "finalized": False,
            "started_at": 0.0,
            "lock": asyncio.Lock(),
        }
    }

    pub_mock = AsyncMock()
    monkeypatch.setattr(dc, "publish_topic_summary_and_index", pub_mock)

    await plat._check_topic_complete(0)

    mark_mock.assert_not_awaited()
    pub_mock.assert_awaited_once()
    stats = pub_mock.call_args.kwargs["stats"]
    assert stats["cloned"] == 2
    assert stats["failed"] == 776
    assert stats["videos"] == 2


@pytest.mark.asyncio
async def test_check_topic_complete_marks_completed_when_zero_failures(monkeypatch):
    import tg_kindsync_pro as mod
    import devi.operator.deep_cloner as dc

    plat = mod.TerminalPlatform.__new__(mod.TerminalPlatform)
    plat.stop_evt = asyncio.Event()
    plat.session_mgr = SimpleNamespace(get_client=lambda: None)
    plat.log = lambda *a, **kw: None
    mark_mock = AsyncMock()
    plat.state = SimpleNamespace(mark_clone_topic_completed=mark_mock)
    plat._topic_tracker = {
        0: {
            "source_chat": "-100111",
            "source_topic": 65151,
            "target_chat": "-100222",
            "target_topic": 10332,
            "pending": 0,
            "enqueued": 10,
            "succeeded": 10,
            "failed": 0,
            "skipped": 0,
            "videos": 8,
            "docs": 2,
            "photos": 0,
            "bytes": 5000,
            "scan_done": True,
            "finalized": False,
            "started_at": 0.0,
            "lock": asyncio.Lock(),
        }
    }

    pub_mock = AsyncMock()
    monkeypatch.setattr(dc, "publish_topic_summary_and_index", pub_mock)

    await plat._check_topic_complete(0)

    mark_mock.assert_awaited_once_with("-100111", 65151, "-100222", 10332)
    pub_mock.assert_awaited_once()
    stats = pub_mock.call_args.kwargs["stats"]
    assert stats["cloned"] == 10
    assert stats["failed"] == 0
    assert stats["videos"] == 8
    assert stats["docs"] == 2


@pytest.mark.asyncio
async def test_publish_topic_summary_partial_does_not_close_topic(monkeypatch):
    import devi.operator.deep_cloner as dc

    monkeypatch.setenv("AUTO_CLOSE_TOPICS", "true")
    monkeypatch.setenv("AUTO_TOPIC_DONE_BADGE", "true")

    close_mock = AsyncMock()
    monkeypatch.setattr(dc, "set_forum_topic_closed", close_mock)

    sent_texts = []

    class FakeClient:
        async def get_input_entity(self, target):
            return target

        async def send_message(self, peer, text, **kwargs):
            sent_texts.append(text)

    await dc.publish_topic_summary_and_index(
        bot_token="",
        user_client=FakeClient(),
        target_chat_id=-1004300858087,
        target_topic_id=10332,
        topic_title="Prepladder Edition 6.0 RR",
        stats={"cloned": 2, "failed": 776, "videos": 2, "docs": 0, "photos": 0},
        post_summary=True,
        update_index=False,
    )

    close_mock.assert_not_awaited()
    assert len(sent_texts) == 1
    assert "TOPIC PARTIAL" in sent_texts[0]
    assert "776" in sent_texts[0]

