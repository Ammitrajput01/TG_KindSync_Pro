#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Unit tests for Deep Cloner Engine (200k+ messages, 2,000+ topics, watermark stripping).
"""

import sys
import sqlite3
import pytest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from devi.operator.deep_cloner import (
    clean_cloned_caption, create_clone_job,
    update_clone_job_progress, get_clone_job,
    get_active_clone_jobs, DB_PATH
)

def test_clean_cloned_caption_stripping():
    """Verify clean_cloned_caption removes handles, links, and promo watermarks."""
    dirty_text = (
        "0001_Biochemistry - Lecture 02 (SS 6 @AnandxBotss _wm)\n"
        "Uploaded by @RandomPirateBot Join for more lectures:\n"
        "https://t.me/joinchat/Abc12345XYZ\n\n"
        "Clinical Case: 45-year-old male with ketoacidosis."
    )
    cleaned = clean_cloned_caption(dirty_text)

    # Bot handle and links must be stripped
    assert "@AnandxBotss" not in cleaned
    assert "@RandomPirateBot" not in cleaned
    assert "t.me/joinchat" not in cleaned
    assert "_wm" not in cleaned

    # Clinical content must be preserved
    assert "Biochemistry - Lecture 02" in cleaned
    assert "Clinical Case: 45-year-old male with ketoacidosis." in cleaned

def test_clone_job_sqlite_lifecycle():
    """Verify clone job creation, progress updates, and retrieval."""
    user_id = 999001
    source_chat = "-1003912970546"
    target_chat = "-1001234567890"

    job_id = create_clone_job(user_id, source_chat, target_chat, job_type="group")
    assert job_id > 0

    job = get_clone_job(job_id)
    assert job is not None
    assert job["source_chat"] == source_chat
    assert job["status"] == "running"
    assert job["cloned_messages"] == 0

    # Update progress
    update_clone_job_progress(
        job_id,
        cloned_inc=25,
        last_msg_id=500,
        current_topic_title="Pharmacology",
        total_topics=150,
        completed_topics=10
    )

    updated_job = get_clone_job(job_id)
    assert updated_job["cloned_messages"] == 25
    assert updated_job["last_msg_id"] == 500
    assert updated_job["current_topic_title"] == "Pharmacology"
    assert updated_job["total_topics"] == 150
    assert updated_job["completed_topics"] == 10

    # Mark completed
    update_clone_job_progress(job_id, status="completed")
    completed_job = get_clone_job(job_id)
    assert completed_job["status"] == "completed"

    # Clean up test row
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM telegram_clone_jobs WHERE id = ?", (job_id,))
        conn.commit()

def test_clean_cloned_caption_rich_formatting():
    """Verify Title formatting, filename fallback, and Kind Doctor signature."""
    # Case 1: Raw video text
    cap1 = clean_cloned_caption("61 Electron transport chain", is_media=True)
    assert "Title: 61 Electron transport chain" in cap1
    assert "📚 **[Kind Doctor & Team](https://t.me/be_as_kind)**" in cap1
    assert "💬 **[Group Study Help 😉](https://t.me/KindDoc_bot)**" in cap1

    # Case 2: Empty text with filename (verifies Anti-DMCA Leet-Speak on Marrow -> M@rr0w)
    cap2 = clean_cloned_caption("", orig_filename="1._How_to_study_OBG_using_Marrow_Edition_6.mp4", is_media=True)
    assert "Title: 1. How to study OBG using M@rr0w Edition 6" in cap2
    assert "📚 **[Kind Doctor & Team](https://t.me/be_as_kind)**" in cap2

    # Case 2b: Direct Anti-DMCA Obfuscation Matrix test across top brands
    cap_dmca = clean_cloned_caption(
        "PrepLadder Pediatrics and DAMS Surgery by Marrow Cerebellum Academy",
        is_media=True
    )
    assert "Prep L@dder" in cap_dmca
    assert "D@MS" in cap_dmca
    assert "M@rr0w" in cap_dmca
    assert "Cer@bellum" in cap_dmca

    # Case 3: Section banner preserved
    cap3 = clean_cloned_caption("✨ 🩺 OBSTETRICS & GYNAECOLOGY ✨")
    assert cap3 == "✨ 🩺 OBSTETRICS & GYNAECOLOGY ✨"

def test_clone_status_card_and_reset_flow():
    """Verify _build_clone_status_card_data renders interactive inline keyboards for both empty and active states."""
    from devi.operator.telegram_bot import DeviTelegramBot
    bot = DeviTelegramBot()

    # 1. Status with no jobs
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM telegram_clone_jobs WHERE user_id = 999888")
        conn.commit()

    text_empty, kb_empty = bot._build_clone_status_card_data(admin_id=999888)
    assert "No active in-bot clone jobs running currently" in text_empty
    assert any("act_cloner_reset" in btn["callback_data"] for row in kb_empty["inline_keyboard"] for btn in row)

    # 2. Status with active jobs
    job_id = create_clone_job(user_id=999888, source_chat="-1001", target_chat="-1002", job_type="group")
    text_active, kb_active = bot._build_clone_status_card_data(admin_id=999888)
    assert f"Job #{job_id}" in text_active
    assert any("act_cloner_stop_all" in btn["callback_data"] for row in kb_active["inline_keyboard"] for btn in row)

    # Clean up
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM telegram_clone_jobs WHERE user_id = 999888")
        conn.commit()

def test_title_repetition_sanitizer():
    """Verify that multiple stacked 'Title: Title: ...' prefixes are collapsed to a single clean Title."""
    raw = "Title: Title: Title: Anatomy Lecture 01 - Thorax Anatomy.mp4\n📚 **Kind Doctor & Team**\n💬 Group Study Help 😉"
    cleaned = clean_cloned_caption(raw)
    assert cleaned.startswith("Title: Anatomy Lecture 01 - Thorax Anatomy")
    assert cleaned.count("Title:") == 1

def test_user_isolation_status_card():
    """Verify strict tenant isolation between User A and User B in cloner status cards."""
    from devi.operator.telegram_bot import DeviTelegramBot
    bot = DeviTelegramBot()

    user_a = 111222333
    user_b = 444555666

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM telegram_clone_jobs WHERE user_id IN (?, ?)", (user_a, user_b))
        conn.commit()

    # User A starts a job
    job_a = create_clone_job(user_id=user_a, source_chat="-100111", target_chat="-100222", job_type="group")
    
    # User A checks status -> sees Job A
    text_a, _ = bot._build_clone_status_card_data(admin_id=user_a)
    assert f"Job #{job_a}" in text_a

    # User B checks status -> MUST NOT see Job A!
    text_b, _ = bot._build_clone_status_card_data(admin_id=user_b)
    assert f"Job #{job_a}" not in text_b
    assert "No active in-bot clone jobs running currently" in text_b

    # Clean up
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM telegram_clone_jobs WHERE user_id IN (?, ?)", (user_a, user_b))
        conn.commit()


def test_extract_chat_and_topic():
    """Verify link extraction for private, public, topic, and chat IDs."""
    from devi.operator.telegram_bot import DeviTelegramBot
    bot = DeviTelegramBot()

    # Private topic link (2-part)
    chat, top = bot._extract_chat_and_topic("https://t.me/c/3504807114/149081")
    assert chat == -1003504807114
    assert top == 149081

    # Private target topic link
    chat2, top2 = bot._extract_chat_and_topic("https://t.me/c/4313086843/1183")
    assert chat2 == -1004313086843
    assert top2 == 1183

    # Private 3-part link
    chat3, top3 = bot._extract_chat_and_topic("https://t.me/c/3504807114/149081/50")
    assert chat3 == -1003504807114
    assert top3 == 149081

    # Private group without topic
    chat4, top4 = bot._extract_chat_and_topic("https://t.me/c/3504807114")
    assert chat4 == -1003504807114
    assert top4 == 0

    # Public topic link
    chat5, top5 = bot._extract_chat_and_topic("https://t.me/medical_hub/2280")
    assert chat5 == "@medical_hub"
    assert top5 == 2280

    # Numeric ID
    chat6, top6 = bot._extract_chat_and_topic("-1003504807114")
    assert chat6 == -1003504807114
    assert top6 == 0


@pytest.mark.asyncio
async def test_group_clone_per_topic_resume_isolation(tmp_path, monkeypatch):
    """Regression guard: Topic 1's last_msg_id must NEVER poison Topic 2's min_id in group clones."""
    import devi.operator.deep_cloner as dc

    test_db = str(tmp_path / "cloner_isolation.sqlite")
    monkeypatch.setattr(dc, "DB_PATH", test_db)
    dc.init_clone_jobs_table(mark_stale=False)
    job_id = dc.create_clone_job(1553619403, "-100111", "-100222", job_type="group")

    # Simulate Topic 1 advancing last_msg_id on the shared job (legacy path) + per-topic path
    dc.update_clone_job_progress(job_id, cloned_inc=50, last_msg_id=8849, status="running")
    dc.update_topic_clone_progress(job_id, source_topic_id=30, target_topic_id=300, last_msg_id=8849, cloned_inc=50, status="completed")

    # Topic 2 (source_topic_id=968) has never run yet -> its per-topic checkpoint must be 0, NOT 8849
    tp1 = dc.get_topic_clone_progress(job_id, 30)
    tp2 = dc.get_topic_clone_progress(job_id, 968)
    assert tp1["status"] == "completed"
    assert tp1["last_msg_id"] == 8849
    assert tp2 is None

    # Verify clone_topic_stream honors explicit resume_min_id=0 even when job last_msg_id=8849
    captured_min_ids = []

    class FakeClient:
        async def get_input_entity(self, target):
            return target
        async def iter_messages(self, *args, **kwargs):
            captured_min_ids.append(kwargs.get("min_id"))
            if False:
                yield None

    engine = dc.DeepClonerEngine("dummy_token")
    await engine.clone_topic_stream(
        job_id=job_id,
        user_client=FakeClient(),
        source_chat_id=-100111,
        source_topic_id=968,
        target_chat_id=-100222,
        target_topic_id=9680,
        topic_title="Topic 2",
        resume_min_id=0,
        per_topic_job=True,
    )
    assert captured_min_ids == [0]


@pytest.mark.asyncio
async def test_clone_non_forum_channel_uses_reply_to_none(tmp_path, monkeypatch):
    import devi.operator.deep_cloner as dc

    db_file = tmp_path / "test_channel_clone.sqlite"
    monkeypatch.setattr(dc, "DB_PATH", db_file)
    dc.init_clone_jobs_table()
    job_id = dc.create_clone_job(12345, "@notebook_20th", -100564, "full_group")

    captured_reply_to = []

    class NonForumChannel:
        forum = False
        title = "Notebook 20th"

    class FakeClient:
        async def get_entity(self, target):
            return NonForumChannel()
        async def get_input_entity(self, target):
            return NonForumChannel()
        async def iter_messages(self, *args, **kwargs):
            captured_reply_to.append(kwargs.get("reply_to"))
            if False:
                yield None

    engine = dc.DeepClonerEngine("dummy_token")
    await engine.clone_topic_stream(
        job_id=job_id,
        user_client=FakeClient(),
        source_chat_id="@notebook_20th",
        source_topic_id=1,
        target_chat_id=-100564,
        target_topic_id=999,
        topic_title="Notebook 20th",
        resume_min_id=0,
        per_topic_job=True,
    )
    assert captured_reply_to == [None]


@pytest.mark.asyncio
async def test_flatten_topic_mode_sends_subject_separators(tmp_path, monkeypatch):
    import devi.operator.deep_cloner as dc

    db_file = tmp_path / "test_flatten.sqlite"
    monkeypatch.setattr(dc, "DB_PATH", db_file)
    dc.init_clone_jobs_table()
    job_id = dc.create_clone_job(12345, -100111, -100222, "full_group")

    sent_headers = []
    cloned_targets = []

    class FakeClient:
        async def get_entity(self, target):
            return target
        async def get_input_entity(self, target):
            return target
        async def __call__(self, req):
            class _Res:
                topics = [
                    type("T", (), {"id": 10, "title": "Anatomy", "top_message": 10})(),
                    type("T", (), {"id": 20, "title": "Physiology", "top_message": 20})(),
                ]
            if len(sent_headers) == 0 and len(cloned_targets) == 0:
                return _Res()
            return type("R", (), {"topics": []})()
        async def send_message(self, peer, text, **kwargs):
            sent_headers.append((kwargs.get("reply_to"), text))

    engine = dc.DeepClonerEngine("dummy_token")

    async def _fake_stream(**kwargs):
        cloned_targets.append((kwargs["source_topic_id"], kwargs["target_topic_id"]))
        return 1, 1

    monkeypatch.setattr(engine, "clone_topic_stream", _fake_stream)
    await engine._clone_entire_group_impl(
        job_id=job_id,
        user_client=FakeClient(),
        source_chat_id=-100111,
        target_chat_id=-100222,
        flatten_topic_id=777,
    )
    assert cloned_targets == [(10, 777), (20, 777)]
    subject_headers = [t for _, t in sent_headers if "SUBJECT:" in t]
    assert len(subject_headers) == 2
    assert "SUBJECT: Anatomy" in subject_headers[0]
    assert "SUBJECT: Physiology" in subject_headers[1]


def test_clean_cloned_caption_atf_yw12_shimperd_bold():
    from devi.operator.deep_cloner import clean_cloned_caption

    dirty = "Branches of Internal & External Iliac Arteries atf.mp4\n.\n.\nUploaded by Yw12🙂\n\nShimperd"
    cleaned = clean_cloned_caption(dirty, is_media=True)
    assert "Title: Branches of Internal & External Iliac Arteries" in cleaned
    low = cleaned.lower()
    assert "atf" not in low
    assert "yw12" not in low
    assert "shimperd" not in low
    assert "uploaded by" not in low
    assert "🙂" not in cleaned


def test_index_title_strips_underscores_and_watermarks():
    from devi.operator.deep_cloner import sanitize_media_title
    from devi.operator.group_scanner import clean_lecture_title

    samples = [
        ("Branches_of_Internal_&_External_Iliac_Arteries_atf_Yw12.mp4", "Branches of Internal & External Iliac Arteries"),
        ("Chambers_of_the_Heart_&_Pulmonary_Circulation_yw_Yw12_S", "Chambers of the Heart & Pulmonary Circulation"),
        ("Abdominal Aorta & Branches atf Yw12 Shimperd", "Abdominal Aorta & Branches"),
        ("Branches of the External Carotid Artery yw Yw12 Shimper", "Branches of the External Carotid Artery"),
        ("Coronary Circulation Clinical Correlates yw Yw12 Shimpe", "Coronary Circulation Clinical Correlates"),
        ("Cranial_Nerve_VII_Facial_Clinical_Correlates_yw_Yw12_Sh", "Cranial Nerve VII Facial Clinical Correlates"),
    ]
    for raw, expected in samples:
        assert sanitize_media_title(raw) == expected
        assert clean_lecture_title(raw) == expected


def test_create_clone_job_clears_stale_cancel_flags(tmp_path, monkeypatch):
    from devi.operator import deep_cloner as dc

    monkeypatch.setattr(dc, "DB_PATH", str(tmp_path / "cancel_test.sqlite"))
    dc._job_cancel_flags[1] = True
    dc._job_cancel_flags[-1] = True
    jid = dc.create_clone_job(user_id=1553619403, source_chat="-1005647230514", target_chat="-1004366864143")
    assert dc.is_job_cancelled(jid) is False
    dc.cancel_clone_job(jid)
    assert dc.is_job_cancelled(jid) is True


def test_clean_cloned_caption_no_orphan_signature_emojis():
    from devi.operator.deep_cloner import clean_cloned_caption

    already_tagged = (
        "Title: Inguinal Canal\n\n"
        "📚 [**Kind Doctor & Team**](https://t.me/be_as_kind)\n"
        "💬 [**Group Study Help 😉**](https://t.me/KindDoc_bot)"
    )
    cleaned = clean_cloned_caption(already_tagged, is_media=True)
    assert cleaned.count("📚") == 1
    assert cleaned.count("💬") == 1
    assert "\n📚\n" not in cleaned
    assert "\n💬\n" not in cleaned
