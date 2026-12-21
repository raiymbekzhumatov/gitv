"""genshin.nexus's tournaments stored like the site's: played matches with their games, picks, weapons and boss times,
no-shows as technical wins, nexus's result where the site's rule can't tell, Onslaught times out of time statistics."""

import json

import httpx
from sqlmodel import select

from app.models import (
    Agent,
    DraftAction,
    DraftState,
    Engine,
    LiveMatchResult,
    Match,
    MatchPick,
    MatchPlayer,
    MatchWinner,
    Tournament,
    TournamentInfo,
)
from app.services.match_checks import technical_drafts, times_count
from app.services.nexus import NexusClient
from app.services.nexus_import import Catalog, import_tournament, repair_characters, running_tournaments, sync_nexus
from app.services.stats import snapshot
from app.services.stats.elo import tournament_kind

CHARACTERS = [
    {"id": "c-furina", "nameEn": "Furina", "zzzAvatarId": 10000089},
    {"id": "c-navia", "nameEn": "Navia", "zzzAvatarId": 10000091},
    {"id": "c-mitya", "nameEn": "Mitya", "zzzAvatarId": 10000136},
    {"id": "c-token", "nameEn": "Stellar reactions activator", "zzzAvatarId": None},
    {"id": "traveler-anemo", "nameEn": "Traveler (Aether) · Anemo", "zzzAvatarId": 1000000504},
]
WEAPONS = [{"id": "w-catch", "nameEn": "The Catch"}]
SYSTEM = {"id": "sys", "name": "Nexus Stygian lvl4 1x1", "restartPenalties": [0, 10], "restartPenalties2": [0, 10]}


def settings(time1: int, time2: int, restarts: int = 0, restarts2: int = 0) -> dict:
    return {"timeLimit": time1 + time2, "time1": time1, "time2": time2, "restarts": restarts, "restarts2": restarts2}


def squads(squad1: list[str], weapon: dict | None = None) -> dict:
    return {"squad1": squad1, "squad2": [], "amps1": [weapon] if weapon else [], "amps2": []}


def game(gid: str, number: int, creator: str, opponent: str, creator_time: dict, opponent_time: dict) -> dict:
    return {
        "id": gid,
        "gameNumber": number,
        "status": "DONE",
        "creatorId": creator,
        "opponentId": opponent,
        "createdAt": f"2026-12-11T1{number}:00:00.000Z",
        "updatedAt": f"2026-12-11T1{number}:20:00.000Z",
        "draftSystem": SYSTEM,
        "bossPool": [{"id": "b1", "name": "Emperor"}, {"id": "b2", "name": "Moongecko"}, {"id": "b3", "name": "Wave"}],
        "bossBans": [{"side": "creator", "bossId": "b1"}],
        "immunes": {"creator": [], "opponent": []},
        "picks": [
            {"stepIndex": 1, "type": "pick", "side": "opponent", "characterId": "c-navia"},
            {"stepIndex": 0, "type": "ban", "side": "creator", "characterId": "c-mitya"},
            {"stepIndex": 2, "type": "pick", "side": "creator", "characterId": "c-furina"},
        ],
        "squads": {
            "creator": squads(
                ["c-furina", "traveler-anemo", "c-mitya"], {"charId": "c-furina", "ampId": "w-catch", "rankLevel": 5}
            ),
            "opponent": squads(["c-navia"]),
        },
        "matchSettings": {"creator": creator_time, "opponent": opponent_time},
        "creatorRosterChars": [
            {"characterId": "c-furina", "level": 90, "mindscape": 2},
            {"characterId": "traveler-anemo", "level": 90, "mindscape": 6},
            {"characterId": "c-token", "level": 1, "mindscape": 0},
        ],
        "opponentRosterChars": [{"characterId": "c-navia", "level": 80, "mindscape": 1}],
        "creatorAmpCosts": [1] * 1000,  # the bulk nexus sends: not kept
    }


def bracket_match(
    mid: str, key: str, a: str, b: str | None, winner: str | None, draft: str | None, status: str
) -> dict:
    return {
        "id": mid,
        "key": key,
        "bracket": "WB",
        "round": int(key.split("-")[1]),
        "aUserId": a,
        "bUserId": b,
        "aName": a.capitalize(),
        "bName": b.capitalize() if b else None,
        "status": "DONE" if winner else "READY",
        "winnerId": winner,
        "winnerName": winner.capitalize() if winner else None,
        "draftId": draft,
        "game": {"draftId": draft, "draftStatus": status} if draft else None,
    }


