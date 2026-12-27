import json
from datetime import UTC, datetime

import pytest

from app.models import ChallongeAlias, ChallongeBracket, TournamentPlayer
from app.services.challonge import (
    ChallongeResult,
    bracket_from_store,
    challonge_link,
    match_names,
    match_winner,
    module_url,
    normalize,
    parse_store,
    places,
    result_for,
    site_match_winners,
    stored_results,
)

from .challonge_data import SE8, m, page, store


class TestModuleUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://challonge.com/hoth_fast_16",
            "https://challonge.com/ru/hoth_fast_16",
            "http://challonge.com/hoth_fast_16/",
            "https://challonge.com/hoth_fast_16/module",
            "https://challonge.com/en-US/hoth_fast_16",
        ],
    )
    def test_bracket_links(self, url):
        assert module_url(url) == "https://challonge.com/hoth_fast_16/module"

    def test_community_subdomain(self):
        assert module_url("https://abyss.challonge.com/cup1") == "https://abyss.challonge.com/cup1/module"

    @pytest.mark.parametrize(
        "url",
        [
            "https://challonge.com/",
            "https://challonge.com/users/someone/tournaments",
            "https://notchallonge.com/x",
            "https://docs.google.com/document/d/1",
            "garbage",
        ],
    )
    def test_not_brackets(self, url):
        assert module_url(url) is None

    def test_first_challonge_link_wins(self):
        links = [
            {"url": "https://discord.gg/x"},
            {"url": "https://challonge.com/ru/abyss_new_gen_5"},
            {"url": "https://challonge.com/other"},
        ]
        assert challonge_link(links) == "https://challonge.com/ru/abyss_new_gen_5"
        assert challonge_link([{"url": "https://t.me/x"}]) is None
        assert challonge_link(None) is None


def test_parse_store():
    s = store(SE8)
    assert parse_store(page(s)) == s
    with pytest.raises(ValueError):
        parse_store("<html>Just a moment...</html>")  # the bot check page


class TestFinalDecided:
    def test_final_without_a_winner(self):
        undecided = [*SE8[:-1], m(3, "A", "B")]
        assert not bracket_from_store(store(undecided, state="underway")).final_decided

    def test_final_with_a_winner(self):
        assert bracket_from_store(store(SE8, state="underway")).final_decided

    def test_finalized_bracket(self):
        assert bracket_from_store(store([], state="complete")).final_decided


class TestPlaces:
    def test_single_elimination_without_third_place_match(self):
        p = places(bracket_from_store(store(SE8)))
        assert p["A"] == (1, 1) and p["B"] == (2, 2)
        assert p["C"] == p["D"] == (3, 4)
        assert {p[n] for n in "EFGH"} == {(5, 8)}

    def test_bracket_waiting_to_be_finalized(self):
        assert places(bracket_from_store(store(SE8, state="awaiting_review")))["A"] == (1, 1)
        assert places(bracket_from_store(store(SE8, state="underway"))) == {}

    def test_third_place_match(self):
        third = m(3, "C", "D", "D")
        p = places(bracket_from_store(store(SE8, third=third)))
        assert p["D"] == (3, 3) and p["C"] == (4, 4)
        assert p["E"] == (5, 8)

    def test_byes_count_only_who_played(self):
        # 5 players: E has a bye-less first round against D, the rest start in round 2.
        matches = [m(1, "D", "E", "D"), m(2, "A", "D", "A"), m(2, "B", "C", "B"), m(3, "A", "B", "B")]
        p = places(bracket_from_store(store(matches)))
        assert p == {"B": (1, 1), "A": (2, 2), "D": (3, 4), "C": (3, 4), "E": (5, 5)}

    def test_double_elimination(self):
        matches = [
            m(1, "A", "B", "A"),
            m(1, "C", "D", "C"),
            m(2, "A", "C", "A"),  # winners' bracket
            m(-1, "B", "D", "B"),
            m(-2, "C", "B", "C"),  # losers' bracket
            m(3, "A", "C", "C"),
            m(4, "A", "C", "A"),  # grand final and its reset
        ]
        p = places(bracket_from_store(store(matches, type_="double elimination")))
        assert p == {"A": (1, 1), "C": (2, 2), "B": (3, 3), "D": (4, 4)}

    def test_unfinished_bracket_has_no_places(self):
        assert places(bracket_from_store(store(SE8, state="underway"))) == {}

    def test_round_robin_has_no_places(self):
        assert places(bracket_from_store(store(SE8, type_="round robin"))) == {}


