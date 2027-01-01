import json
from pathlib import Path
from unittest.mock import patch

import pytest

from devi.operator.edu_deals_radar import (
    EduFreebieItem,
    _send_edu_radar_run_report,
    attempt_gog_giveaway_claim,
    attempt_indiegala_freebies_claim,
    ensure_edu_radar_tables,
    save_gog_credentials,
    save_indiegala_credentials,
)
from devi.operator.session_watchdog import (
    get_all_session_health,
    report_session_state,
    send_telegram_html_chunks,
)


class _Resp:
    def __init__(self, status_code: int, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}

    def json(self):
        return json.loads(self.text)


class _FakeSess:
    def __init__(self, routes: dict[str, _Resp], post_routes: dict[str, _Resp] | None = None):
        self.routes = routes
        self.post_routes = post_routes or {}
        self.posted: list[tuple[str, dict]] = []

    def get(self, url, **kwargs):
        val = self.routes.get(url)
        if isinstance(val, Exception):
            raise val
        return val if val is not None else _Resp(404, "")

    def post(self, url, **kwargs):
        self.posted.append((url, kwargs))
        val = self.post_routes.get(url)
        if isinstance(val, Exception):
            raise val
        return val if val is not None else _Resp(404, "")


@pytest.fixture
def temp_db(tmp_path: Path):
    return tmp_path / "test_watchdog.sqlite"


def test_watchdog_transitions_and_cooldown(temp_db: Path):
    sent_msgs: list[tuple[list, str]] = []

    def fake_send(targets, text):
        sent_msgs.append((targets, text))
        return len(targets)

    # Not linked stays silent
    r0 = report_session_state("gog", "not_linked", db_path=temp_db, sender=fake_send, now_ts=100.0)
    assert not r0["alerted"]
    assert sent_msgs == []

    # Active -> no alert
    r1 = report_session_state("gog", "active", account_name="Kind_Doctor", db_path=temp_db, sender=fake_send, now_ts=200.0)
    assert not r1["alerted"]
    assert sent_msgs == []

    # Transient -> keeps active, no alert
    r2 = report_session_state("gog", "transient", reason="timeout", db_path=temp_db, sender=fake_send, now_ts=250.0)
    assert r2["state"] == "active"
    assert not r2["alerted"]
    assert sent_msgs == []

    # Active -> expired: immediate alert!
    r3 = report_session_state("gog", "expired", reason="HTTP 401", db_path=temp_db, sender=fake_send, now_ts=300.0)
    assert r3["alerted"] and r3["alert_type"] == "expired"
    assert len(sent_msgs) == 1
    assert "SESSION LOGOUT ALERT" in sent_msgs[0][1]
    assert "Kind_Doctor" in sent_msgs[0][1]

    # Expired again within 12h cooldown -> suppressed!
    r4 = report_session_state("gog", "expired", reason="HTTP 401", db_path=temp_db, sender=fake_send, now_ts=300.0 + 3600)
    assert not r4["alerted"]
    assert len(sent_msgs) == 1

    # Expired after 12h cooldown -> reminder!
    r5 = report_session_state("gog", "expired", reason="HTTP 401", db_path=temp_db, sender=fake_send, now_ts=300.0 + 43201)
    assert r5["alerted"] and r5["alert_type"] == "expired_reminder"
    assert len(sent_msgs) == 2

    # Expired -> active -> restored alert!
    r6 = report_session_state("gog", "active", account_name="Kind_Doctor", db_path=temp_db, sender=fake_send, now_ts=50000.0)
    assert r6["alerted"] and r6["alert_type"] == "restored"
    assert "SESSION RESTORED" in sent_msgs[2][1]

    rows = get_all_session_health(db_path=temp_db)
    assert len(rows) == 1 and rows[0]["state"] == "active"


