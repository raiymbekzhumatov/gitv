"""Players tied to their Discord account: "Connect Discord" on the profile page, the draft site's Discord names it
checks against, and the stream API's resolve-discord, which never shows a Discord id."""

import importlib
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.database import get_session
from app.main import app
from app.models import DiscordName, MatchPlayer, PlayerMerge, User
from app.rate_limit import limiter
from app.services import api_keys, discord_players
from app.services.discord_players import clean_username, link_user, refresh_names

from .smoke_data import seed

ID1 = "123456789012345678"
REAL_ASYNC_CLIENT = httpx.AsyncClient
ID2 = "223456789012345678"


@pytest.fixture
def client(session):
    seed(session)
    importlib.import_module("app.services.stats.snapshot")._cache.clear()
    app.dependency_overrides[get_session] = lambda: session
    limiter.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()
    limiter.clear()


@pytest.fixture
def key(client, session):
    _, raw = api_keys.issue(session, "bot")
    return {"X-API-Key": raw}


def named(session, **names: str | None) -> None:
    for uid, name in names.items():
        session.add(DiscordName(user_id=uid, name=name, checked_at=datetime.now(UTC)))
    session.commit()


def account(session, discord_id: str, username: str, nickname: str | None = None) -> User:
    user = User(nickname=nickname or f"u{discord_id[:6]}", discord_id=discord_id, discord_username=username)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def resolve(client, key, **params) -> httpx.Response:
    return client.get("/api/v1/stream-api/players/resolve-discord", params=params, headers=key)


def test_usernames_are_cleaned_as_discord_has_them():
    assert clean_username("  @Aether_01 ") == "aether_01"
    assert clean_username("@@aether") is None  # one @ only
    assert clean_username("Aether Main") is None
    assert clean_username("a") is None


def test_without_a_tie_nobody_is_found_and_discord_is_null(client, session, key):
    # The draft site's names alone tie nobody: only a member's "Connect Discord" does
    named(session, **{"smoke-p1": "aether_01"})
    account(session, ID1, "aether_01")
    assert resolve(client, key, discord_username="aether_01").status_code == 404
    assert resolve(client, key, discord_user_id=ID1).status_code == 404
    stats = client.get("/api/v1/stream-api/players/smoke-p1/stats", headers=key).json()
    assert stats["player"]["discord"] is None and stats["player"]["profile_url"].endswith("/player/smoke-p1")


def test_a_tied_player_is_found_by_id_and_username_and_the_id_is_never_shown(client, session, key):
    named(session, **{"smoke-p1": "aether_01"})
    user = account(session, ID1, "aether_01")
    assert link_user(session, user) == "linked"
    by_id = resolve(client, key, discord_user_id=ID1)
    by_name = resolve(client, key, discord_username=" @Aether_01")
    assert by_id.status_code == by_name.status_code == 200
    player = by_id.json()["player"]
    assert player == by_name.json()["player"]
    assert player["id"] == "smoke-p1" and player["name"] == "Aether"
    assert player["profile_url"].endswith("/player/smoke-p1")
    assert player["discord"] == {"username": "aether_01"}
    stats = client.get("/api/v1/stream-api/players/smoke-p1/stats", headers=key)
    assert stats.json()["player"] == player
    recent = client.get("/api/v1/stream-api/players/smoke-p1/stats/recent", headers=key)
    assert recent.json()["player"] == player
    for r in (by_id, by_name, stats, recent):
        assert ID1 not in r.text
    # Renamed on Discord: the next sign-in tells GITV; the id finds them before and after, the old name no more
    user.discord_username = "aether_02"
    session.add(user)
    session.commit()
    assert resolve(client, key, discord_user_id=ID1).json()["player"]["discord"] == {"username": "aether_02"}
    assert resolve(client, key, discord_username="aether_02").json()["player"]["id"] == "smoke-p1"
    assert resolve(client, key, discord_username="aether_01").status_code == 404
    assert link_user(session, user) == "already"


def test_one_account_per_player_and_no_guessing(client, session):
    named(session, **{"smoke-p1": "aether_01", "smoke-p2": "twin", "smoke-p3": "twin"})
    first = account(session, ID1, "aether_01")
    assert link_user(session, first) == "linked"
    # Another Discord account with that name (the first renamed since): the player stays the first's
    second = account(session, ID2, "aether_01")
    assert link_user(session, second) == "taken" and second.player_id is None
    session.refresh(first)
    assert first.player_id == "smoke-p1"
    twin = account(session, "323456789012345678", "twin")
    assert link_user(session, twin) == "ambiguous" and twin.player_id is None
    nobody = account(session, "423456789012345678", "stranger")
    assert link_user(session, nobody) == "none"


def test_bad_or_ambiguous_lookups(client, session, key):
    # An old username still stored for someone who hasn't signed in since renaming, now someone else's
    named(session, **{"smoke-p2": "twin", "smoke-p3": "twin_new"})
    a = account(session, ID1, "twin")
    link_user(session, a)
    b = account(session, ID2, "twin_new")
    link_user(session, b)
    b.discord_username = "twin"
    session.add(b)
    session.commit()
    assert resolve(client, key).status_code == 400
    assert resolve(client, key, discord_user_id=ID1, discord_username="twin").status_code == 400
    assert resolve(client, key, discord_user_id="abc").status_code == 400
    assert resolve(client, key, discord_username="two words").status_code == 400
    assert resolve(client, key, discord_username="twin").status_code == 409
    assert resolve(client, key, discord_username="nobody_here").status_code == 404
    unkeyed = client.get("/api/v1/stream-api/players/resolve-discord", params={"discord_username": "twin"})
    assert unkeyed.status_code == 401