class TestNames:
    def test_normalize(self):
        assert normalize("Divizor_") == normalize("divizor") == normalize(" DIVI zor ")
        assert normalize("koshmar.3") == "koshmar3"

    def test_matching(self):
        found, missing = match_names(
            ["Rer", "KOSHMAR", "темный67 (oujikun)", "nobody"],
            {"1": {"rer"}, "2": {"koshmar", "koshmar.3"}, "3": {"oujikun"}},
        )
        assert found == {"Rer": "1", "KOSHMAR": "2", "темный67 (oujikun)": "3"}
        assert missing == ["nobody"]

    def test_a_name_two_players_share_is_not_guessed(self):
        found, missing = match_names(["Soul"], {"1": {"soul"}, "2": {"Soul"}})
        assert found == {} and missing == ["Soul"]


class TestResults:
    candidates = {pid: {name} for pid, name in zip("12345678", "ABCDEFGH", strict=True)}

    def test_places_and_winners_by_player_id(self):
        r = result_for(bracket_from_store(store(SE8)), self.candidates)
        assert r.places["1"] == (1, 1) and r.places["2"] == (2, 2)
        assert r.winners[frozenset(("1", "2"))] == ["1"]
        assert r.unmatched == []

    def test_fallback_to_everyone(self):
        r = result_for(bracket_from_store(store(SE8)), {"1": {"A"}}, everyone=self.candidates)
        assert r.places["8"] == (5, 8)

    def test_a_name_is_found_by_whom_it_played(self):
        """B vs malin in the bracket; on the site B met player 7 (meylin), whom no bracket name is matched to."""
        bracket = bracket_from_store(store([*SE8[:1], m(1, "B", "malin", "B"), *SE8[2:]]))
        candidates = {**self.candidates, "7": {"meylin"}}
        opponents = {"2": {"7", "3", "1"}, "7": {"2"}}
        r = result_for(bracket, candidates, opponents=opponents)
        assert r.ids["malin"] == "7" and r.unmatched == []
        # Without the site's matches it stays unmatched
        assert "malin" in result_for(bracket, candidates).unmatched

    def test_of_several_opponents_the_name_that_looks_like_it(self):
        bracket = bracket_from_store(store([m(1, "A", "malin", "A")]))
        candidates = {"1": {"A"}, "7": {"Zzz"}, "8": {"meylin"}}
        assert result_for(bracket, candidates, opponents={"1": {"7", "8"}}).ids["malin"] == "8"
        candidates["7"] = {"mailn"}  # both look like it: unclear
        assert result_for(bracket, candidates, opponents={"1": {"7", "8"}}).unmatched == ["malin"]

    def test_match_winner(self):
        r = ChallongeResult(winners={frozenset(("a", "b")): ["a"], frozenset(("a", "c")): ["a", "c"]})
        assert match_winner(r, "b", "a") == "a"
        assert match_winner(r, "a", "x") is None
        # Met twice on the site, once on Challonge: no telling which match that was, even if one won it.
        assert match_winner(r, "a", "b", 0, 2) is None and match_winner(r, "a", "b", 1, 2) is None
        # Two meetings with different winners: paired in order, only when the counts agree.
        assert match_winner(r, "a", "c", 0, 2) == "a"
        assert match_winner(r, "a", "c", 1, 2) == "c"
        assert match_winner(r, "a", "c", 0, 1) is None
        assert match_winner(None, "a", "b") is None

    def test_site_matches_get_challonge_winners(self):
        results = {"t1": ChallongeResult(winners={frozenset(("a", "b")): ["b"]})}
        t = datetime(2026, 1, 1)
        matches = {"m1": ("t1", t, "a", "b"), "m2": ("t2", t, "a", "b"), "m3": ("t1", t, "a", "c")}
        assert site_match_winners(results, matches) == {"m1": "b"}


