"""A player's places in the years' top players lists on their page: never before the list itself gives them away."""

import importlib
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import get_session
from app.main import app
from app.models import Match, MatchDraft, MatchPlayer, PlayerMerge, Role, TopEntry, TopList, Tournament, User
from app.security import create_access_token
from app.services.player_views import top_places

NOW = datetime.now(UTC)
PAST = NOW - timedelta(minutes=1)
FUTURE = NOW + timedelta(minutes=1)


def add_list(session, year: int = 2026, public: bool = True, size: int = 15) -> TopList:
    row = TopList(year=year, title=f"Top {year}", title_en=f"Top {year} en", size=size, public=public, updated_at=NOW)
    session.add(row)
    session.commit()
    return row


def add_place(session, place: int, player_id: str | None, publish_at: datetime | None, year: int = 2026) -> TopEntry:
    entry = TopEntry(
        year=year, place=place, player_id=player_id, player_name=player_id or "x", publish_at=publish_at, updated_at=NOW
    )
    session.add(entry)
    session.commit()
    return entry


def test_a_place_that_is_out_shows(session):
    add_list(session)
    add_place(session, 7, "A", PAST)
    assert top_places(session, "A") == [
        {"year": 2026, "place": 7, "size": 15, "title": "Top 2026", "title_en": "Top 2026 en"}
    ]


def test_a_draft_never_shows(session):
    add_list(session)
    add_place(session, 7, "A", None)
    assert top_places(session, "A") == []


def test_a_place_set_to_come_out_later_waits(session):
    add_list(session)
    entry = add_place(session, 1, "A", FUTURE)
    assert top_places(session, "A") == []
    entry.publish_at = PAST
    session.add(entry)
    session.commit()
    assert [p["place"] for p in top_places(session, "A")] == [1]


def test_a_hidden_list_shows_nothing_even_with_places_out(session):
    row = add_list(session, public=False)
    add_place(session, 3, "A", PAST)
    assert top_places(session, "A") == []
    row.public = True
    session.add(row)
    session.commit()
    assert [p["place"] for p in top_places(session, "A")] == [3]


def test_unpublishing_takes_it_back(session):
    add_list(session)
    entry = add_place(session, 4, "A", PAST)
    assert top_places(session, "A")
    entry.publish_at = None
    session.add(entry)
    session.commit()
    assert top_places(session, "A") == []


def test_only_the_players_own_places(session):
    add_list(session)
    add_place(session, 2, "B", PAST)
    add_place(session, 9, None, PAST)  # a place not tied to anyone's page
    assert top_places(session, "A") == []
    assert [p["place"] for p in top_places(session, "B")] == [2]


def test_merged_accounts_count_as_one_player(session):
    session.add(PlayerMerge(user_id="A-old", into_id="A", created_at=NOW))
    add_list(session)
    add_place(session, 5, "A-old", PAST)
    assert [p["place"] for p in top_places(session, "A")] == [5]
    assert [p["place"] for p in top_places(session, "A-old")] == [5]


def test_several_years_newest_first(session):
    add_list(session, 2025)
    add_list(session, 2026)
    add_list(session, 2027, public=False)
    add_place(session, 10, "A", PAST, 2025)
    add_place(session, 2, "A", PAST, 2026)
    add_place(session, 1, "A", PAST, 2027)
    assert [(p["year"], p["place"]) for p in top_places(session, "A")] == [(2026, 2), (2025, 10)]


@pytest.fixture
def client_as(session):
    app.dependency_overrides[get_session] = lambda: session
    session.add(Tournament(id="t0", title="Abyss Fast Soup 0"))
    session.add(Match(id="m0", tournament_id="t0", created_at=datetime(2026, 3, 1, tzinfo=UTC), raw="{}"))
    session.add(MatchDraft(id="d0", match_id="m0", game_no=1, status="FINISHED"))
    for slot, name in enumerate("AB"):
        session.add(
            MatchPlayer(draft_id="d0", match_id="m0", slot=slot, user_id=name, full_name=name, clear_time=100 + slot)
        )
    session.commit()
    importlib.import_module("app.services.stats.snapshot")._cache.clear()

    def make(role: Role | None) -> TestClient:
        if role is None:
            return TestClient(app)
        user = User(nickname=f"u-{role.value}", discord_id=role.value, role=role)
        session.add(user)
        session.commit()
        token = create_access_token({"sub": str(user.id), "role": user.role.value})
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    yield make
    app.dependency_overrides.clear()


def test_the_player_page_shows_the_same_to_everyone_a_super_admin_included(session, client_as):
    add_list(session)
    add_place(session, 6, "A", PAST)
    add_place(session, 1, "B", FUTURE)
    for role in (None, Role.user, Role.super_admin):
        client = client_as(role)
        assert [p["place"] for p in client.get("/api/v1/players/A").json()["top_places"]] == [6]
        assert client.get("/api/v1/players/B").json()["top_places"] == []
        # Narrowing the statistics doesn't change it
        assert [p["place"] for p in client.get("/api/v1/players/A?tournament=t0").json()["top_places"]] == [6]