TOURNAMENT = {
    "id": "t1",
    "name": "Nexus LeyLine: First Try",
    "status": "ONGOING",
    "kind": "ASSAULT",
    "bracketType": "SINGLE_ELIM",
    "createdById": "u-dix",
    "creatorName": "Dixzard",
    "organization": None,
    "startsAt": "2026-12-11T09:00:00.000Z",
    "endsAt": "2026-12-13T20:45:00.000Z",
    "participants": [
        {"userId": "anna", "displayName": "Anna", "discordName": ""},
        {"userId": "boris", "displayName": "BorisTheBlade", "discordName": "boris"},
        {"userId": "clara", "displayName": "Clara", "discordName": ""},
        {"userId": "dan", "displayName": "Dan", "discordName": ""},
    ],
    "bracket": [
        # Boris faster in both games (he's the draft's creator in game 1, its opponent in game 2)
        bracket_match("m1", "WB-1-0", "anna", "boris", "boris", "g1", "DONE"),
        # 1:1 on games; Dan's total with the restarts' cost (a second restart costs 10 s) is lower
        bracket_match("m2", "WB-1-1", "clara", "dan", "dan", "g3", "DONE"),
        # A no-show: decided with no game played
        bracket_match("m3", "WB-2-0", "boris", "dan", "boris", "g5", "PENDING"),
        # Not finished; a bye
        bracket_match("m4", "WB-3-0", "boris", None, None, None, "PENDING"),
    ],
}

GAMES = {
    "m1": [
        game("g1", 1, "boris", "anna", settings(40, 50), settings(60, 70)),
        game("g2", 2, "anna", "boris", settings(60, 70, restarts=1), settings(40, 45)),
    ],
    "m2": [
        # Clara wins game 1 by 1 s; Dan wins game 2, and the series on total time: Clara's two restarts on the
        # second boss cost her 10 s
        game("g3", 1, "clara", "dan", settings(50, 50, restarts2=2), settings(50, 51)),
        game("g4", 2, "dan", "clara", settings(40, 40), settings(45, 45)),
    ],
}


def seed(session):
    session.add(Agent(id="furina", name_en="Furina"))
    session.add(Agent(id="navia", name_en="Navia"))
    session.add(Agent(id="amc", name_en="AMC", attribute=11))
    session.add(Engine(id="catch", title_en="The Catch"))
    session.commit()


def catalog(session) -> Catalog:
    c = Catalog(session)
    c.learn(CHARACTERS, WEAPONS)
    return c


def run(session, t=None, replace=False):
    asked = []

    def games_of(m):
        asked.append(m["id"])
        return json.loads(json.dumps(GAMES.get(m["id"], [])))

    result = import_tournament(session, json.loads(json.dumps(t or TOURNAMENT)), games_of, catalog(session), replace)
    return result, asked