def test_stored_results_use_discord_names_and_aliases(session):
    session.add(ChallongeBracket(tournament_id="t1", url="u", raw=json.dumps(store(SE8)), fetched_at=datetime.now(UTC)))
    session.add(TournamentPlayer(tournament_id="t1", user_id="u2", discord_name="B"))
    session.add(ChallongeAlias(name=normalize("C"), user_id="u3", created_at=datetime.now(UTC)))
    session.commit()
    results = stored_results(session, {"t1": {"u1": {"a"}, "u2": {"bee"}, "u3": {"sea"}}})
    r = results["t1"]
    assert r.places["u1"] == (1, 1) and r.places["u2"] == (2, 2) and r.places["u3"] == (3, 4)
    assert sorted(r.unmatched) == ["D", "E", "F", "G", "H"]


def test_fetching_the_same_bracket_again_keeps_its_date(session, monkeypatch):
    import httpx

    from app.models import Tournament, TournamentInfo
    from app.services import challonge

    session.add(Tournament(id="t", title="Abyss Fast Soup 1"))
    session.add(TournamentInfo(tournament_id="t", challonge_url="https://challonge.com/soup1", is_finished=True))
    session.add(TournamentPlayer(tournament_id="t", user_id="a", full_name="a"))
    session.add(
        ChallongeBracket(
            tournament_id="t",
            url="https://challonge.com/soup1",
            raw='{"tournament": {"state": "underway"}}',
            fetched_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    session.commit()
    store = {"tournament": {"state": "underway"}}
    monkeypatch.setattr(challonge.settings, "challonge_api_key", "k")
    monkeypatch.setattr(challonge, "store_from_api", lambda answer: store)
    real = httpx.Client
    monkeypatch.setattr(
        challonge.httpx,
        "Client",
        lambda **kw: real(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))),
    )

    challonge.fetch_challonge(session, running={"t"})
    assert session.get(ChallongeBracket, "t").fetched_at.replace(tzinfo=UTC) == datetime(2026, 1, 1, tzinfo=UTC)

    store = {"tournament": {"state": "complete"}}
    challonge.fetch_challonge(session, running={"t"})  # asked an hour ago at most: not again
    assert session.get(ChallongeBracket, "t").state is None
    challonge.USAGE_FILE.unlink()  # an hour later
    challonge._cache.clear()
    challonge.fetch_challonge(session, running={"t"})
    row = session.get(ChallongeBracket, "t")
    assert row.state == "complete" and row.fetched_at.replace(tzinfo=UTC) > datetime(2026, 1, 2, tzinfo=UTC)


def api_match(mid, round_, p1, p2, winner=None, scores="", **more):
    loser = (p2 if winner == p1 else p1) if winner else None
    m = {"id": mid, "round": round_, "player1_id": p1, "player2_id": p2, "winner_id": winner, "loser_id": loser}
    return {
        "match": {
            "identifier": chr(64 + mid),
            "state": "complete" if winner else "open",
            "scores_csv": scores,
            "player1_prereq_match_id": None,
            "player2_prereq_match_id": None,
            "group_id": None,
            **m,
            **more,
        }
    }


def api_answer(matches, type_="single elimination", participants=None):
    people = participants or [
        {"participant": {"id": i, "display_name": n, "group_player_ids": []}}
        for i, n in ((1, "A"), (2, "B"), (3, "C"), (4, "D"))
    ]
    return {
        "tournament": {
            "id": 77,
            "name": "Cup",
            "state": "complete",
            "tournament_type": type_,
            "participants": people,
            "matches": matches,
        }
    }


def test_api_answer_reads_as_the_embed_store():
    from app.services.challonge import bracket_from_store, store_from_api

    answer = api_answer(
        [
            api_match(1, 1, 1, 4, 1, "2-0"),
            api_match(2, 1, 2, 3, 2, "2-1"),
            api_match(3, 2, 1, 2, 1, "3-1,1-3,3-0", player1_prereq_match_id=1, player2_prereq_match_id=2),
            api_match(4, 2, 4, 3, 3, "0-2", player1_is_prereq_match_loser=True, player2_is_prereq_match_loser=True),
        ]
    )
    store = store_from_api(answer)
    assert store["tournament"]["id"] == 77 and store["tournament"]["state"] == "complete"
    final = store["matches_by_round"]["2"][0]
    assert final["player1_prereq_identifier"] == "A" and final["scores"] == [2, 1]
    bracket = bracket_from_store(store)
    assert [m.id for m in bracket.matches] == [1, 2, 3]
    assert bracket.third_place.winner == "C" and bracket.third_place.loser == "D"
    assert places(bracket) == {"A": (1, 1), "B": (2, 2), "C": (3, 3), "D": (4, 4)}


