import pytest

from devi.operator.game_radar import (
    FreeGameItem,
    fetch_epic_free_games,
    fetch_gamerpower_free_games,
    run_game_radar_sync,
)


def test_fetch_epic_free_games_parses_zero_price():
    class FakeResp:
        status_code = 200
        def json(self):
            return {
                "data": {
                    "Catalog": {
                        "searchStore": {
                            "elements": [
                                {
                                    "id": "ep1",
                                    "title": "Test Free Epic Game",
                                    "productSlug": "test-free-epic",
                                    "price": {"totalPrice": {"discountPrice": 0, "fmtPrice": {"originalPrice": "$19.99"}}},
                                    "promotions": {"promotionalOffers": [{"promotionalOffers": [{"endDate": "2099-12-31T16:00:00Z"}]}]},
                                },
                                {
                                    "id": "ep2",
                                    "title": "Paid Epic Game",
                                    "price": {"totalPrice": {"discountPrice": 999}},
                                    "promotions": {"promotionalOffers": []},
                                },
                            ]
                        }
                    }
                }
            }

    class FakeSess:
        def get(self, url, **kwargs):
            return FakeResp()

    res = fetch_epic_free_games(FakeSess())
    assert len(res) == 1
    assert res[0].title == "Test Free Epic Game"
    assert res[0].claim_url.endswith("/p/test-free-epic")


def test_run_game_radar_sync_dedups_seen(tmp_path, monkeypatch):
    dbp = tmp_path / "games.sqlite"
    sample = [
        FreeGameItem("epic:1", "Game A", "PC (Epic)", "Epic Games", "$19.99", "2026-12-31", "https://store.epicgames.com/"),
        FreeGameItem("gp:2", "Game B", "Steam", "Steam", "$9.99", "2026-12-31", "https://store.steampowered.com/"),
    ]
    monkeypatch.setattr("devi.operator.game_radar._make_http_session", lambda: object())
    monkeypatch.setattr("devi.operator.game_radar.fetch_epic_free_games", lambda s: [sample[0]])
    monkeypatch.setattr("devi.operator.game_radar.fetch_steam_100_off_specials", lambda s: [])
    monkeypatch.setattr("devi.operator.game_radar.fetch_gamerpower_free_games", lambda s: [sample[1]])
    monkeypatch.setattr("devi.operator.game_radar.fetch_freetogame_pc", lambda s: [])

    r1 = run_game_radar_sync(notify_telegram=False, db_path=dbp)
    assert r1["discovered"] == 2
    assert r1["new_alerts"] == 2

    r2 = run_game_radar_sync(notify_telegram=False, db_path=dbp)
    assert r2["discovered"] == 2
    assert r2["new_alerts"] == 0


def test_steam_credentials_encrypted_roundtrip(tmp_path):
    import sqlite3
    from devi.operator.game_radar import load_steam_credentials, save_steam_credentials

    dbp = tmp_path / "steam_auth.sqlite"
    assert save_steam_credentials("kind_doctor4u1", "76561198765660823", "sid123", "sec456", db_path=dbp) is True
    conn = sqlite3.connect(dbp)
    try:
        raw = conn.execute("SELECT sessionid_enc, login_secure_enc FROM steam_auth_config WHERE id=1").fetchone()
    finally:
        conn.close()
    assert raw[0].startswith("gAAAAA") and raw[0] != "sid123"
    assert raw[1].startswith("gAAAAA") and raw[1] != "sec456"
    loaded = load_steam_credentials(db_path=dbp)
    assert loaded["account_name"] == "kind_doctor4u1"
    assert loaded["sessionid"] == "sid123"
    assert loaded["steamLoginSecure"] == "sec456"


def test_epic_credentials_encrypted_roundtrip(tmp_path):
    import sqlite3
    from devi.operator.game_radar import load_epic_credentials, save_epic_credentials

    dbp = tmp_path / "epic_auth.sqlite"
    assert save_epic_credentials("DrAmitEpic", "epic_acc_999", {"EPIC_SSO": "sso_xyz"}, db_path=dbp) is True
    conn = sqlite3.connect(dbp)
    try:
        raw = conn.execute("SELECT cookies_json_enc FROM epic_auth_config WHERE id=1").fetchone()[0]
    finally:
        conn.close()
    assert raw.startswith("gAAAAA") and "sso_xyz" not in raw
    loaded = load_epic_credentials(db_path=dbp)
    assert loaded["account_name"] == "DrAmitEpic"
    assert loaded["account_id"] == "epic_acc_999"
    assert loaded["cookies"]["EPIC_SSO"] == "sso_xyz"


