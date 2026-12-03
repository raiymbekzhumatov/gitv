"""The data page: what used to take a command on the server or a change in the code, done by admins on the site."""

import importlib

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

from app.database import get_session
from app.dependencies import get_current_active_user
from app.main import app
from app.models import AdminAction, ChallongeAlias, OrganizerAlias, PlayerMerge, Role, Tournament, User
from app.services import site_settings
from app.services.banners import banner_for
from app.services.player_names import display_names
from app.services.stats import snapshot
from app.services.stats.elo import tournament_kind, weight
from app.services.stats.snapshot import major_tournament_ids

from .smoke_data import TOURNAMENT, seed

API = "/api/v1/admin/data"


@pytest.fixture
def client(session):
    seed(session)  # Aether, Lumine, Paimon, Dainsleif in Abyss Smoke Cup 1, organized by Katheryne
    importlib.import_module("app.services.stats.snapshot")._cache.clear()
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def act_as(session, role: Role) -> User:
    user = User(nickname=f"u_{role.value}", discord_id=role.value, role=role)
    session.add(user)
    session.commit()
    app.dependency_overrides[get_current_active_user] = lambda: user
    return user


def test_only_admins_and_super_admins_open_it(client, session):
    for role in (Role.user, Role.writer, Role.event_organizer):
        act_as(session, role)
        assert client.get(f"{API}/players").status_code == 403
    for role in (Role.admin, Role.super_admin):
        act_as(session, role)
        assert client.get(f"{API}/players").status_code == 200


def test_players_are_found_renamed_merged_and_tied_and_every_change_is_logged(client, session):
    act_as(session, Role.admin)
    found = client.get(f"{API}/players", params={"q": "lumi"}).json()
    assert [p["id"] for p in found] == ["smoke-p2"]

    assert client.put(f"{API}/players/smoke-p2/name", json={"name": "Lumine Prime"}).status_code == 200
    assert display_names(session)["smoke-p2"] == "Lumine Prime"
    assert client.get(f"{API}/players/smoke-p2").json()["shown_by_hand"] == "Lumine Prime"
    client.delete(f"{API}/players/smoke-p2/name")
    assert display_names(session)["smoke-p2"] == "Lumine"

    assert client.put(f"{API}/players/smoke-p4/merge", json={"into": "Aether"}).status_code == 200
    assert session.get(PlayerMerge, "smoke-p4").into_id == "smoke-p1"
    # Into itself (through the merge) is refused, in words
    r = client.put(f"{API}/players/smoke-p1/merge", json={"into": "smoke-p4"})
    assert r.status_code == 422 and "same account" in r.json()["detail"]
    client.delete(f"{API}/players/smoke-p4/merge")
    assert session.get(PlayerMerge, "smoke-p4") is None

    assert client.post(f"{API}/bracket-names", json={"name": "Paimonchik", "player": "Paimon"}).status_code == 200
    assert session.get(ChallongeAlias, "paimonchik").user_id == "smoke-p3"
    assert client.get(f"{API}/players", params={"q": "paimonchik"}).json()[0]["id"] == "smoke-p3"
    assert client.delete(f"{API}/bracket-names/paimonchik").status_code == 200
    assert session.get(ChallongeAlias, "paimonchik") is None

    r = client.post(f"{API}/offsite-players", json={"name": "Japanese Guy", "bracket_names": ["JPguy"]})
    assert r.status_code == 200
    assert session.get(ChallongeAlias, "jpguy").user_id == "offsite-japanese-guy"
    assert client.delete(f"{API}/offsite-players/offsite-japanese-guy").status_code == 200
    assert session.get(ChallongeAlias, "jpguy") is None

    assert client.put(f"{API}/players/nobody/name", json={"name": "x"}).status_code == 422
    log = client.get(f"{API}/log").json()
    assert len(log) == 8 and all(row["actor"] == "u_admin" for row in log)
    assert len(session.exec(select(AdminAction)).all()) == 8