def test_api_answer_groups_use_their_player_ids():
    from app.services.challonge import bracket_from_store, store_from_api

    people = [
        {"participant": {"id": 1, "name": "A", "group_player_ids": [11]}},
        {"participant": {"id": 2, "name": "B", "group_player_ids": [12]}},
    ]
    answer = api_answer(
        [api_match(1, 1, 11, 12, 12, "1-2", group_id=500), api_match(2, 1, 1, 2, 1, "2-0")], participants=people
    )
    bracket = bracket_from_store(store_from_api(answer))
    assert [(m.group, m.winner) for m in bracket.group_matches] == [("A", "B")]
    assert [(m.player1, m.player2, m.winner) for m in bracket.matches] == [("A", "B", "A")]


def test_api_id():
    from app.services.challonge import api_id

    assert api_id("https://challonge.com/ru/hoth_fast_18") == "hoth_fast_18"
    assert api_id("https://abyss.challonge.com/cup1") == "abyss-cup1"
    with pytest.raises(ValueError):
        api_id("https://challonge.com/ru/communities/abyss-new-gen")


def test_fetch_store_never_shows_the_key(monkeypatch):
    import httpx

    from app.services import challonge

    monkeypatch.setattr(challonge.settings, "challonge_api_key", None)
    with pytest.raises(ValueError, match="CHALLONGE_API_KEY"):
        challonge.fetch_store("https://challonge.com/x")
    monkeypatch.setattr(challonge.settings, "challonge_api_key", "secret-key")
    asked = []

    def answer(request):
        asked.append(request.url)
        return httpx.Response(401, json={"errors": ["bad key"]})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    with pytest.raises(ValueError) as e:
        challonge.fetch_store("https://challonge.com/ru/x", client)
    assert "secret-key" not in str(e.value) and "401" in str(e.value)
    assert asked[0].path == "/v1/tournaments/x.json" and asked[0].params["include_matches"] == "1"


def test_the_key_never_reaches_the_log(monkeypatch):
    import logging

    from app.services import challonge

    monkeypatch.setattr(challonge.settings, "challonge_api_key", "secret-key")
    record = logging.LogRecord("httpx", logging.INFO, "", 0, "GET %s", ("https://x/?api_key=secret-key",), None)
    challonge.HideKey().filter(record)
    assert record.getMessage() == "GET https://x/?api_key=***"


def test_api_use_is_counted_cached_and_capped(monkeypatch):
    import httpx

    from app.services import challonge

    monkeypatch.setattr(challonge.settings, "challonge_api_key", "k")
    asked = []

    def answer(request):
        asked.append(request.url.path)
        return httpx.Response(200, json=api_answer([api_match(1, 1, 1, 2, 1, "1-0")]))

    client = httpx.Client(transport=httpx.MockTransport(answer))
    challonge.fetch_store("https://challonge.com/a", client, live=True)
    challonge.fetch_store("https://challonge.com/a", client, live=True)  # the hour's copy
    assert len(asked) == 1 and challonge.asked_recently("https://challonge.com/a")
    challonge.fetch_store("https://challonge.com/a", client)  # a finished one is asked for again
    assert len(asked) == 2 and challonge.read_usage()["count"] == 2

    usage = challonge.read_usage()
    challonge.USAGE_FILE.write_text(json.dumps({**usage, "count": challonge.LIVE_BUDGET}))
    with pytest.raises(ValueError, match="budget"):
        challonge.fetch_store("https://challonge.com/b", client, live=True)
    challonge.fetch_store("https://challonge.com/b", client)  # the rest is for finished tournaments
    challonge.USAGE_FILE.write_text(json.dumps({**usage, "count": challonge.BUDGET}))
    with pytest.raises(ValueError, match="budget"):
        challonge.fetch_store("https://challonge.com/c", client)
    assert len(asked) == 3