def test_game_radar_stats_and_run_logging(tmp_path, monkeypatch):
    from devi.operator.game_radar import get_game_radar_stats

    dbp = tmp_path / "stats.sqlite"
    sample = [
        FreeGameItem("epic:10", "Epic Freebie", "PC (Epic)", "Epic Games Store", "$24.99", "2026-12-31", "https://store.epicgames.com/"),
        FreeGameItem("gp:20", "Android Freebie", "Android", "Android", "$4.99", "2026-12-31", "https://play.google.com/"),
    ]
    monkeypatch.setattr("devi.operator.game_radar._make_http_session", lambda: object())
    monkeypatch.setattr("devi.operator.game_radar.fetch_epic_free_games", lambda s: [sample[0]])
    monkeypatch.setattr("devi.operator.game_radar.fetch_steam_100_off_specials", lambda s: [])
    monkeypatch.setattr("devi.operator.game_radar.fetch_gamerpower_free_games", lambda s: [sample[1]])
    monkeypatch.setattr("devi.operator.game_radar.fetch_freetogame_pc", lambda s: [])
    monkeypatch.setattr("devi.operator.game_radar.check_epic_session_live", lambda s, db_path=None: {"logged_in": True, "account_name": "Amit Raj-Put"})

    res = run_game_radar_sync(notify_telegram=False, db_path=dbp)
    assert res["ok"] is True
    assert res["epic_logged_in"] is True
    st = get_game_radar_stats(db_path=dbp)
    assert st["total_tracked"] == 2
    assert st["today_discovered"] == 2
    assert st["total_runs"] == 1
    assert st["stores"]["Epic"] == 1
    assert st["stores"]["Android"] == 1


def test_steam_auto_claim_skips_owned_and_breaks_on_429(tmp_path, monkeypatch):
    from devi.operator.game_radar import auto_claim_steam_items, save_steam_credentials

    dbp = tmp_path / "claim.sqlite"
    save_steam_credentials("kind_doctor4u1", "76561198765660823", "sid", "sec", db_path=dbp)
    monkeypatch.setattr("devi.operator.game_radar.fetch_steam_owned_ids", lambda s, c: ({"111"}, set()))
    monkeypatch.setattr("devi.operator.game_radar.time.sleep", lambda *_a, **_k: None)

    calls = []

    class FakeResp:
        def __init__(self, code, text):
            self.status_code = code
            self.text = text

    class FakeSess:
        def get(self, url, **kwargs):
            if url.endswith("/222/"):
                return FakeResp(200, '<a href="javascript:AddFreeLicense( 99222, \'New Game\' )">Add</a>')
            if url.endswith("/333/"):
                return FakeResp(200, '<a href="javascript:AddFreeLicense( 99333, \'Rate Limited\' )">Add</a>')
            return FakeResp(200, '<a href="javascript:AddFreeLicense( 99444, \'Skip\' )">Add</a>')

        def post(self, url, **kwargs):
            calls.append(url)
            if url.endswith("/99222"):
                return FakeResp(200, '{"success":1}')
            return FakeResp(429, "Too Many Requests")

    items = [
        FreeGameItem("steam_app:111", "Owned Game", "PC (Steam)", "Steam", "100% OFF", "Promo", "https://store.steampowered.com/app/111/"),
        FreeGameItem("steam_app:222", "New Game", "PC (Steam)", "Steam", "100% OFF", "Promo", "https://store.steampowered.com/app/222/"),
        FreeGameItem("steam_app:333", "Rate Limited Game", "PC (Steam)", "Steam", "100% OFF", "Promo", "https://store.steampowered.com/app/333/"),
        FreeGameItem("steam_app:444", "Should Not Call", "PC (Steam)", "Steam", "100% OFF", "Promo", "https://store.steampowered.com/app/444/"),
    ]
    claimed = auto_claim_steam_items(FakeSess(), items, db_path=dbp)
    assert claimed == ["New Game (app/222)"]
    assert len(calls) == 2
    assert calls[0].endswith("/99222")
    assert calls[1].endswith("/99333")