def test_watchdog_failed_delivery_keeps_cooldown_open(temp_db: Path):
    r1 = report_session_state("steam", "expired", reason="bad jwt", db_path=temp_db, sender=lambda t, m: 0, now_ts=100.0)
    assert not r1["alerted"]
    sent = []
    r2 = report_session_state(
        "steam", "expired", reason="bad jwt", db_path=temp_db,
        sender=lambda t, m: (sent.append(m), 1)[1], now_ts=150.0,
    )
    assert r2["alerted"]
    assert len(sent) == 1


def test_gog_claim_statuses_and_expiry(temp_db: Path):
    ensure_edu_radar_tables(temp_db)
    # Not linked
    assert attempt_gog_giveaway_claim(_FakeSess({}), db_path=temp_db, notify_telegram=False)["status"] == "not_linked"

    save_gog_credentials("Kind_Doctor", {"gog-al": "tok"}, db_path=temp_db)

    # 409 Already claimed
    sess_409 = _FakeSess({
        "https://embed.gog.com/userData.json": _Resp(200, json.dumps({"userId": "1", "username": "Kind_Doctor"})),
        "https://www.gog.com/giveaway/claim": _Resp(409, json.dumps({"message": "Already claimed"})),
    })
    assert attempt_gog_giveaway_claim(sess_409, db_path=temp_db, notify_telegram=False)["status"] == "already_claimed"

    # 200 Claimed
    sess_200 = _FakeSess({
        "https://embed.gog.com/userData.json": _Resp(200, json.dumps({"userId": "1", "username": "Kind_Doctor"})),
        "https://www.gog.com/giveaway/claim": _Resp(200, json.dumps({"ok": True})),
    })
    assert attempt_gog_giveaway_claim(sess_200, db_path=temp_db, notify_telegram=False)["status"] == "claimed"

    # 401 triggers expired
    alerts = []
    with patch("devi.operator.session_watchdog._default_send_telegram", side_effect=lambda t, m: (alerts.append(m), 1)[1]):
        sess_401 = _FakeSess({
            "https://embed.gog.com/userData.json": _Resp(401, ""),
        })
        res = attempt_gog_giveaway_claim(sess_401, db_path=temp_db, notify_telegram=True)
    assert res["status"] == "expired"
    assert len(alerts) == 1 and "GOG.com" in alerts[0]

    # Network error stays transient (no alert!)
    with patch("devi.operator.session_watchdog._default_send_telegram", side_effect=lambda t, m: (alerts.append(m), 1)[1]):
        sess_err = _FakeSess({"https://embed.gog.com/userData.json": TimeoutError("net down")})
        res_t = attempt_gog_giveaway_claim(sess_err, db_path=temp_db, notify_telegram=True)
    assert res_t["status"] == "transient"
    assert len(alerts) == 1


def test_indiegala_claim_dedup_captcha_and_logout(temp_db: Path):
    ensure_edu_radar_tables(temp_db)
    save_indiegala_credentials("IndieUser", {"sessionid": "s", "csrftoken": "cs123"}, db_path=temp_db)

    idx_html = (
        '<a href="https://freebies.indiegala.com/cool-game">Cool</a>'
        '<a href="https://freebies.indiegala.com/gated-game">Gated</a>'
    )
    cool_html = (
        "<title>Cool Game | Indiegala</title>"
        "<script>var url = '/developers/ajax/add-to-library/a095a1a9-53c9-45f7-b9f0-8031ed3287f8/cool-game/freebies';</script>"
    )
    gated_html = (
        "<title>Gated Game</title>"
        '<div class="h-captcha" data-sitekey="x"></div>'
        "<script>var url = '/developers/ajax/add-to-library/b095a1a9-53c9-45f7-b9f0-8031ed3287f8/gated-game/freebies';</script>"
    )
    ajax_url = "https://freebies.indiegala.com/developers/ajax/add-to-library/a095a1a9-53c9-45f7-b9f0-8031ed3287f8/cool-game/freebies"
    sess = _FakeSess(
        routes={
            "https://www.indiegala.com/library": _Resp(200, "<a>Log Out</a>"),
            "https://freebies.indiegala.com/": _Resp(200, idx_html),
            "https://freebies.indiegala.com/cool-game": _Resp(200, cool_html),
            "https://freebies.indiegala.com/gated-game": _Resp(200, gated_html),
        },
        post_routes={ajax_url: _Resp(200, json.dumps({"status": "ok"}))},
    )
    res1 = attempt_indiegala_freebies_claim(sess, db_path=temp_db, delay_sec=0, notify_telegram=False)
    assert res1["ok"] is True
    assert len(res1["claimed"]) == 1 and res1["claimed"][0]["slug"] == "cool-game"
    assert res1["captcha_skipped"] == 1
    assert len(sess.posted) == 1
    assert sess.posted[0][1]["headers"]["X-CSRFToken"] == "cs123"

    # Second run skips already-claimed cool-game
    res2 = attempt_indiegala_freebies_claim(sess, db_path=temp_db, delay_sec=0, notify_telegram=False)
    assert len(res2["claimed"]) == 0
    assert len(sess.posted) == 1

    # 302 -> /login marks expired and alerts
    alerts = []
    with patch("devi.operator.session_watchdog._default_send_telegram", side_effect=lambda t, m: (alerts.append(m), 1)[1]):
        sess_out = _FakeSess(
            routes={"https://www.indiegala.com/library": _Resp(302, "", headers={"location": "/login"})}
        )
        res_out = attempt_indiegala_freebies_claim(sess_out, db_path=temp_db, delay_sec=0, notify_telegram=True)
    assert res_out["status"] == "expired"
    assert len(alerts) == 1 and "IndieGala" in alerts[0]


