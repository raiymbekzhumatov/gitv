"""The draft site's newer tournaments, with their bracket on the site itself (services/competitions.py)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import select

from app.models import ChallongeBracket, LiveMatch, Match, MatchDraft, TournamentInfo, TournamentPlayer
from app.services import competitions
from app.services import sync as sync_service
from app.services.challonge import bracket_from_store, places
from app.services.match_views import live_matches
from app.services.stats import snapshot, tournament_bracket, tournament_groups, tournament_table

from .test_sync import site  # noqa: F401 - the site as the sync tests see it

CID = "c06e5b27-5f23-4647-b658-2fe81aa1e4a6"
A, B, C, D = (f"{n:024x}" for n in range(1, 5))
NAMES = {A: "alpha", B: "beta", C: "gamma", D: "delta"}


def opponent(pid, result=None, **more):
    return {"id": pid, "name": NAMES.get(pid), "score": 0, "result": result, **more} if pid else None


def match(mid, number, group, round_, a, b, winner=None, **more):
    sides = [opponent(p, None if winner is None else "win" if p == winner else "loss") for p in (a, b)]
    return {
        "id": mid,
        "displayNumber": number,
        "groupId": group,
        "roundId": round_,
        "status": "Completed" if winner else "Ready",
        "opponent1": sides[0],
        "opponent2": sides[1],
        **more,
    }


def numbered(prefix, count):
    return [{"id": f"{prefix}{n}", "number": n} for n in range(1, count + 1)]


def bracket(final_winner=A, status="Completed"):
    """A group of four, whose first two meet again in a double elimination of all four."""
    groups = {
        "number": 1,
        "name": "Groups",
        "type": "round_robin",
        "status": "Completed",
        "groups": numbered("g", 1),
        "rounds": numbered("r", 3),
        "matches": [match("gm1", 1, "g1", "r1", A, B, B), match("gm2", 2, "g1", "r1", C, D, C)],
    }
    rounds = [{"id": "u1", "number": 1}, {"id": "u2", "number": 2}, {"id": "l1", "number": 1}]
    rounds += [{"id": "l2", "number": 2}, {"id": "f1", "number": 1}]
    playoff = {
        "number": 2,
        "name": "Playoff",
        "type": "double_elimination",
        "status": "Completed" if final_winner else "Running",
        "groups": numbered("p", 3),
        "rounds": rounds,
        "matches": [
            match("m1", 1, "p1", "u1", A, D, A),
            match("m2", 2, "p1", "u1", B, C, B),
            match("m3", 3, "p1", "u2", A, B, A),
            match("m4", 4, "p2", "l1", D, C, C),
            match("m5", 5, "p2", "l2", B, C, B),
            match("m6", 6, "p3", "f1", A, B, final_winner),
        ],
    }
    return {
        "id": CID,
        "name": "Winter Cup",
        "status": status,
        "participants": [{"id": p, "name": n, "discordName": f"{n}_discord"} for p, n in NAMES.items()],
        "stages": [playoff, groups],  # in any order
    }


def played(set_id, bracket_match, a, b, times=(100, 90), statuses=("FINISHED",), hours=0):
    created = datetime.now(UTC) - timedelta(days=1) + timedelta(hours=hours)
    return {
        "_id": set_id,
        "bracketMatchId": bracket_match,
        "users": [a, b],
        "system": {},
        "createdAt": created.isoformat().replace("+00:00", "Z"),
        "drafts": [
            {
                "_id": f"{set_id}-d{n}",
                "status": s,
                "players": [{"fullName": NAMES[p], "clearTime": t} for p, t in zip((a, b), times, strict=True)],
            }
            for n, s in enumerate(statuses, 1)
        ],
    }


def listed(status="Draft", start=timedelta(days=-1), **more):
    begins = (datetime.now(UTC) + start).isoformat().replace("+00:00", "Z")
    return {
        "id": CID,
        "name": "Winter Cup",
        "status": status,
        "start": "2026-01-01T00:00:00.000Z",
        "end": "2026-02-01T00:00:00.000Z",
        "prize": 150000,
        "prizeCurrency": "RUB",
        "bannerUrl": "banner.webp",
        "draftSystemTitle": "Abyss Cup",
        "organizers": [{"id": "org-1", "name": "Darte"}],
        "links": [{"url": "https://t.me/abysscup"}, {"url": "https://challonge.com/winter"}],
        "phases": [
            {"type": "Registration", "start": "2026-01-01T00:00:00.000Z"},
            {"type": "Competition", "start": begins},
        ],
        **more,
    }


class TestReading:
    def test_ids_tell_a_competition(self):
        assert competitions.is_competition(CID)
        assert not competitions.is_competition("6b2668c20443b086b44b9c43")
        assert not competitions.is_competition("challonge-afc-fast-5")

    def test_runs_from_the_competition_phase_not_from_registration(self):
        assert competitions.is_running(listed())
        assert not competitions.is_running(listed(start=timedelta(days=3)))
        assert not competitions.is_running(listed(status="Completed"))
        assert not competitions.is_running(listed(status="Cancelled"))

    def test_runs_once_the_phase_is_opened_ahead_of_its_date(self):
        ahead = timedelta(hours=4)
        assert competitions.is_running(listed(status="In Progress", start=ahead, activePhase="Competition"))
        assert not competitions.is_running(listed(status="In Progress", start=ahead, activePhase="Selection"))
        assert not competitions.is_running(listed(status="Completed", activePhase="Competition"))

    def test_shaped_like_an_older_tournament(self):
        t = competitions.as_site_tournament(listed())
        assert (t["_id"], t["title"], t["isFinished"], t["currency"]) == (CID, "Winter Cup", False, "₽")
        assert (t["createdBy"], t["_organizer"], t["finishedAt"]) == ("org-1", "Darte", None)
        assert t["links"] == [{"url": "https://t.me/abysscup"}]  # its bracket is the site's, not Challonge's

    def test_places_of_a_double_elimination_after_groups(self):
        b = bracket_from_store(competitions.read_competition(bracket(), []).store)
        assert (b.type, b.state, b.own, b.final_decided) == ("double elimination", "complete", True, True)
        assert sorted({m.round for m in b.matches}) == [-2, -1, 1, 2, 3]
        assert places(b) == {"alpha": (1, 1), "beta": (2, 2), "gamma": (3, 3), "delta": (4, 4)}
        assert len(b.group_matches) == 2

    def test_a_running_one_has_no_champion_until_its_final(self):
        b = bracket_from_store(competitions.read_competition(bracket(None, "Running"), []).store)
        assert not b.final_decided and places(b) == {}

    def test_groups_alone_are_no_bracket(self):
        raw = bracket(status="Running")
        raw["stages"] = raw["stages"][1:]
        b = bracket_from_store(competitions.read_competition(raw, []).store)
        assert b.type == "round robin" and not b.final_decided and len(b.group_matches) == 2

    def test_a_third_place_match_of_a_single_elimination(self):
        raw = bracket()
        raw["stages"] = [
            {
                "number": 1,
                "type": "single_elimination",
                "groups": numbered("g", 2),
                "rounds": numbered("r", 2) + [{"id": "t1", "number": 1}],
                "matches": [
                    match("m1", 1, "g1", "r1", A, D, A),
                    match("m2", 2, "g1", "r1", B, C, B),
                    match("m3", 3, "g1", "r2", A, B, A),
                    match("m4", 4, "g2", "t1", C, D, D),
                ],
            }
        ]
        b = bracket_from_store(competitions.read_competition(raw, []).store)
        assert places(b) == {"alpha": (1, 1), "beta": (2, 2), "delta": (3, 3), "gamma": (4, 4)}

    def test_group_tables_as_the_site_ranks_them(self):
        raw = bracket()
        rows = [(B, 1, 0, 3, 1, True), (A, 0, 1, 0, 2, False)]
        keys = ("id", "wins", "losses", "points", "rank", "qualified")
        raw["stages"][1]["standings"] = [{**dict(zip(keys, r, strict=True)), "groupId": "g1"} for r in reversed(rows)]
        (stage,) = competitions.read_competition(raw, []).store["group_tables"]
        assert (stage["stage"], stage["finished"]) == ("Groups", True)
        found = [(r["name"], r["points"], r["qualified"]) for r in stage["groups"][0]["rows"]]
        assert found == [("beta", 3, True), ("alpha", 0, False)]

    def test_group_tables_are_counted_when_the_site_has_no_standings(self):
        (stage,) = competitions.read_competition(bracket(), []).store["group_tables"]
        rows = stage["groups"][0]["rows"]
        assert [(r["name"], r["wins"], r["losses"], r["points"]) for r in rows] == [
            ("beta", 1, 0, None),
            ("gamma", 1, 0, None),
            ("alpha", 0, 1, None),
            ("delta", 0, 1, None),
        ]

    def test_groups_not_drawn_yet_have_no_tables(self):
        raw = bracket()
        raw["stages"][1]["matches"] = []
        assert competitions.read_competition(raw, []).store["group_tables"] == []

    def test_a_bye_and_an_undrawn_slot(self):
        raw = bracket(None, "Running")
        raw["stages"][0]["matches"][0] = match("m1", 1, "p1", "u1", A, None, A)
        raw["stages"][0]["matches"][1]["opponent2"] = {"id": None, "position": 4}
        b = bracket_from_store(competitions.read_competition(raw, []).store)
        first = next(m for m in b.matches if m.round == 1)
        assert (first.winner, first.loser) == ("alpha", None)

    def test_two_players_of_one_name_stay_apart(self):
        raw = bracket()
        raw["participants"][1]["name"] = "alpha"
        ids = competitions.read_competition(raw, []).store["player_ids"]
        assert sorted(ids.values()) == [A, B, C, D]

    def test_times_stand_in_for_a_score_nobody_entered(self):
        raw = bracket()
        final = raw["stages"][0]["matches"][-1]
        final["opponent1"]["time"], final["opponent2"]["time"] = 375, 605
        store = competitions.read_competition(raw, []).store
        assert store["matches_by_round"]["3"][0]["scores"] == [375, 605]
        assert store["matches_by_round"]["1"][0]["scores"] == []

    def test_drafts_of_a_match_no_longer_on_the_bracket_are_left_out(self):
        found = competitions.read_competition(bracket(), [played("s1", "m1", A, D), played("s2", "gone", A, D)])
        assert [m["_id"] for m in found.matches] == ["s1"]

    def test_a_decided_match_keeps_only_its_finished_games(self):
        sets = [
            played("s1", "m1", A, D, statuses=("FINISHED", "NOT_STARTED")),
            played("s2", "m2", B, C, statuses=("NOT_STARTED",)),
        ]
        found = competitions.read_competition(bracket(), sets)
        assert [(m["_id"], len(m["drafts"])) for m in found.matches] == [("s1", 1)]

    def test_an_unexpected_answer_is_a_value_error(self, monkeypatch):
        monkeypatch.setattr(competitions, "_get", lambda client, path, **kw: {"stages": [{"matches": [{}]}]})
        with pytest.raises(ValueError):
            competitions.fetch_competition(None, CID)


@pytest.fixture
def new_site(site, monkeypatch):  # noqa: F811
    """The site with one competition: what its bracket and drafts answer now."""
    now = {"bracket": bracket(None, "Running"), "sets": [], "list": [listed()]}
    monkeypatch.setattr(
        sync_service,
        "fetch_competition",
        lambda client, cid: competitions.read_competition(now["bracket"], now["sets"]),
    )
    monkeypatch.setattr(competitions, "fetch_competitions", lambda client: now["list"])
    monkeypatch.setattr(sync_service, "site_tournaments", lambda client, finished: [])
    site["running"][:] = [competitions.as_site_tournament(listed())]
    return now


class TestSync:
    def test_the_live_poll_brings_matches_and_bracket(self, session, new_site):
        new_site["sets"] = [played("s1", "gm1", A, B), played("s6", "m6", A, B, statuses=("DRAFT",))]
        result = sync_service.poll_live(session)
        assert result.errors == [] and result.matches_saved == 1
        info = session.get(TournamentInfo, CID)
        assert (info.organizer_name, info.challonge_url, info.is_finished) == ("Darte", None, False)
        assert session.get(ChallongeBracket, CID).tournament_type == "double elimination"
        assert session.get(TournamentPlayer, (CID, A)).discord_name == "alpha_discord"
        assert [m.id for m in session.exec(select(LiveMatch))] == ["s6"]

    def test_a_match_first_seen_under_way_shows_by_its_last_move(self, session, new_site, monkeypatch):
        """Matches are set up with the bracket, a day before here: one being played isn't taken for abandoned, one
        whose draft stopped hours ago is."""
        new_site["sets"] = [
            played("s1", "gm1", A, B, statuses=("TEAMS", "NOT_STARTED")),
            played("s2", "gm2", C, D, statuses=("TEAMS", "NOT_STARTED")),
        ]
        new_site["bracket"]["stages"][1]["matches"] = [
            match("gm1", 1, "g1", "r1", A, B),
            match("gm2", 2, "g1", "r1", C, D),
        ]
        now = datetime.now(UTC)
        moves = {"s1-d1": now - timedelta(minutes=5), "s2-d1": now - timedelta(hours=5)}
        monkeypatch.setattr(sync_service, "fetch_match", lambda client, mid: {f"{mid}-d1": "k", f"{mid}-d2": "k"})
        monkeypatch.setattr(
            sync_service,
            "fetch_init",
            lambda draft_id, key: {
                "players": [],
                "details": {"startedAt": (now - timedelta(hours=6)).isoformat()},
                "actions": [{"at": moves[draft_id].isoformat()}],
            },
        )
        for _ in range(2):  # the next poll, with nothing new, keeps it
            sync_service.poll_live(session)
            assert [(m.id, m.started) for m in live_matches(session, CID)] == [("s1", True)]

    def test_an_unchanged_bracket_leaves_its_row_alone(self, session, new_site):
        new_site["sets"] = [played("s1", "gm1", A, B)]
        sync_service.poll_live(session)
        before = session.get(ChallongeBracket, CID).fetched_at
        sync_service.poll_live(session)
        assert session.get(ChallongeBracket, CID).fetched_at == before

    def test_the_hourly_sync_finishes_it(self, session, new_site):
        new_site["sets"] = [played("s1", "gm1", A, B)]
        sync_service.poll_live(session)
        new_site["bracket"], new_site["list"] = bracket(), [listed(status="Completed")]
        new_site["sets"].append(played("s6", "m6", A, B, hours=1))
        result = sync_service.sync(session)
        assert result.errors == [] and result.imported == ["Winter Cup"]
        assert {m.id for m in session.exec(select(Match))} == {"s1", "s6"}
        assert json.loads(session.get(ChallongeBracket, CID).raw)["tournament"]["state"] == "complete"

    def test_the_older_tournaments_are_synced_when_the_new_list_fails(self, session, site, monkeypatch):  # noqa: F811
        def down(client):
            raise ValueError("changed again")

        monkeypatch.setattr(sync_service, "site_tournaments", lambda client, finished: [{"_id": "live1", "title": "x"}])
        monkeypatch.setattr(competitions, "fetch_competitions", down)
        site["live1"] = [
            {**played("s1", "", A, B), "tournament": {"_id": "live1", "title": "x"}},
        ]
        result = sync_service.sync(session)
        assert result.imported == ["x"] and result.errors == ["competitions: changed again"]


class TestStatistics:
    @pytest.fixture
    def snap(self, session, new_site):
        # alpha and beta meet three times, twice in drafts: the bracket's own matches tell their results apart
        new_site["bracket"], new_site["list"] = bracket(), [listed(status="Completed")]
        new_site["sets"] = [
            played("s1", "gm1", A, B),
            played("s6", "m6", A, B, times=(100, 50), hours=2),  # the bracket's winner stands over the times
            played("s2", "m2", B, C, hours=1),
        ]
        sync_service.sync(session)
        session.add(TournamentInfo(tournament_id=CID, is_finished=True))
        session.commit()
        assert session.exec(select(MatchDraft)).all()
        return snapshot(session)

    def test_each_match_has_its_own_winner(self, snap):
        assert snap.outcomes["s1"].winner == B and snap.outcomes["s6"].winner == A and snap.outcomes["s2"].winner == B

    def test_matches_without_drafts_count_once(self, snap):
        extra = [m for m in snap.challonge_matches.values() if m.tournament_id == CID]
        assert len(extra) == 5  # eight on the bracket, three of them played in drafts

    def test_table_and_bracket(self, snap):
        table = tournament_table(snap, CID)
        assert [(r["player"]["name"], r["place"]) for r in table] == [
            ("alpha", (1, 1)),
            ("beta", (2, 2)),
            ("gamma", (3, 3)),
            ("delta", (4, 4)),  # never played a draft here
        ]
        assert [r["round"] for r in tournament_bracket(snap, CID)] == [1, 2, 3, -1, -2]

    def test_group_tables_link_the_players_known_here(self, snap):
        (stage,) = tournament_groups(snap, CID)
        players = {r["player"]["name"]: r["player"]["id"] for r in stage["groups"][0]["rows"]}
        assert players == {"alpha": A, "beta": B, "gamma": C, "delta": None}
        assert tournament_groups(snap, "another") == []