def test_a_communitys_bracket_is_found_by_its_identifier(monkeypatch):
    import httpx

    from app.services import challonge

    monkeypatch.setattr(challonge.settings, "challonge_api_key", "k")
    monkeypatch.setattr(challonge, "COMMUNITIES", ("other", "cup"))
    asked = []

    def answer(request):
        asked.append(request.url.path.removeprefix("/v1/tournaments/").removesuffix(".json"))
        if asked[-1] in ("cup-soup", "plain"):
            return httpx.Response(200, json=api_answer([api_match(1, 1, 1, 2, 1, "1-0")]))
        return httpx.Response(500 if asked[-1] == "broken" else 404)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    assert challonge.fetch_store("https://challonge.com/ru/soup", client)["matches_by_round"]
    assert asked == ["soup", "other-soup", "cup-soup"]
    assert challonge.read_usage()["count"] == 3 and challonge.asked_recently("https://challonge.com/soup")
    asked.clear()
    challonge.fetch_store("https://challonge.com/soup", client)  # known by now: one request
    challonge.fetch_store("https://challonge.com/plain", client)  # found by its link: no community asked
    assert asked == ["cup-soup", "plain"]
    asked.clear()
    with pytest.raises(ValueError, match="404"):
        challonge.fetch_store("https://challonge.com/gone", client)
    with pytest.raises(ValueError, match="500"):  # only a 404 means another name is worth trying
        challonge.fetch_store("https://challonge.com/broken", client)
    with pytest.raises(ValueError, match="404"):  # a subdomain names its community already
        challonge.fetch_store("https://hoth.challonge.com/x", client)
    assert asked == ["gone", "other-gone", "cup-gone", "broken", "hoth-x"]

    usage = challonge.read_usage()
    challonge.USAGE_FILE.write_text(json.dumps({**usage, "count": challonge.BUDGET - 1}))
    asked.clear()
    with pytest.raises(ValueError, match="budget"):  # the names tried count too
        challonge.fetch_store("https://challonge.com/late", client)
    assert asked == ["late"]


def test_a_new_month_starts_the_count_again():
    from datetime import datetime

    from app.services import challonge

    challonge.USAGE_FILE.write_text(json.dumps({"month": "2026-11", "count": 480, "asked": {}}))
    assert challonge.read_usage(datetime(2026, 12, 1, tzinfo=UTC))["count"] == 0


def test_finished_brackets_are_asked_again_only_for_a_while(session, monkeypatch):
    from datetime import timedelta

    import httpx

    from app.models import Tournament, TournamentInfo
    from app.services import challonge

    monkeypatch.setattr(challonge.settings, "challonge_api_key", "k")
    now = datetime.now(UTC)
    for tid, ended, fetched in (("old", 30, 29), ("recent", 2, 1), ("taken_live", 30, 31)):
        session.add(Tournament(id=tid, title=tid))
        session.add(
            TournamentInfo(
                tournament_id=tid,
                challonge_url=f"https://challonge.com/{tid}",
                is_finished=True,
                finished_at=now - timedelta(days=ended),
            )
        )
        session.add(
            ChallongeBracket(
                tournament_id=tid,
                url=f"https://challonge.com/{tid}",
                state="underway",
                raw='{"tournament": {"state": "underway"}}',
                fetched_at=now - timedelta(days=fetched),
            )
        )
    session.add(TournamentPlayer(tournament_id="taken_live", user_id="a", full_name="a"))
    session.add(TournamentPlayer(tournament_id="recent", user_id="a", full_name="a"))
    session.commit()
    asked = []
    monkeypatch.setattr(
        challonge,
        "fetch_store",
        lambda url, client, live=False: asked.append(url) or {"tournament": {"state": "underway"}},
    )
    monkeypatch.setattr(challonge, "PAUSE", 0)
    real = httpx.Client
    monkeypatch.setattr(
        challonge.httpx,
        "Client",
        lambda **kw: real(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[]))),
    )
    challonge.fetch_challonge(session)
    assert sorted(asked) == ["https://challonge.com/recent", "https://challonge.com/taken_live"]
    asked.clear()
    challonge.fetch_challonge(session)  # taken_live now has today's date: only the recent one again
    assert asked == ["https://challonge.com/recent"]