def test_chunked_telegram_sender_preserves_all_lines():
    sent_payloads: list[dict] = []

    class _FakeHttpResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=12):
        sent_payloads.append(json.loads(req.data.decode("utf-8")))
        return _FakeHttpResp()

    lines = [f"• Item #{i}: {'X' * 120}" for i in range(60)]
    full_text = "\n".join(lines)
    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        sent = send_telegram_html_chunks(
            [(-1005639210240, 3)],
            full_text,
            token="dummy-token",
            max_chunk=1500,
            header_prefix="<b>REPORT</b>",
        )
    assert sent > 1
    combined = "\n".join(p["text"] for p in sent_payloads)
    assert "(Part 1/" in sent_payloads[0]["text"]
    assert all(len(p["text"]) <= 4096 for p in sent_payloads)
    for i in range(60):
        assert f"Item #{i}:" in combined


def test_edu_radar_full_report_contains_all_details(temp_db: Path):
    ensure_edu_radar_tables(temp_db)
    report_session_state("gog", "active", account_name="Kind_Doctor", db_path=temp_db, notify_telegram=False)
    report_session_state("indiegala", "active", account_name="Kinddoctor", db_path=temp_db, notify_telegram=False)
    captured: list[tuple[list, str]] = []
    items = [
        EduFreebieItem("mslearn:1", "course_cert", "Microsoft Learn", "Clinical AI Cert", "https://learn.microsoft.com/a", 0.0, 75),
        EduFreebieItem("ncbi:1", "medical_book", "NCBI Bookshelf", "Harrison Update", "https://ncbi.nlm.nih.gov/b", 0.0, 65),
    ]
    ig_claim = {
        "status": "checked",
        "available": 8,
        "processed": 8,
        "claimed": [{"slug": "g1", "title": "Game One", "url": "https://freebies.indiegala.com/g1"}],
        "already_owned": 0,
        "captcha_skipped": 0,
        "errors": 0,
    }
    sent = _send_edu_radar_run_report(
        discovered=items,
        new_items=items,
        gog_claim={"status": "already_claimed", "account_name": "Kind_Doctor"},
        ig_claim=ig_claim,
        duration_sec=14,
        db_path=temp_db,
        sender=lambda t, m: (captured.append((t, m)), len(t))[1],
    )
    assert sent == 3
    body = captured[0][1]
    assert "Kind_Doctor" in body and "Kinddoctor" in body
    assert "Game One" in body
    assert "already_claimed" in body
    assert "Microsoft Learn" in body and "NCBI Bookshelf" in body
    assert "All Linked Accounts Watchdog (5/5)" in body


