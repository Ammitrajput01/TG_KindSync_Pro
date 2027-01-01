import hashlib
import hmac
import json
import time
import urllib.parse
from pathlib import Path

import pytest

from devi.brain.intent_engine import IntentEngine
from devi.operator import polyglot_accelerator as pa_alias
from devi.operator.crypto_utils import decrypt_secret, encrypt_secret, is_fernet_token
from devi.operator.deleted_radar import pop_deleted_records
from devi.operator.edu_deals_radar import run_edu_deals_radar_sync, score_freebie
from devi.operator.game_radar import _is_steam_claim_success, _parse_steam_search_rows
from devi.operator.group_scanner import normalize_supergroup_chat_id
from devi.operator.steam_enroller import get_asf_ipc_status
from devi.operator.tma.tma_auth import verify_tma_init_data
from devi.sandbox.runner import _build_scrubbed_env
from devi.sentinel.storage_sentinel import prune_safe_artifacts
from devi.tools.file_tools import FileTools
import polyglot_accelerator as pa_root


def test_crypto_utils_encrypt_roundtrip():
    enc = encrypt_secret("my-super-secret-cookie")
    assert is_fernet_token(enc)
    assert enc != "my-super-secret-cookie"
    assert decrypt_secret(enc) == "my-super-secret-cookie"


def test_tma_auth_rejects_expired_and_duplicates():
    token = "12345:TEST_TOKEN"
    old_ts = str(int(time.time()) - 999999)
    pairs = {"auth_date": old_ts, "user": json.dumps({"id": 1553619403})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    sk = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    h = hmac.new(sk, dcs.encode(), hashlib.sha256).hexdigest()
    init_data = urllib.parse.urlencode({**pairs, "hash": h})
    ok, _, reason = verify_tma_init_data(init_data, token, max_age_sec=3600)
    assert ok is False and "Expired" in reason

    ok2, _, reason2 = verify_tma_init_data(init_data + "&auth_date=1", token, max_age_sec=3600)
    assert ok2 is False and "Duplicate" in reason2


def test_intent_engine_word_boundaries_and_negation():
    eng = IntentEngine()
    assert eng.parse_intent("check telegram status")["intent"] == "SHOW_STATUS"
    assert eng.parse_intent("show my skill list")["intent"] != "KILL_PROCESSES"
    assert eng.parse_intent("don't kill the process")["intent"] != "KILL_PROCESSES"
    assert eng.parse_intent("devi, Research pharmacology")["intent"] == "RESEARCH_TOPIC"
    assert eng.parse_intent("devi, Research pharmacology")["topic"] == "pharmacology"


def test_sandbox_env_scrubs_secrets(monkeypatch):
    monkeypatch.setenv("API_HASH", "secret_hash")
    monkeypatch.setenv("DEVI_TELEGRAM_BOT_TOKEN", "secret_tok")
    env = _build_scrubbed_env()
    assert "API_HASH" not in env
    assert "DEVI_TELEGRAM_BOT_TOKEN" not in env


def test_file_tools_blocks_traversal_and_secrets(tmp_path):
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / "ok.txt").write_text("hello", encoding="utf-8")
    ft = FileTools(root_dir=tmp_path)
    assert "error" in ft.read_text_file(".env")
    assert "error" in ft.read_text_file("../outside.txt")
    assert "error" in ft.inspect_logs("../../Windows")
    assert ft.read_text_file("ok.txt")["content"] == "hello"


def test_group_scanner_normalize_short_id():
    assert normalize_supergroup_chat_id(100123456) == -100100123456
    assert normalize_supergroup_chat_id(-1003942399840) == -1003942399840


def test_deleted_radar_none_chat_returns_empty():
    assert pop_deleted_records(None, [1, 2, 3]) == []


def test_steam_claim_json_validator_and_row_parser():
    assert _is_steam_claim_success(200, "[]") == (True, False)
    assert _is_steam_claim_success(200, "<html>recently added</html>") == (False, False)
    assert _is_steam_claim_success(200, '{"purchaseresultdetail":53}') == (False, True)
    assert _is_steam_claim_success(200, '{"success":1,"rgAddedPackages":[123]}') == (True, False)
    rows = _parse_steam_search_rows(
        '<a data-ds-appid="111"><span class="title">Paid</span> -50%</a>'
        '<a data-ds-appid="222"><span class="title">FreeNow</span> -100%</a>',
        require_100_off=True,
    )
    assert rows == [("222", "FreeNow")]


def test_asf_ipc_rejects_remote_host():
    res = get_asf_ipc_status(ipc_url="http://example.com:1242")
    assert res["online"] is False
    assert "loopback" in res["reason"].lower()


def test_edu_deals_radar_scoring_and_dedup(tmp_path, monkeypatch):
    assert score_freebie("FMGE Pharmacology Clinical Masterclass", "course_cert") > score_freebie("Random Game", "game_rss")
    dbp = tmp_path / "edu.sqlite"
    monkeypatch.setattr("devi.operator.edu_deals_radar._make_http_session", lambda: object())
    monkeypatch.setattr("devi.operator.edu_deals_radar.fetch_indiegala_free_rss", lambda s: [])
    monkeypatch.setattr("devi.operator.edu_deals_radar.fetch_mslearn_catalog_highlights", lambda s: [])
    monkeypatch.setattr("devi.operator.edu_deals_radar.fetch_ncbi_bookshelf_rss", lambda s: [])
    monkeypatch.setattr("devi.operator.edu_deals_radar._fetch_reddit_json", lambda *a, **k: [])
    r = run_edu_deals_radar_sync(db_path=dbp, notify_telegram=False)
    assert r["ok"] is True


def test_storage_sentinel_paired_backup_prune(tmp_path):
    bdir = tmp_path / "db_backups"
    bdir.mkdir()
    for i in range(4):
        p = bdir / f"snap_{i}.sqlite"
        p.write_bytes(b"db")
        Path(f"{p}-wal").write_bytes(b"wal")
    res = prune_safe_artifacts(root_dir=tmp_path, keep_backups=2)
    assert res["removed_backups"] == 2
    assert len(list(bdir.glob("*.sqlite"))) == 2
    assert len(list(bdir.glob("*.sqlite-wal"))) == 2


def test_polyglot_accelerator_unified_singleton():
    assert pa_root.DuckDBVectorScanner is pa_alias.DuckDBVectorScanner
    assert callable(pa_root.get_hardware_profile)

