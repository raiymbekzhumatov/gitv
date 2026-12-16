"""Games annulled on the match page and players removed from a tournament on its page (services/voided.py)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.database import get_session
from app.dependencies import get_current_active_user
from app.main import app
from app.models import Match, MatchDraft, MatchPlayer, Role, Tournament, User
from app.services.match_checks import NO_RESULT
from app.services.stats import snapshot


@pytest.fixture
def client(session):
    import importlib

    importlib.import_module("app.services.stats.snapshot")._cache.clear()
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def sign_in(role: Role) -> None:
    app.dependency_overrides[get_current_active_user] = lambda: User(nickname="orga", discord_id="1", role=role)


def add_match(session, mid: str, a: str, b: str, times: list[tuple[int, int]], day: int = 1) -> None:
    """A match of a against b, one game per (a's time, b's time)."""
    session.add(Match(id=mid, tournament_id="t", created_at=datetime(2026, 1, day, tzinfo=UTC), raw="{}"))
    for n, pair in enumerate(times, 1):
        gid = f"{mid}-g{n}"
        session.add(MatchDraft(id=gid, match_id=mid, game_no=n, status="FINISHED"))
        for slot, (name, t) in enumerate(zip((a, b), pair, strict=True)):
            session.add(
                MatchPlayer(draft_id=gid, match_id=mid, slot=slot, user_id=f"u{name}", full_name=name, clear_time=t)
            )


@pytest.fixture
def world(session):
    session.add(Tournament(id="t", title="Cup"))
    # A beats B 2:0 on time; C beats A 1:0
    add_match(session, "m1", "A", "B", [(100, 200), (100, 200)])
    add_match(session, "m2", "C", "A", [(100, 200)], day=2)
    session.commit()


def fresh(session):
    return snapshot(session, fresh=True)


# Annulled games


def annul(client, mid="m1", game="m1-g1"):
    return client.put(f"/api/v1/matches/{mid}/games/{game}/annulled")


def test_only_organizers_and_admins_can_annul(session, client, world):
    sign_in(Role.writer)
    assert annul(client).status_code == 403
    assert client.delete("/api/v1/matches/m1/games/m1-g1/annulled").status_code == 403
    sign_in(Role.event_organizer)
    assert annul(client).status_code == 200
    assert annul(client, game="nope").status_code == 404


def test_an_annulled_game_is_shown_but_counts_for_nothing(session, client, world):
    sign_in(Role.admin)
    match = annul(client).json()
    game, other = match["games"]
    assert game["annulled_by"] == "orga" and game["winner_slot"] is None
    assert [p["result"] for p in game["players"]] == [NO_RESULT, NO_RESULT]
    assert other["annulled_by"] is None and other["winner_slot"] == 0
    assert match["winner"] == 0  # the game left still decides
    snap = fresh(session)
    assert [g.draft_id for g in snap.players["uB"].games] == ["m1-g2"]
    assert snap.outcomes["m1"].winner == "uA"


def test_annulling_every_game_leaves_the_match_without_a_result(session, client, world):
    sign_in(Role.admin)
    annul(client, "m2", "m2-g1")
    match = client.get("/api/v1/matches/m2").json()
    assert match["winner"] is None
    snap = fresh(session)
    assert "m2" not in snap.outcomes and "uC" not in snap.players


def test_taking_the_annulment_back_counts_the_game_again(session, client, world):
    sign_in(Role.admin)
    annul(client)
    match = client.delete("/api/v1/matches/m1/games/m1-g1/annulled").json()
    assert match["games"][0]["annulled_by"] is None and match["games"][0]["winner_slot"] == 0
    assert client.delete("/api/v1/matches/m1/games/m1-g1/annulled").status_code == 404
    assert len(fresh(session).players["uB"].games) == 2


# Cancelled games (never played)


def cancel(client, mid="m1", game="m1-g1"):
    return client.put(f"/api/v1/matches/{mid}/games/{game}/cancelled")


def test_only_organizers_and_admins_can_cancel(session, client, world):
    sign_in(Role.writer)
    assert cancel(client).status_code == 403
    sign_in(Role.event_organizer)
    assert cancel(client).status_code == 200
    assert cancel(client, game="nope").status_code == 404


def test_a_cancelled_game_leaves_the_page_and_counts_for_nothing_even_with_times_entered_by_hand(
    session, client, world
):
    sign_in(Role.admin)
    body = {
        "players": [
            {"slot": 0, "rooms": [50, 50, 50], "restarts": 0},
            {"slot": 1, "rooms": [60, 60, 60], "restarts": 0},
        ]
    }
    assert client.put("/api/v1/matches/m1/games/m1-g1/result", json=body).status_code == 200
    match = cancel(client).json()
    assert [g["id"] for g in match["games"]] == ["m1-g2"]
    assert match["cancelled_games"] == [{"id": "m1-g1", "game_no": 1, "cancelled_by": "orga"}]
    assert [s["games_won"] for s in match["sides"]] == [1, 0]
    listed = client.get("/api/v1/matches", params={"q": ""}).json()["items"]
    assert next(m for m in listed if m["id"] == "m1")["games"] == 1
    snap = fresh(session)
    assert [g.draft_id for g in snap.players["uB"].games] == ["m1-g2"]


def test_a_cancelled_game_comes_back_like_an_annulled_one(session, client, world):
    sign_in(Role.admin)
    annul(client)
    cancel(client)  # an annulled game may be cancelled too
    match = client.delete("/api/v1/matches/m1/games/m1-g1/annulled").json()
    assert len(match["games"]) == 2 and match["cancelled_games"] == []
    assert len(fresh(session).players["uB"].games) == 2


# Whole matches cancelled as never played


def test_a_cancelled_match_leaves_the_lists_and_counts_for_nothing(session, client, world):
    sign_in(Role.writer)
    assert client.put("/api/v1/matches/m1/cancelled").status_code == 403
    sign_in(Role.event_organizer)
    assert client.put("/api/v1/matches/nope/cancelled").status_code == 404
    assert client.put("/api/v1/matches/m1/cancelled").status_code == 204
    listed = [m["id"] for m in client.get("/api/v1/matches", params={"q": ""}).json()["items"]]
    assert "m1" not in listed and "m2" in listed
    page = client.get("/api/v1/matches/m1").json()
    assert page["cancelled_by"] == "orga" and page["winner"] is None
    assert all(g["annulled_by"] is None for g in page["games"])  # the match is, not each game
    cancelled = client.get("/api/v1/matches/cancelled", params={"tournament": "t"}).json()
    assert [(c["id"], c["name"]) for c in cancelled] == [("m1", "A – B")]
    snap = fresh(session)
    assert "m1" not in snap.outcomes and "uB" not in snap.players

    assert client.delete("/api/v1/matches/m1/cancelled").status_code == 204
    assert client.delete("/api/v1/matches/m1/cancelled").status_code == 404
    assert client.get("/api/v1/matches/m1").json()["cancelled_by"] is None
    assert fresh(session).outcomes["m1"].winner == "uA"


# Players removed from a tournament


def remove(client, pid="uB"):
    return client.put(f"/api/v1/tournaments/t/players/{pid}/removed")


def test_only_organizers_and_admins_can_remove_a_player(session, client, world):
    fresh(session)
    sign_in(Role.writer)
    assert remove(client).status_code == 403
    sign_in(Role.event_organizer)
    assert remove(client).status_code == 204
    assert remove(client, "nobody").status_code == 404


def test_a_removed_players_matches_count_for_no_one(session, client, world):
    fresh(session)
    sign_in(Role.admin)
    remove(client, "uA")
    snap = fresh(session)
    assert "m1" not in snap.outcomes and "m2" not in snap.outcomes
    assert not snap.players.get("uB") or not snap.players["uB"].games
    page = client.get("/api/v1/tournaments/t").json()
    assert "uA" not in [r["player"]["id"] for r in page["table"]]
    assert page["removed_players"] == [{"id": "uA", "name": "A", "set_by": "orga", "tournament_id": "t"}]
    match = client.get("/api/v1/matches/m1").json()
    assert match["removed_player"] and match["winner"] is None


def test_a_removed_player_can_be_put_back(session, client, world):
    fresh(session)
    sign_in(Role.admin)
    remove(client, "uA")
    assert client.delete("/api/v1/tournaments/t/players/uA/removed").status_code == 204
    assert client.delete("/api/v1/tournaments/t/players/uA/removed").status_code == 404
    snap = fresh(session)
    assert snap.outcomes["m1"].winner == "uA" and snap.outcomes["m2"].winner == "uC"
    assert client.get("/api/v1/tournaments/t").json()["removed_players"] == []
