"""aspig.gg: the API client renews its sign-in on a 401 and keeps the new cookies; Aspig's tournaments weigh as
the "aspig" Elo class."""

import json

import httpx
import pytest

from app.models import Role
from app.services import site_settings
from app.services.aspig import AspigAuthError, AspigClient, dump_tournament, ids_under, parse_cookie_header
from app.services.stats.elo import tournament_kind, weight
from tests.test_data_admin import API, act_as, client  # noqa: F401 (client is a fixture)


def fake_api(state: dict) -> httpx.MockTransport:
    """api.aspig.gg as far as signing in goes: "access=new" works, refresh needs "refresh=r1" and rotates it."""

    def handle(request: httpx.Request) -> httpx.Response:
        cookies = dict(c.split("=", 1) for c in request.headers.get("cookie", "").split("; ") if "=" in c)
        state.setdefault("seen", []).append((request.url.path, cookies))
        if request.url.path == "/token/refresh":
            if cookies.get("refresh") != "r1":
                return httpx.Response(401, json={"message": "Token Not Found"})
            return httpx.Response(
                200,
                json={},
                headers=[
                    ("set-cookie", "access=new; Domain=api.aspig.gg; Path=/; HttpOnly"),
                    ("set-cookie", "refresh=r2; Domain=api.aspig.gg; Path=/; HttpOnly"),
                ],
            )
        if cookies.get("access") != "new":
            return httpx.Response(401, json={"code": 401, "message": "Token Not Found"})
        if request.url.path == "/tournament/1":
            return httpx.Response(
                200, json={"id": 1, "stages": [{"id": 7, "rounds": [{"matches": [{"id": 70}, {"id": 71}]}]}]}
            )
        if request.url.path.startswith("/tournament/stage/"):
            return httpx.Response(200, json=[{"participant": "a", "wins": 1}])
        if request.url.path.startswith("/tournament/match/"):
            return httpx.Response(200, json={"games": []})
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def test_cookie_header_parsed():
    assert parse_cookie_header("Cookie: access=a=b; refresh=r1;  x") == {"access": "a=b", "refresh": "r1"}


def test_renews_the_sign_in_and_keeps_the_new_cookies(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(json.dumps({"access": "old", "refresh": "r1"}))
    state: dict = {}
    with AspigClient(path, transport=fake_api(state)) as api:
        assert api.tournament(1)["id"] == 1
        # The retried request and every later one carry the new cookies only
        assert state["seen"][-1][1] == {"access": "new", "refresh": "r2"}
        api.match_drafts(70)
        assert state["seen"][-1][1] == {"access": "new", "refresh": "r2"}
    assert json.loads(path.read_text()) == {"access": "new", "refresh": "r2"}
    assert path.stat().st_mode & 0o077 == 0  # the owner's only


def test_says_when_the_refresh_cookie_is_gone(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(json.dumps({"access": "old", "refresh": "expired"}))
    with AspigClient(path, transport=fake_api({})) as api, pytest.raises(AspigAuthError):
        api.tournament(1)
    with pytest.raises(AspigAuthError):
        AspigClient(tmp_path / "none.json")


def test_dump_saves_stages_and_matches(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(json.dumps({"access": "new", "refresh": "r1"}))
    with AspigClient(path, transport=fake_api({})) as api:
        counts = dump_tournament(api, 1, tmp_path / "out")
    assert counts == {"stages": 1, "matches": 2}
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == [
        "drafts-70.json",
        "drafts-71.json",
        "standings-7.json",
        "tournament.json",
    ]
    assert ids_under({"a": [{"matches": [{"id": 1}, {"id": 1}, {"x": 2}]}]}, "matches") == [1]


def test_aspig_tournaments_weigh_half_whatever_their_title():
    assert tournament_kind("Aspig Fast Cup", "", False, "aspig-1") == "aspig"
    assert weight("Aspig Fast Cup", "", False, "aspig-1") == 0.5
    assert tournament_kind("Abyss Fast Cup", "", False, "abc") == "fast"


def test_weights_saved_before_the_aspig_class_get_its_default(client, session):  # noqa: F811
    act_as(session, Role.admin)
    # Stored as they were before "aspig" existed
    site_settings.use_defaults()
    site_settings._current = site_settings.Values({"elo_weights": {"fast": 0.25, "other": 0.4}})
    assert weight("x", "", False, "aspig-2") == 0.5
    assert site_settings.current().elo_weights["fast"] == 0.25
    r = client.put(f"{API}/settings/elo_weights", json={"value": {"aspig": 0.3}})
    assert r.status_code == 200
    assert weight("x", "", False, "aspig-2") == 0.3


class FakeClient:
    def __init__(self, outcome: Exception | None):
        self.outcome = outcome

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def refresh(self):
        if self.outcome:
            raise self.outcome


def test_a_lapsed_sign_in_is_told_once(tmp_path, monkeypatch):
    from app.services import sync as sync_service

    monkeypatch.setattr(sync_service, "STATE_FILE", tmp_path / "state.json")
    told: list[str] = []
    dead = lambda: FakeClient(AspigAuthError("401"))  # noqa: E731
    alive = lambda: FakeClient(None)  # noqa: E731

    assert sync_service.keep_aspig_signed_in(alive, told.append) is None
    assert sync_service.keep_aspig_signed_in(dead, told.append) == "401"
    assert sync_service.keep_aspig_signed_in(dead, told.append) == "401"
    assert len(told) == 1 and "aspig-login" in told[0]
    # aspig.gg down is not a lapsed sign-in: nobody is told
    down = lambda: FakeClient(httpx.ConnectError("down"))  # noqa: E731
    sync_service.write_state(aspig_told_dead=False)
    assert sync_service.keep_aspig_signed_in(down, told.append) == "down"
    assert len(told) == 1
    # Signed in again, then lapsed again: told again
    sync_service.keep_aspig_signed_in(dead, told.append)
    sync_service.keep_aspig_signed_in(alive, told.append)
    sync_service.keep_aspig_signed_in(dead, told.append)
    assert len(told) == 3


def test_telling_fails_is_tried_again_next_sync(tmp_path, monkeypatch):
    from app.services import sync as sync_service

    monkeypatch.setattr(sync_service, "STATE_FILE", tmp_path / "state.json")
    dead = lambda: FakeClient(AspigAuthError("401"))  # noqa: E731

    def broken(text):
        raise RuntimeError("no Telegram login")

    sync_service.keep_aspig_signed_in(dead, broken)
    told: list[str] = []
    sync_service.keep_aspig_signed_in(dead, told.append)
    assert len(told) == 1


def test_aspig_server_errors_on_refresh_are_not_a_lapsed_sign_in(tmp_path):
    path = tmp_path / "cookies.json"
    path.write_text(json.dumps({"access": "old", "refresh": "r1"}))
    transport = httpx.MockTransport(lambda request: httpx.Response(502))
    with AspigClient(path, transport=transport) as api, pytest.raises(httpx.HTTPStatusError):
        api.refresh()
