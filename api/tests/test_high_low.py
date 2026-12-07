from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.database import get_session
from app.dependencies import get_current_active_user, get_optional_user
from app.main import app
from app.models import HighLowGame, Role, User
from app.rate_limit import limiter
from app.routers import games as router
from app.services import high_low

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def make_players(count: int = 8) -> high_low.Players:
    """Players whose every number grows with their index, so the higher index is always better (lower for times)."""
    info = {}
    for i in range(count):
        info[f"p{i}"] = {
            "name": f"Player{i}",
            "elo": 1500 + i,
            "elo_peak": 1600 + i,
            "tournaments": 10 + i,
            "matches": 20 + i,
            "match_wins": 5 + i,
            "match_winrate": 40.0 + i,
            "winrate": 45.0 + i,
            "best_time": 300 - i,
            "avg_time": 400.5 - i,
            "rank": i + 1,
        }
    return high_low.Players(sorted(info), info)


PLAYERS = make_players()


def better_side(game: dict) -> str:
    a, b = game["round"]["champion"]["id"], game["round"]["challenger"]["id"]
    return high_low.better(PLAYERS, game["round"]["stat"], a, b)


@pytest.fixture
def clock(monkeypatch):
    moment = {"now": NOW}
    monkeypatch.setattr(router, "now", lambda: moment["now"])
    return moment


@pytest.fixture
def client(session, monkeypatch, clock):
    monkeypatch.setattr(high_low, "players", lambda session: PLAYERS)
    app.dependency_overrides[get_session] = lambda: session
    limiter.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()
    limiter.clear()


def member(session, nickname="gamer", discord_id="1") -> User:
    user = User(nickname=nickname, discord_id=discord_id, role=Role.user)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def act_as(user: User | None):
    if user is None:
        app.dependency_overrides.pop(get_current_active_user, None)
        app.dependency_overrides[get_optional_user] = lambda: None
        return
    app.dependency_overrides[get_current_active_user] = lambda: user
    app.dependency_overrides[get_optional_user] = lambda: user


def play(client, game: dict, right: bool) -> dict:
    best = better_side(game)
    side = best if right else ("b" if best == "a" else "a")
    response = client.post("/api/v1/games/high-low/pick", json={"round": game["round"]["no"], "side": side})
    assert response.status_code == 200, response.text
    return response.json()


def test_signed_out_visitors_cannot_play(client):
    act_as(None)
    assert client.get("/api/v1/games/high-low/state").status_code == 401
    assert client.post("/api/v1/games/high-low/start").status_code == 401


