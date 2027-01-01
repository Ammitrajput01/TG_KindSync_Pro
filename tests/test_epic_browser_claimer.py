from devi.operator.epic_browser_claimer import get_unclaimed_epic_items, mark_epic_claimed
from devi.operator.game_radar import FreeGameItem


def test_get_unclaimed_epic_items_filters_already_claimed(tmp_path, monkeypatch):
    dbp = tmp_path / "epic_browser.sqlite"
    sample_pc = [
        FreeGameItem("epic:101", "Calico PC", "PC (Epic)", "Epic Games Store", "$14.99", "2026-12-31", "https://store.epicgames.com/p/calico"),
        FreeGameItem("epic:102", "Another Crab", "PC (Epic)", "Epic Games Store", "$29.99", "2026-12-31", "https://store.epicgames.com/p/crab"),
    ]
    sample_and = [
        FreeGameItem("epic_android:calico", "Calico Mobile", "Android (Epic Mobile)", "Epic Games Mobile", "FREE Promo", "Weekly Drop", "https://store.epicgames.com/p/calico-android"),
    ]
    monkeypatch.setattr("devi.operator.epic_browser_claimer._make_http_session", lambda: object())
    monkeypatch.setattr("devi.operator.epic_browser_claimer.fetch_epic_free_games", lambda s: sample_pc)
    monkeypatch.setattr("devi.operator.epic_browser_claimer.fetch_epic_android_free_games", lambda s: sample_and)

    mark_epic_claimed(sample_pc[1], db_path=dbp)
    unclaimed = get_unclaimed_epic_items(db_path=dbp)
    titles = [x.title for x in unclaimed]
    assert "Calico PC" in titles
    assert "Calico Mobile" in titles
    assert "Another Crab" not in titles

