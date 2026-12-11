"""aspig.gg's tournaments stored like the site's: played matches with their drafts and times, forfeits as technical
wins, pending matches and byes left out, aspig's result where the times can't tell."""

import json

from sqlmodel import select

from app.models import (
    Agent,
    DraftAction,
    LiveMatchResult,
    Match,
    MatchPick,
    MatchPlayer,
    MatchWinner,
    Tournament,
    TournamentInfo,
)
from app.services.aspig_import import import_tournament, running_tournaments
from app.services.manual_results import Entry, set_game_result
from app.services.match_checks import technical_drafts
from app.services.stats import snapshot
from app.services.stats.elo import tournament_kind


def room(t: int, retries: list[int] | None = None) -> dict:
    retries = retries or []
    return {"time": t, "cleared": t < 600, "retries": retries, "total": t + sum(retries)}


def person(pid: int, name: str, discord: str) -> dict:
    return {"id": pid, "discordUsername": name.lower(), "discordId": discord, "user": {"discordGlobalName": name}}


ANNA, BORIS, CLARA, DAN = (
    person(1, "Anna", "d1"),
    person(2, "Boris", "d2"),
    person(3, "Clara", "d3"),
    person(4, "Dan", "d4"),
)


def match(mid: int, p1: dict, p2: dict | None, result: str | None, times: dict | None, status="validated") -> dict:
    return {
        "id": mid,
        "player1": p1,
        "player2": p2,
        "times": times,
        "result": result,
        "status": status,
        "submittedAt": "2026-12-02T18:00:00+01:00",
        "validatedAt": "2026-12-02T18:05:00+01:00",
    }


TOURNAMENT = {
    "id": 9,
    "name": "ADA 9",
    "status": "ongoing",
    "stages": [
        {
            "id": 1,
            "type": "swiss",
            "name": "Ronde suisse",
            "roundsCount": 3,
            "rounds": [
                {
                    "number": 1,
                    "finished": True,
                    "matches": [
                        # Boris faster in both games
                        match(
                            1,
                            ANNA,
                            BORIS,
                            "player2",
                            {
                                "player1": [[room(200), room(210), room(220)], [room(200), room(200), room(200)]],
                                "player2": [[room(100, [10]), room(110), room(120)], [room(100), room(100), room(100)]],
                            },
                        ),
                        match(2, CLARA, DAN, "forfeit1", None),
                        match(3, ANNA, None, "bye", None),
                        match(4, CLARA, ANNA, None, None, status="pending"),
                        # Dan's second game never got its times (0): aspig says Dan won all the same
                        match(
                            5,
                            DAN,
                            ANNA,
                            "player1",
                            {
                                "player1": [[room(100), room(100), room(100)], [room(0), room(0), room(0)]],
                                "player2": [[room(300), room(300), room(300)], [room(300), room(300), room(300)]],
                            },
                        ),
                        # Clara left a room uncleared (600) in game 1: a technical defeat there, by ADA's rule
                        match(
                            6,
                            BORIS,
                            CLARA,
                            "player1",
                            {
                                "player1": [[room(300), room(300), room(300)], [room(300), room(300), room(300)]],
                                "player2": [[room(100), room(600), room(100)], [room(250), room(250), room(250)]],
                            },
                        ),
                    ],
                }
            ],
        }
    ],
}


def drafts(mid: int) -> dict:
    if mid != 1:
        return {"matchId": mid, "games": [{"game": 1, "draft": None}, {"game": 2, "draft": None}]}
    draft = {
        "id": 500,
        "createdAt": "2026-12-02T17:00:00+01:00",
        # Boris is team 1 here, though player 2 of the match
        "players": [
            {
                "username": "BorisTheBlade",
                "discordId": "d2",
                "team": 1,
                "box": {"characters": [{"name": "Furina", "constellation": 2, "lvl": None, "element": "Hydro"}]},
            },
            {"username": "Anna", "discordId": "d1", "team": 2, "box": {"characters": []}},
        ],
        "jokerBansTeam2": [{"name": "Furina", "element": "Hydro"}],
        "picksTeam1": [
            {"name": "Furina", "p1Constellation": 2, "p2Constellation": 0, "element": "Hydro"},
            {"name": "Voyageur", "p1Constellation": 6, "p2Constellation": 6, "element": "Anemo"},
            {"name": "Mitya", "p1Constellation": 0, "p2Constellation": None, "element": "Electro"},
        ],
        "picksTeam2": [{"name": "Scaramouche", "p1Constellation": None, "p2Constellation": 1, "element": "Anemo"}],
        "sequence": [
            {"order": 2, "team": 2, "action": "pick", "name": "Scaramouche", "element": "Anemo"},
            {"order": 1, "team": 1, "action": "ban", "name": "Furina", "element": "Hydro"},
        ],
    }
    return {"matchId": 1, "games": [{"game": 1, "draft": draft}, {"game": 2, "draft": None}]}


def seed(session):
    session.add(Agent(id="furina", name_en="Furina"))
    session.add(Agent(id="wanderer", name_en="Wanderer"))
    session.add(Agent(id="amc", name_en="AMC", attribute=11))
    session.commit()