def test_the_page_gets_names_not_numbers(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    assert game["status"] == "playing" and game["lives"] == 3 and game["score"] == 0
    r = game["round"]
    assert r["no"] == 1 and r["stat"] in high_low.STATS
    assert set(r["champion"]) == {"id", "name"} and r["champion"]["id"] != r["challenger"]["id"]
    assert r["seconds_left"] == high_low.SECONDS


def test_right_pick_scores_and_the_right_player_moves_left(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    right_player = game["round"]["challenger"]["id"]
    out = play(client, game, right=True)
    assert out["right"] and not out["timed_out"]
    assert out["game"]["score"] == 1 and out["game"]["lives"] == 3
    assert out["game"]["round"]["champion"]["id"] == right_player
    assert out["game"]["round"]["no"] == 2
    # The page shows both numbers during the reveal, so the next clock starts after it
    assert out["game"]["round"]["seconds_left"] == high_low.SECONDS + high_low.REVEAL
    assert None not in out["values"]


def test_the_right_player_moves_left_even_when_worse(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    # Play until a round where the left player is the better one
    while better_side(game) != "a":
        game = play(client, game, right=True)["game"]
    right_player = game["round"]["challenger"]["id"]
    out = play(client, game, right=True)
    assert out["game"]["round"]["champion"]["id"] == right_player


def test_three_wrong_picks_end_the_game(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    for lives in (2, 1, 0):
        out = play(client, game, right=False)
        assert not out["right"] and out["game"]["lives"] == lives
        game = out["game"]
    assert game["status"] == "over" and game["round"] is None


def test_the_same_round_cannot_be_answered_twice(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    play(client, game, right=True)
    again = client.post("/api/v1/games/high-low/pick", json={"round": 1, "side": "a"})
    assert again.status_code == 409


def test_a_late_pick_is_a_miss(client, session, clock):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    clock["now"] = NOW + timedelta(seconds=high_low.SECONDS + high_low.GRACE + 1)
    out = play(client, game, right=True)
    assert out["timed_out"] and not out["right"] and out["game"]["lives"] == 2


def test_leaving_the_page_does_not_stop_the_clock(client, session, clock):
    act_as(member(session))
    client.post("/api/v1/games/high-low/start")
    clock["now"] = NOW + timedelta(minutes=5)
    state = client.get("/api/v1/games/high-low/state").json()
    assert state["game"]["lives"] == 2 and state["game"]["round"]["no"] == 2


def test_start_while_playing_returns_the_running_game(client, session):
    act_as(member(session))
    first = client.post("/api/v1/games/high-low/start").json()
    again = client.post("/api/v1/games/high-low/start").json()
    assert again == first
    assert len(session.exec(select(HighLowGame)).all()) == 1


def lose(client):
    game = client.post("/api/v1/games/high-low/start").json()
    while game["status"] == "playing":
        game = play(client, game, right=False)["game"]
    return game


def test_three_games_a_day_then_tomorrow(client, session, clock):
    act_as(member(session))
    for attempt in (1, 2, 3):
        assert lose(client)["attempt"] == attempt
    refused = client.post("/api/v1/games/high-low/start")
    assert refused.status_code == 409
    state = client.get("/api/v1/games/high-low/state").json()
    assert state["games_left"] == 0 and state["games_played"] == 3
    # Midnight in Moscow is 21:00 UTC
    clock["now"] = datetime(2026, 12, 7, 21, 0, 1, tzinfo=UTC)
    assert client.post("/api/v1/games/high-low/start").json()["attempt"] == 1


def test_everyone_meets_the_same_players_in_the_same_attempt(client, session):
    act_as(member(session, "one", "1"))
    a = client.post("/api/v1/games/high-low/start").json()
    act_as(member(session, "two", "2"))
    b = client.post("/api/v1/games/high-low/start").json()
    assert a["round"] == b["round"]


def test_meeting_everyone_clears_the_game(client, session):
    act_as(member(session))
    game = client.post("/api/v1/games/high-low/start").json()
    while game["status"] == "playing":
        game = play(client, game, right=True)["game"]
    assert game["status"] == "cleared" and game["score"] == len(PLAYERS.pool) - 1


def test_leaderboard_keeps_each_members_best_game(client, session, clock):
    one, two = member(session, "one", "1"), member(session, "two", "2")
    for user, scores in ((one, [3, 5]), (two, [4])):
        for attempt, score in enumerate(scores, 1):
            session.add(
                HighLowGame(
                    user_id=user.id,
                    day=NOW.date(),
                    attempt=attempt,
                    seed="s",
                    status="over",
                    score=score,
                    lives=0,
                    champion_id="p0",
                    used="[]",
                    started_at=NOW,
                    finished_at=NOW + timedelta(minutes=attempt),
                )
            )
    session.add(
        HighLowGame(
            user_id=two.id,
            day=NOW.date() - timedelta(days=3),
            attempt=1,
            seed="s",
            status="over",
            score=9,
            lives=0,
            champion_id="p0",
            used="[]",
            started_at=NOW,
            finished_at=NOW - timedelta(days=3),
        )
    )
    session.commit()
    act_as(None)
    today = client.get("/api/v1/games/high-low/leaderboard").json()
    assert [(r["place"], r["nickname"], r["score"]) for r in today["rows"]] == [(1, "one", 5), (2, "two", 4)]
    ever = client.get("/api/v1/games/high-low/leaderboard?period=all").json()
    assert [(r["nickname"], r["score"]) for r in ever["rows"]] == [("two", 9), ("one", 5)]
    act_as(one)
    mine = client.get("/api/v1/games/high-low/leaderboard?period=all&limit=1").json()
    assert mine["mine"] == {"place": 2, "nickname": "one", "score": 5, "me": True}


def test_only_the_top_active_players_by_elo_are_drawn(session, monkeypatch):
    class Rating:
        def __init__(self, rank):
            self.elo, self.peak, self.rank = 1500, 1600, rank

    class Pd:
        def __init__(self, name):
            self.name = name

    snap = type("Snap", (), {"players": {f"p{i}": Pd(f"P{i}") for i in range(60)}})()
    ratings = {f"p{i}": Rating(i + 1 if i < 55 else None) for i in range(60)}
    monkeypatch.setattr(high_low, "snapshot", lambda session: snap)
    monkeypatch.setattr(high_low, "elo_ratings", lambda session, snap: ratings)
    monkeypatch.setattr(high_low, "summary", lambda pd: {"name": pd.name})
    monkeypatch.setattr(high_low, "_kept", None)
    players = high_low.players(session)
    assert players.pool == [f"p{i}" for i in range(high_low.TOP)]
    assert len(players.info) == 60