def test_multi_country_epic_dedups_and_tags_region_only():
    class FakeResp:
        def __init__(self, elements):
            self.status_code = 200
            self._elements = elements

        def json(self):
            return {"data": {"Catalog": {"searchStore": {"elements": self._elements}}}}

    class FakeSess:
        def get(self, url, **kwargs):
            if "country=IN" in url:
                return FakeResp([
                    {
                        "id": "ep_global",
                        "title": "Global Free",
                        "productSlug": "global-free",
                        "price": {"totalPrice": {"discountPrice": 0, "fmtPrice": {"originalPrice": "$9.99"}}},
                        "promotions": {"promotionalOffers": [{"promotionalOffers": [{"endDate": "2099-12-31T16:00:00Z"}]}]},
                    }
                ])
            if "country=US" in url:
                return FakeResp([
                    {
                        "id": "ep_global",
                        "title": "Global Free",
                        "productSlug": "global-free",
                        "price": {"totalPrice": {"discountPrice": 0, "fmtPrice": {"originalPrice": "$9.99"}}},
                        "promotions": {"promotionalOffers": [{"promotionalOffers": [{"endDate": "2099-12-31T16:00:00Z"}]}]},
                    },
                    {
                        "id": "ep_us_only",
                        "title": "US Only Free",
                        "productSlug": "us-only-free",
                        "price": {"totalPrice": {"discountPrice": 0, "fmtPrice": {"originalPrice": "$14.99"}}},
                        "promotions": {"promotionalOffers": [{"promotionalOffers": [{"endDate": "2099-12-31T16:00:00Z"}]}]},
                    },
                ])
            return FakeResp([])

    res = fetch_epic_free_games(FakeSess())
    assert len(res) == 2
    assert res[0].platform == "PC (Epic)"
    assert res[1].platform == "PC (Epic · US)"


def test_fetch_epic_android_free_games_parses_weekly_and_f2p():
    from devi.operator.game_radar import fetch_epic_android_free_games

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "data": [
                    {
                        "title": "Free Games",
                        "offers": [{"content": {"title": "Calico", "mapping": {"slug": "calico-android-83faf9"}}}],
                    },
                    {
                        "title": "Holiday Sale",
                        "offers": [{"content": {"title": "Paid Game", "mapping": {"slug": "paid"}}}],
                    },
                ]
            }

    class FakeSess:
        def get(self, url, **kwargs):
            return FakeResp()

    res = fetch_epic_android_free_games(FakeSess())
    assert len(res) == 1
    assert res[0].title == "Calico"
    assert res[0].store == "Epic Games Mobile"
    assert res[0].claim_url.endswith("/p/calico-android-83faf9")


def test_fetch_epic_full_free_catalog_parses_zero_price():
    from devi.operator.game_radar import fetch_epic_full_free_catalog

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "data": {
                    "Catalog": {
                        "searchStore": {
                            "elements": [
                                {
                                    "id": "cat1",
                                    "namespace": "ns1",
                                    "title": "Underground Waifus TCG",
                                    "catalogNs": {"mappings": [{"pageSlug": "underground-waifus"}]},
                                    "price": {"totalPrice": {"discountPrice": 0}},
                                }
                            ]
                        }
                    }
                }
            }

    class FakeSess:
        def post(self, url, **kwargs):
            return FakeResp()

    res = fetch_epic_full_free_catalog(FakeSess(), pages=1)
    assert len(res) == 1
    assert res[0].title == "Underground Waifus TCG"
    assert res[0].claim_url.endswith("/p/underground-waifus")


def test_fetch_gog_free_catalog_parses_products():
    from devi.operator.game_radar import fetch_gog_free_catalog

    class FakeResp:
        status_code = 200

        def json(self):
            return {"products": [{"id": "g1", "title": "GOG Classic", "slug": "gog_classic"}]}

    class FakeSess:
        def get(self, url, **kwargs):
            return FakeResp()

    res = fetch_gog_free_catalog(FakeSess())
    assert len(res) == 1
    assert res[0].store == "GOG"
    assert res[0].claim_url.endswith("/gog_classic")