def test_matches_are_stored_like_the_sites(session):
    seed(session)
    result = import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    assert result.tournaments == ["aspig-9-1"]
    assert (result.matches, result.forfeits, result.skipped) == (3, 1, 2)
    assert result.unknown_characters == {"Mitya"}
    assert session.get(Tournament, "aspig-9-1").title == "ADA 9: Swiss"  # as aspig writes it
    info = session.get(TournamentInfo, "aspig-9-1")
    assert (info.organizer_name, info.is_finished, info.image) == ("Aspig", False, "/banners/aspig.png")
    # Shown among the running tournaments, as titled
    running = running_tournaments(session)
    assert [(t["_id"], t["title"], t["image"]) for t in running] == [
        ("aspig-9-1", "ADA 9: Swiss", "/banners/aspig.png")
    ]
    assert tournament_kind("ADA 9: Swiss", "Aspig", False, "aspig-9-1") == "aspig"

    players = session.exec(select(MatchPlayer).where(MatchPlayer.match_id == "aspig-9-1")).all()
    g1 = {p.slot: p for p in players if p.draft_id == "aspig-d500"}
    # Slots follow the match (Anna player 1); one name per person, whatever the draft calls them
    assert (g1[0].full_name, g1[1].full_name) == ("Anna", "Boris")
    assert {p.full_name for p in players if p.slot == 1} == {"Boris"}
    assert (g1[1].clear_time, g1[1].restarts, g1[0].prebans) == (340, 1, 1)
    picks = session.exec(select(MatchPick).where(MatchPick.player_id == g1[1].id).order_by(MatchPick.position))
    assert [(p.agent_id, p.agent_mindscape) for p in picks] == [("furina", 2), ("amc", 6)]
    actions = session.exec(select(DraftAction).where(DraftAction.draft_id == "aspig-d500").order_by(DraftAction.seq))
    assert [(a.type, a.slot, a.agent_id) for a in actions] == [
        ("PREBAN", 0, "furina"),
        ("BAN", 1, "furina"),
        ("PICK", 0, "wanderer"),
    ]

    forfeit = session.get(LiveMatchResult, "aspig-9-2")
    assert (forfeit.winner_id, forfeit.set_by) == ("?Dan", "aspig.gg")
    assert session.get(Match, "aspig-9-3") is None and session.get(Match, "aspig-9-4") is None

    snap = snapshot(session, fresh=True)
    assert snap.outcomes["aspig-9-1"].winner == "Boris"
    # Dan, not tied to a player, is one person in his forfeit win and his played match
    assert "?Dan" not in snap.players and "Dan" in snap.players
    assert snap.players["Dan"].matches.keys() >= {"aspig-9-5"}
    assert len(snap.players["Dan"].matches) == 2
    # The times can't tell (a game without them): aspig's result decides
    assert session.get(MatchWinner, "aspig-9-5").player_id == "Dan"
    assert snap.outcomes["aspig-9-5"].winner == "Dan"
    assert session.get(MatchWinner, "aspig-9-1") is None
    tech = technical_drafts(session)
    assert [(d, g.loser_slot) for d, g in tech.items()] == [("aspig-9-6-g1", 1)]
    assert "правило турнира" in tech["aspig-9-6-g1"].reasons[0]
    assert snap.outcomes["aspig-9-6"].winner == "Boris" and snap.outcomes["aspig-9-6"].technical
    # Boris's 300 s rooms aren't the tournament site's "gave up": only ADA's rule gives technical defeats here
    assert session.get(MatchWinner, "aspig-9-6") is None


def test_stored_matches_are_kept_and_replaced_on_request(session):
    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    asked: list[int] = []

    def counting(mid):
        asked.append(mid)
        return drafts(mid)

    again = import_tournament(session, json.loads(json.dumps(TOURNAMENT)), counting)
    assert (again.matches, again.forfeits, asked) == (0, 0, [])
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), counting, replace=True)
    assert sorted(asked) == [1, 5, 6]
    assert len(session.exec(select(Match).where(Match.tournament_id == "aspig-9-1")).all()) == 3
    assert len(session.exec(select(MatchWinner)).all()) == 1  # match 5's: the times can't tell


def test_times_corrected_by_hand_undo_the_technical_defeat(session):
    """Clara entered her 600 by mistake: corrected on the match page, the game goes by its times again."""
    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    assert "aspig-9-6-g1" in technical_drafts(session)
    set_game_result(session, "aspig-9-6-g1", [Entry(slot=1, rooms=[100, 450, 100], restarts=0)], "Clara")
    assert "aspig-9-6-g1" not in technical_drafts(session)
    snap = snapshot(session, fresh=True)
    assert snap.outcomes["aspig-9-6"].decided and not snap.outcomes["aspig-9-6"].technical
    # Imported again in full: the correction stays
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts, replace=True)
    assert "aspig-9-6-g1" not in technical_drafts(session)


