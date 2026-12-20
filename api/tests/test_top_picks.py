from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.database import get_session
from app.main import app
from app.models import Role, TopEntry, TopList, User
from app.rate_limit import limiter
from app.routers import top_picks
from app.security import create_access_token

URL = "/api/v1/top-players/2026/picks"


@pytest.fixture
def join(session, monkeypatch):
    """Makes a signed-in member's client; None: a guest."""
    players = {f"id-p{i}": SimpleNamespace(id=f"id-p{i}", name=f"p{i}") for i in range(1, 21)}
    monkeypatch.setattr(top_picks, "snapshot", lambda session: SimpleNamespace(players=players))
    monkeypatch.setattr(top_picks, "CANDIDATES", {})
    app.dependency_overrides[get_session] = lambda: session
    limiter.clear()
    now = datetime.now(UTC)
    session.add(TopList(year=2026, title="Top", public=True, updated_at=now))
    for place in range(1, 16):
        session.add(TopEntry(year=2026, place=place, player_id=f"id-p{place}", player_name=f"p{place}", updated_at=now))
    session.commit()

    def make(name: str | None, role: Role = Role.user) -> TestClient:
        if name is None:
            return TestClient(app)
        user = User(nickname=name, discord_id=name, role=role)
        session.add(user)
        session.commit()
        token = create_access_token({"sub": str(user.id), "role": user.role.value})
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    reveal(session, 15)
    yield make
    app.dependency_overrides.clear()
    limiter.clear()


def reveal(session, *places: int, at: datetime | None = None) -> None:
    for entry in session.exec(select(TopEntry).where(TopEntry.place.in_(places))):
        entry.publish_at = at or datetime.now(UTC) - timedelta(minutes=1)
        session.add(entry)
    session.commit()


def put(client: TestClient, place: int, player: int):
    return client.put(f"{URL}/{place}", json={"player_id": f"id-p{player}"})


def mine(body: dict) -> dict[int, str]:
    return {p["place"]: p["player_name"] for p in body["mine"]}


def test_a_player_stands_at_one_place(join):
    ann = join("ann")
    put(ann, 14, 3)
    assert mine(put(ann, 10, 3).json()) == {10: "p3"}
    assert mine(put(ann, 10, 4).json()) == {10: "p4"}
    assert mine(ann.delete(f"{URL}/10").json()) == {}


def test_who_can_pick_and_what(join, session):
    guest, ann, boss = join(None), join("ann"), join("boss", Role.super_admin)
    assert put(guest, 14, 3).status_code == 401
    assert mine(put(boss, 14, 3).json()) == {14: "p3"}  # a super admin plays like everyone
    assert guest.get(URL).json()["next"][0]["choices"][0]["voters"] == ["boss"]
    assert put(ann, 15, 3).status_code == 409  # out
    assert put(ann, 14, 15).status_code == 409  # already in the top
    assert put(ann, 16, 3).status_code == 422
    assert put(ann, 14, 99).status_code == 404
    session.get(TopList, 2026).public = False
    session.commit()
    assert ann.get(URL).status_code == 404 and put(ann, 14, 3).status_code == 404


def test_the_next_place_shows_who_picked_whom(join, session):
    ann, bob, cid = join("ann"), join("bob"), join("cid")
    put(ann, 13, 14)
    put(bob, 13, 14)
    put(cid, 13, 5)
    put(cid, 12, 6)
    body = join(None).get(URL).json()
    assert [n["place"] for n in body["next"]] == [14] and body["next"][0]["choices"] == []
    reveal(session, 14)
    body = cid.get(URL).json()
    assert body["open"] == list(range(1, 14))
    (place,) = body["next"]
    assert place["place"] == 13 and place["votes"] == 3
    first, second = place["choices"]
    # p14 came out at the 14th place: still listed, and said to be out
    assert (first["player_name"], first["voters"], first["out_place"], first["mine"]) == (
        "p14",
        ["ann", "bob"],
        14,
        False,
    )
    assert (second["player_name"], second["out_place"], second["mine"]) == ("p5", None, True)


def test_nothing_tells_what_is_still_closed(join, session):
    ann = join("ann")
    put(ann, 14, 13)
    reveal(session, 14)
    reveal(session, 13, at=datetime.now(UTC) + timedelta(days=1))
    pick = ann.get(URL).json()["mine"][0]
    assert pick["outcome"] == "miss" and pick["out_place"] is None  # one place off, but that isn't known yet
    reveal(session, 13)
    pick = ann.get(URL).json()["mine"][0]
    assert pick["outcome"] == "near" and pick["out_place"] == 13


def test_the_score_and_the_rank(join, session):
    ann, bob, cid, dan = join("ann"), join("bob"), join("cid"), join("dan")
    put(ann, 14, 14)
    put(ann, 13, 12)
    put(ann, 12, 20)
    put(bob, 14, 14)
    put(cid, 14, 1)
    put(dan, 3, 3)
    assert ann.get(URL).json()["score"] is None
    reveal(session, 14, 13, 12)
    assert ann.get(URL).json()["score"] == {"exact": 1, "near": 1, "miss": 1, "points": 4, "rank": 1, "members": 3}
    assert bob.get(URL).json()["score"]["rank"] == 2
    assert dan.get(URL).json()["score"] is None


def test_the_top_five_are_next_together(join, session):
    ann = join("ann")
    put(ann, 1, 2)
    reveal(session, *range(6, 15))
    assert [n["place"] for n in ann.get(URL).json()["next"]] == [1, 2, 3, 4, 5]
    reveal(session, *range(1, 6))
    body = ann.get(URL).json()
    assert body["next"] == [] and body["open"] == [] and body["mine"][0]["outcome"] == "near"


def test_banned_members_dont_count(join, session):
    put(join("ann"), 14, 3)
    session.exec(select(User).where(User.nickname == "ann")).one().disabled = True
    session.commit()
    assert join(None).get(URL).json()["next"][0]["votes"] == 0


def test_only_the_candidates_can_be_picked(join, monkeypatch):
    ann = join("ann")
    assert ann.get(URL).json()["candidates"] is None
    monkeypatch.setattr(top_picks, "CANDIDATES", {2026: frozenset({"id-p1", "id-p2"})})
    assert ann.get(URL).json()["candidates"] == ["id-p1", "id-p2"]
    assert put(ann, 14, 3).status_code == 422
    assert mine(put(ann, 14, 2).json()) == {14: "p2"}