def test_tournaments_are_renamed_for_good_and_marked_major_by_hand(client, session):
    act_as(session, Role.admin)
    assert client.put(f"{API}/tournaments/{TOURNAMENT}/title", json={"title": "Smoke Cup One"}).status_code == 200
    assert session.get(Tournament, TOURNAMENT).title == "Smoke Cup One"
    # The sync reading it again keeps the title set by hand
    assert site_settings.title_for(TOURNAMENT, "ABYSS SMOKE CUP 1", session) == "Smoke Cup One"
    row = next(r for r in client.get(f"{API}/tournaments").json() if r["id"] == TOURNAMENT)
    assert row["title"] == "Smoke Cup One" and row["original_title"] == "Abyss Smoke Cup 1"
    client.delete(f"{API}/tournaments/{TOURNAMENT}/title")
    assert session.get(Tournament, TOURNAMENT).title == "Abyss Smoke Cup 1"

    assert TOURNAMENT not in major_tournament_ids(session)
    client.put(f"{API}/tournaments/{TOURNAMENT}/major", json={"major": True})
    assert TOURNAMENT in major_tournament_ids(session)
    client.put(f"{API}/tournaments/{TOURNAMENT}/major", json={"major": None})
    assert TOURNAMENT not in major_tournament_ids(session)

    r = client.put(f"{API}/tournaments/{TOURNAMENT}/winner", json={"player": "Lumine", "source": "challonge"})
    assert r.status_code == 200
    row = next(r for r in client.get(f"{API}/tournaments").json() if r["id"] == TOURNAMENT)
    assert row["winner_by_hand"] == "Lumine"

    r = client.put(
        f"{API}/events", json={"event": "Smoke Series", "stages": [{"tournament": TOURNAMENT, "stage": "Main"}]}
    )
    assert r.status_code == 200
    row = next(r for r in client.get(f"{API}/tournaments").json() if r["id"] == TOURNAMENT)
    assert (row["event"], row["stage"]) == ("Smoke Series", "Main")
    client.delete(f"{API}/tournaments/{TOURNAMENT}/event")

    assert client.delete(f"{API}/tournaments/{TOURNAMENT}").status_code == 200
    assert session.get(Tournament, TOURNAMENT) is None
    assert [r["id"] for r in client.get(f"{API}/ignored").json()] == [TOURNAMENT]
    assert client.delete(f"{API}/ignored/{TOURNAMENT}").status_code == 200
    assert client.get(f"{API}/ignored").json() == []


def test_organizers_get_a_name_of_their_own(client, session):
    act_as(session, Role.admin)
    rows = client.get(f"{API}/organizers").json()
    assert rows[0]["id"] == "smoke-org" and rows[0]["shown"] == "Katheryne"
    client.put(f"{API}/organizers/smoke-org", json={"name": "Adventurers' Guild"})
    assert client.get(f"{API}/organizers").json()[0]["shown"] == "Adventurers' Guild"
    client.put(f"{API}/organizers/smoke-org", json={"name": ""})
    assert session.get(OrganizerAlias, "smoke-org") is None


def test_settings_replace_what_the_code_held(client, session):
    act_as(session, Role.admin)
    keys = [s["key"] for s in client.get(f"{API}/settings").json()]
    assert "banners_series" in keys and "tournament_titles" not in keys  # titles are set from the tournaments tab

    assert tournament_kind("Abyss Smoke Cup 1", "", False) == "other"
    r = client.put(f"{API}/settings/elo_fast_words", json={"value": ["smoke cup", " fast  soup "]})
    assert r.status_code == 200
    assert site_settings.current().elo_fast_words == ["smoke cup", "fast soup"]
    assert tournament_kind("Abyss Smoke Cup 1", "", False) == "fast"
    assert tournament_kind("Abyss Smokecup", "", False) == "fast"  # spaces optional
    assert tournament_kind("Abyss Smoke Cupcake", "", False) == "other"  # whole words only

    client.put(f"{API}/settings/elo_weights", json={"value": {"fast": 0.25}})
    assert weight("Abyss Smoke Cup 1", "", False) == 0.25
    r = client.put(f"{API}/settings/elo_weights", json={"value": {"fast": "a lot"}})
    assert r.status_code == 422

    client.put(f"{API}/settings/banners_series", json={"value": {"Abyss Smoke": "/banners/smoke.png"}})
    assert banner_for(None, "Abyss Smoke Cup 2", None) == "/banners/smoke.png"
    assert client.delete(f"{API}/settings/banners_series").status_code == 200
    assert banner_for(None, "Abyss Smoke Cup 2", "own.png") == "own.png"

    assert client.put(f"{API}/settings/tournament_titles", json={"value": {}}).status_code == 404
    # A setting changed rebuilds the statistics (it's in their data key)
    before = snapshot(session).key
    client.put(f"{API}/settings/major_system", json={"value": "Smoke"})
    assert snapshot(session).key != before
