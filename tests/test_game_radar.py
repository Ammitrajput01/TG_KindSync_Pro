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
                                    "promotions": {"promotionalOffers": [{"promotionalOffers": [{"endDate": "2026-12-31T16:00:00Z"}]}]},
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
    from devi.operator.game_radar import load_steam_credentials, save_steam_credentials

    dbp = tmp_path / "steam_auth.sqlite"
    assert save_steam_credentials("kind_doctor4u1", "76561198765660823", "sid123", "sec456", db_path=dbp) is True
    loaded = load_steam_credentials(db_path=dbp)
    assert loaded["account_name"] == "kind_doctor4u1"
    assert loaded["sessionid"] == "sid123"
    assert loaded["steamLoginSecure"] == "sec456"