def test_matches_are_stored_like_the_sites(session):
    seed(session)
    result, asked = run(session)
    assert result.tournaments == ["nexus-t1"]
    assert (result.matches, result.forfeits, result.skipped) == (2, 1, 1)
    assert asked == ["m1", "m2"]  # the no-show's games aren't asked for
    assert result.unknown_characters == {"Mitya"}  # the activator isn't a character: left out quietly
    assert session.get(Tournament, "nexus-t1").title == "Nexus LeyLine: First Try"
    info = session.get(TournamentInfo, "nexus-t1")
    assert (info.organizer_id, info.organizer_name, info.is_finished) == ("nexus:u-dix", "Dixzard", False)
    assert [t["_id"] for t in running_tournaments(session)] == ["nexus-t1"]
    assert tournament_kind("Nexus LeyLine: First Try", "Dixzard", False, "nexus-t1") == "nexus"

    m1 = session.get(Match, "nexus-m1")
    assert (m1.mode, m1.system_title) == ("onslaught", "Nexus Stygian lvl4 1x1")
    players = session.exec(select(MatchPlayer).where(MatchPlayer.match_id == "nexus-m1")).all()
    by = {(p.draft_id, p.slot): p for p in players}
    # Slots follow the bracket (Anna is a), whoever created each game's draft
    assert (by["nexus-dg1", 0].full_name, by["nexus-dg1", 1].full_name) == ("Anna", "Boris")
    assert (by["nexus-dg1", 0].clear_time, by["nexus-dg1", 1].clear_time) == (130, 90)
    assert (by["nexus-dg2", 0].clear_time, by["nexus-dg2", 0].restarts) == (130, 1)  # a first restart is free
    # Boris's picks in game 1: his squad, with constellation, level, weapon and refinement; Mitya unknown, left out
    picks = session.exec(
        select(MatchPick).where(MatchPick.player_id == by["nexus-dg1", 1].id).order_by(MatchPick.position)
    ).all()
    assert [(p.agent_id, p.agent_mindscape, p.agent_level, p.engine_id, p.engine_refinement) for p in picks] == [
        ("furina", 2, 90, "catch", 5),
        ("amc", 6, 90, None, None),
    ]
    actions = session.exec(select(DraftAction).where(DraftAction.draft_id == "nexus-dg1").order_by(DraftAction.seq))
    assert [(a.type, a.slot, a.agent_id) for a in actions] == [
        ("BAN", 1, None),
        ("PICK", 0, "navia"),
        ("PICK", 1, "furina"),
    ]
    state = session.get(DraftState, "nexus-dg1")
    raw = json.loads(state.raw)
    assert raw["roomCount"] == 2 and raw["players"][1]["clearTimeRoom1"] == 40
    assert raw["unknownCharacters"] == ["c-mitya"]
    assert "creatorAmpCosts" not in raw["nexus"]
    assert json.loads(state.bosses)["played"] == ["b2", "b3"]
    # Clara's second boss: 50 s and 10 s for her second restart
    clara = session.exec(select(MatchPlayer).where(MatchPlayer.draft_id == "nexus-dg3", MatchPlayer.slot == 0)).one()
    assert (clara.clear_time, json.loads(session.get(DraftState, "nexus-dg3").raw)["players"][0]["clearTimeRoom2"]) == (
        110,
        60,
    )

    forfeit = session.get(LiveMatchResult, "nexus-m3")
    assert (forfeit.winner_id, forfeit.set_by) == ("?Boris", "genshin.nexus")
    assert session.get(Match, "nexus-m4") is None

    snap = snapshot(session, "stygian", fresh=True)
    assert snap.outcomes["nexus-m1"].winner == "Boris"
    assert snap.outcomes["nexus-m2"].winner == "Dan"
    # Onslaught stands apart from the Abyss: not in its statistics at all, its times only in its own
    assert "nexus-m1" not in snapshot(session).outcomes and "Boris" not in snapshot(session).players
    assert not times_count("nexus-m1")
    assert all(g.timed for g in snap.players["Boris"].games)
    # and the Abyss's technical rules don't apply to them
    assert technical_drafts(session) == {}


def test_a_series_the_site_cannot_tell_goes_to_nexus(session):
    seed(session)
    t = json.loads(json.dumps(TOURNAMENT))
    t["bracket"][1]["winnerId"], t["bracket"][1]["winnerName"] = "clara", "Clara"  # nexus says Clara, the times Dan
    run(session, t)
    assert session.get(MatchWinner, "nexus-m2").player_id == "Clara"
    assert snapshot(session, "stygian", fresh=True).outcomes["nexus-m2"].winner == "Clara"
    assert session.get(MatchWinner, "nexus-m1") is None


def test_a_sync_asks_only_for_what_changed(session):
    seed(session)
    run(session)
    result, asked = run(session)
    assert asked == [] and (result.matches, result.forfeits, result.updated) == (0, 0, 0)
    # nexus changed a match's winner: stored again
    t = json.loads(json.dumps(TOURNAMENT))
    t["bracket"][0]["winnerId"] = "anna"
    result, asked = run(session, t)
    assert asked == ["m1"] and result.updated == 1