def test_merged_accounts_are_one_player(client, session, key):
    # The name is on the account merged into smoke-p3
    named(session, **{"smoke-p4": "dain"})
    session.add(PlayerMerge(user_id="smoke-p4", into_id="smoke-p3", created_at=datetime.now(UTC)))
    session.commit()
    importlib.import_module("app.services.stats.snapshot")._cache.clear()
    user = account(session, ID1, "dain")
    assert link_user(session, user) == "linked"
    player = resolve(client, key, discord_user_id=ID1).json()["player"]
    assert player["id"] == "smoke-p3" and player["discord"] == {"username": "dain"}


def sign_in_with_discord(client, monkeypatch, discord_id: str, username: str, link: bool) -> str:
    """Goes through /auth/discord/login and /callback with Discord answering as this account; returns the fragment
    the frontend gets."""

    def discord(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t"})
        return httpx.Response(200, json={"id": discord_id, "username": username, "email": "never@kept"})

    monkeypatch.setattr(
        "app.routers.discord.httpx.AsyncClient", lambda **kw: REAL_ASYNC_CLIENT(transport=httpx.MockTransport(discord))
    )
    login = client.get("/api/v1/auth/discord/login", params={"link": 1} if link else {}, follow_redirects=False)
    state = dict(httpx.URL(login.headers["location"]).params)["state"]
    done = client.get("/api/v1/auth/discord/callback", params={"code": "c", "state": state}, follow_redirects=False)
    return done.headers["location"].split("#", 1)[1]


def test_connect_discord_on_the_profile_page(client, session, key, monkeypatch):
    named(session, **{"smoke-p1": "aether_01"})
    user = account(session, ID1, "old_name")
    # A plain sign-in confirms the account and refreshes the username, but ties nothing
    assert sign_in_with_discord(client, monkeypatch, ID1, "aether_01", link=False) == "signed_in=1"
    session.refresh(user)
    assert user.discord_username == "aether_01" and user.discord_confirmed_at and user.player_id is None
    # "Connect Discord"
    assert sign_in_with_discord(client, monkeypatch, ID1, "aether_01", link=True) == "signed_in=1&link=linked"
    me = client.get("/api/v1/users/me/discord").json()
    assert me["username"] == "aether_01" and me["confirmed_at"]
    assert me["player"] == {"id": "smoke-p1", "name": "Aether"}
    assert ID1 not in client.get("/api/v1/users/me/discord").text
    assert resolve(client, key, discord_user_id=ID1).status_code == 200
    # Disconnecting needs the site's header, then neither the id nor the username finds them
    assert client.delete("/api/v1/users/me/discord").status_code == 403
    gone = client.delete("/api/v1/users/me/discord", headers={"X-GITV": "1"})
    assert gone.status_code == 200 and gone.json()["player"] is None
    assert resolve(client, key, discord_user_id=ID1).status_code == 404
    assert resolve(client, key, discord_username="aether_01").status_code == 404
    assert client.get("/api/v1/stream-api/players/smoke-p1/stats", headers=key).json()["player"]["discord"] is None
    # Another account can't take a player that is tied: a clear answer, and the first tie stays
    assert sign_in_with_discord(client, monkeypatch, ID1, "aether_01", link=True) == "signed_in=1&link=linked"
    account(session, ID2, "someone")
    assert sign_in_with_discord(client, monkeypatch, ID2, "aether_01", link=True) == "signed_in=1&link=taken"
    session.refresh(user)
    assert user.player_id == "smoke-p1"


def test_refresh_reads_the_site_profiles_a_batch_at_a_time(session, monkeypatch):
    monkeypatch.setattr(discord_players, "PAUSE", 0)
    ids = [f"{n:024x}" for n in range(1, 5)]
    for i, uid in enumerate(ids):
        session.add(MatchPlayer(draft_id="d", match_id="m", slot=0, user_id=uid, full_name=f"P{i}"))
    session.add(MatchPlayer(draft_id="d", match_id="m", slot=1, user_id="aspig-7", full_name="Off"))
    session.commit()
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        uid = request.url.path.rsplit("/", 1)[1]
        asked.append(uid)
        if uid == ids[3]:
            return httpx.Response(404, json={"message": "Not found"})
        name = {ids[0]: " Aether_01 ", ids[1]: None}.get(uid, "lumine")
        return httpx.Response(200, content=json.dumps({"_id": uid, "discordName": name}))

    client = httpx.Client(transport=httpx.MockTransport(answer))
    assert refresh_names(session, client, limit=3) == 3
    assert refresh_names(session, client, limit=3) == 1  # the one left
    assert sorted(asked) == sorted(ids)  # the off-site player is never asked for
    names = {r.user_id: r.name for r in session.exec(discord_players.select(DiscordName))}
    assert names == {ids[0]: "aether_01", ids[1]: None, ids[2]: "lumine", ids[3]: None}
    # Checked within the week: not asked again until then
    assert refresh_names(session, client, limit=None) == 0
    row = session.get(DiscordName, ids[2])
    row.checked_at = datetime.now(UTC) - timedelta(days=8)
    session.add(row)
    session.commit()
    assert refresh_names(session, client, limit=None) == 1