def test_a_character_the_catalog_gains_later_is_written_in(session):
    """Mitya is new: unknown when the match comes in, kept with the game, and written in once the catalog has him."""
    from app.models import DraftState
    from app.services.aspig_import import repair_characters

    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    picks = lambda: [  # noqa: E731
        p.agent_id for p in session.exec(select(MatchPick).where(MatchPick.draft_id == "aspig-d500")).all()
    ]
    assert "mitya" not in picks()
    assert json.loads(session.get(DraftState, "aspig-d500").raw)["unknownCharacters"] == ["Mitya"]
    assert repair_characters(session) == 0  # still unknown: nothing to do

    session.add(Agent(id="mitya", name_en="Mitya"))
    session.commit()
    assert repair_characters(session) == 1
    assert picks().count("mitya") == 1 and len(picks()) == 4
    raw = json.loads(session.get(DraftState, "aspig-d500").raw)
    assert "unknownCharacters" not in raw
    assert raw["players"][1]["roster"]["agents"] == [{"agent": "furina", "mindscape": 2}]  # Boris's box kept
    assert raw["players"][0]["clearTimeRoom1"] == 200  # and the times
    actions = session.exec(select(DraftAction).where(DraftAction.draft_id == "aspig-d500")).all()
    assert len(actions) == 3
    assert repair_characters(session) == 0


def link_boris(session):
    """Boris has played on the tournament site before: his name ties him to his account there."""
    from datetime import UTC, datetime

    from app.models import MatchDraft, Tournament

    session.add(Tournament(id="site-t", title="Abyss Cup"))
    session.add(Match(id="site-m", tournament_id="site-t", created_at=datetime(2026, 1, 1, tzinfo=UTC), raw="{}"))
    session.add(MatchDraft(id="site-d", match_id="site-m", game_no=1, status="FINISHED"))
    session.add(MatchPlayer(draft_id="site-d", match_id="site-m", slot=0, user_id="u-boris", full_name="Boris"))
    session.commit()


def test_rosters_are_built_for_the_tournament(session):
    from app.models import DraftState, PlayerRoster

    seed(session)
    link_boris(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    rosters = session.exec(select(PlayerRoster).where(PlayerRoster.tournament_id == "aspig-9-1")).all()
    assert [r.player_id for r in rosters] == ["u-boris"]
    # A game's end isn't known, so no length is made up from the match's report time
    assert session.get(DraftState, "aspig-d500").finished_at is None


def test_a_deleted_tournament_stays_deleted_with_its_forfeits(session):
    from app.services.tournament_admin import delete_tournaments

    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    set_game_result(session, "aspig-9-6-g1", [Entry(slot=1, rooms=[100, 450, 100], restarts=0)], "Clara")
    delete_tournaments(session, ["aspig-9-1"])
    assert session.exec(select(LiveMatchResult)).all() == []
    assert session.exec(select(MatchWinner)).all() == []
    snap = snapshot(session, fresh=True)
    assert not [m for m in snap.outcomes if "aspig" in m]
    again = import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    assert (again.tournaments, again.matches, again.forfeits) == ([], 0, 0)
    assert session.get(Tournament, "aspig-9-1") is None


def test_matches_aspig_changes_are_stored_again(session):
    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    t = json.loads(json.dumps(TOURNAMENT))
    ms = {m["id"]: m for m in t["stages"][0]["rounds"][0]["matches"]}
    ms[6]["times"]["player2"][0][1] = room(250)  # Clara's 600 corrected on aspig
    ms[5]["status"] = "disputed"  # reopened
    ms[2]["result"] = "forfeit2"  # the forfeit was Dan's after all
    asked: list[int] = []

    def counting(mid):
        asked.append(mid)
        return drafts(mid)

    r = import_tournament(session, t, counting)
    assert asked == [6]  # only the changed match's drafts are read again
    assert (r.updated, r.removed, r.matches, r.forfeits) == (2, 1, 1, 1)
    assert "aspig-9-6-g1" not in technical_drafts(session)
    assert session.get(Match, "aspig-9-5") is None and session.get(MatchWinner, "aspig-9-5") is None
    assert session.get(LiveMatchResult, "aspig-9-2").winner_id == "?Clara"
    # Nothing changed since: nothing read, nothing stored
    asked.clear()
    r = import_tournament(session, t, counting)
    assert (asked, r.updated, r.removed, r.matches, r.forfeits) == ([], 0, 0, 0, 0)


def test_aspig_times_stay_out_of_time_statistics(session):
    """Results, picks and Elo count; times don't (they don't compare with the site's): averages and bests leave them
    out, while each game keeps its own."""
    from app.services.stats.player import summary as player_summary
    from app.services.stats.tournaments import tournament_stats

    seed(session)
    import_tournament(session, json.loads(json.dumps(TOURNAMENT)), drafts)
    snap = snapshot(session, fresh=True)
    boris = snap.players["Boris"]
    assert boris.games and all(not g.timed for g in boris.games)
    assert boris.games[0].clear_time > 0  # kept for the match page
    summary = player_summary(boris)
    assert (summary["avg_time"], summary["best_time"], summary["wins"]) == (None, None, 3)
    stats = tournament_stats(snap, "aspig-9-1")
    assert stats["avg_time"] is None and stats["fastest"] is None