def test_characters_the_catalog_gains_are_written_in(session):
    seed(session)
    run(session)
    session.add(Agent(id="mitya", name_en="Mitya"))
    session.commit()
    assert repair_characters(session) == 4  # every game named him
    boris = session.exec(select(MatchPlayer).where(MatchPlayer.draft_id == "nexus-dg1", MatchPlayer.slot == 1)).one()
    picks = session.exec(select(MatchPick.agent_id).where(MatchPick.player_id == boris.id).order_by(MatchPick.position))
    assert picks.all() == ["furina", "amc", "mitya"]
    assert "unknownCharacters" not in session.get(DraftState, "nexus-dg1").raw


def test_sync_reads_the_public_api_and_skips_a_finished_tournament(session):
    seed(session)
    done = json.loads(json.dumps(TOURNAMENT)) | {"status": "COMPLETED"}
    paths = []

    def answer(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path + ("?" + request.url.query.decode() if request.url.query else ""))
        assert request.headers["user-agent"].startswith("gitv.xyz-sync")
        p = request.url.path
        if p == "/api/tournaments":
            return httpx.Response(200, json=[{"id": "t1", "status": "COMPLETED"}])
        if p == "/api/tournaments/t1":
            return httpx.Response(200, json=done)
        if p == "/api/characters":
            return httpx.Response(200, json=CHARACTERS)
        if p == "/api/amplifiers":
            return httpx.Response(200, json=WEAPONS)
        if p.startswith("/api/tournaments/t1/spectate/"):
            first = p.rsplit("/", 1)[1]
            mid = next(m for m, gs in GAMES.items() if gs[0]["id"] == first)
            return httpx.Response(
                200,
                json={
                    "games": [
                        {"id": g["id"], "gameNumber": g["gameNumber"], "status": "DONE", "key": "k" + g["id"]}
                        for g in GAMES[mid]
                    ]
                },
            )
        if p.startswith("/api/drafts/"):
            gid = p.rsplit("/", 1)[1]
            assert request.url.params["DraftKey"] == "k" + gid
            return httpx.Response(200, json=next(g for gs in GAMES.values() for g in gs if g["id"] == gid))
        return httpx.Response(404)

    with NexusClient(transport=httpx.MockTransport(answer), pause=0) as client:
        result = sync_nexus(session, client)
        assert (result.matches, result.forfeits) == (2, 1)
        assert session.get(TournamentInfo, "nexus-t1").is_finished
        assert running_tournaments(session) == []
        paths.clear()
        sync_nexus(session, client)
    assert paths == ["/api/tournaments"]  # finished and stored: not asked for again


def test_the_owner_is_told_once_when_nexus_keeps_failing_and_once_when_it_works_again(session, tmp_path, monkeypatch):
    from app.services import sync as sync_service

    monkeypatch.setattr(sync_service, "STATE_FILE", tmp_path / "state.json")
    told: list[str] = []
    calls = {"down": True}

    def answer(request: httpx.Request) -> httpx.Response:
        if calls["down"]:
            return httpx.Response(403, json={"error": "Forbidden"})
        return httpx.Response(200, json=[])

    def client():
        return NexusClient(transport=httpx.MockTransport(answer), pause=0)

    # A failure or two is nexus down for a moment: nobody is told
    for _ in range(2):
        assert sync_service.import_nexus_matches(session, client, told.append)[0].startswith("nexus: ")
    assert told == []
    # The third in a row is told, once, with the error
    for _ in range(3):
        sync_service.import_nexus_matches(session, client, told.append)
    assert len(told) == 1 and "403" in told[0] and "genshin.nexus" in told[0]
    # Working again: told so, and a later failure counts from nothing
    calls["down"] = False
    assert sync_service.import_nexus_matches(session, client, told.append) == []
    assert len(told) == 2 and "снова работает" in told[1]
    assert sync_service.import_nexus_matches(session, client, told.append) == []
    assert len(told) == 2
    calls["down"] = True
    sync_service.import_nexus_matches(session, client, told.append)
    assert len(told) == 2


def test_a_failed_telling_is_tried_again_next_sync(session, tmp_path, monkeypatch):
    from app.services import sync as sync_service

    monkeypatch.setattr(sync_service, "STATE_FILE", tmp_path / "state.json")

    def client():
        return NexusClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)), pause=0)

    def broken(text):
        raise RuntimeError("no Telegram login")

    for _ in range(3):
        sync_service.import_nexus_matches(session, client, broken)
    told: list[str] = []
    sync_service.import_nexus_matches(session, client, told.append)
    assert len(told) == 1
