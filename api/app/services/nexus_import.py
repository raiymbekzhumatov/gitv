"""genshin.nexus tournaments (services/nexus.py reads them), stored like the tournament site's own.

A tournament is a site tournament "nexus-<their id>" under its title, its organizer the nexus organization running
it or else its creator. Its matches are the bracket's finished ones (status DONE, both players known):
- played: a Match "nexus-<bracket match id>" (mode "onslaught": Stygian Onslaught, the only kind nexus runs for
  now) with a draft per game (Bo2, and a decider game when there is one): both players with their time, the two
  bosses' times as its two rooms, each with the seconds its restarts cost (the draft system's restartPenalties, the
  first restart free), their restarts, their eight picks (two squads of four) with constellation, level, weapon and
  refinement, both boxes as rosters, the draft's immunes, bans and picks in order, and the bosses in
  DraftState.bosses. A game goes to the lower time; a series at 1:1 to nexus's winner (MatchWinner "genshin.nexus"),
  which is the lower total time.
- not played (no finished game: a no-show): a technical win, a LiveMatchResult set by "genshin.nexus", as aspig's
  forfeits are.
Onslaught times aren't Abyss times, so they stay out of time statistics (match_checks.times_count) and the Abyss's
technical-defeat rules don't apply to them; results, picks, places and Elo count (Elo class "nexus").

Players are tied to the site's by name (nexus's display name, then their Discord name); one never tied keeps their
name and shows up among the unresolved. Characters are tied by English name (the Traveler by element) and weapons by
English name; one the catalog lacks is left out, named in the game's raw, and written in once the catalog has it
(repair_characters).

A finished match is stored once and kept while nexus gives it the same (fingerprint); a finished tournament stored
whole isn't asked for again.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import Session, delete, select

from ..models import (
    Agent,
    DraftAction,
    DraftState,
    Engine,
    IgnoredTournament,
    LiveMatchResult,
    Match,
    MatchDraft,
    MatchPick,
    MatchPlayer,
    MatchWinner,
    Tournament,
    TournamentInfo,
)
from . import site_settings
from .challonge import normalize
from .manual_results import apply_manual_results
from .nexus import PREFIX, SITE, NexusClient
from .player_names import known_players, merges

SET_BY = "genshin.nexus"
ORGANIZER_PREFIX = "nexus:"  # TournamentInfo.organizer_id: "nexus:<organization or creator id on nexus>"
MODE = "onslaught"
ROOMS = 2  # an Onslaught game's two bosses
ELEMENTS = {"anemo": 11, "cryo": 12, "dendro": 13, "electro": 14, "geo": 15, "hydro": 16, "pyro": 17}
SIDES = ("creator", "opponent")
KINDS = {"ASSAULT": "Onslaught"}
BRACKETS = {"SINGLE_ELIM": "single elimination", "DOUBLE_ELIM": "double elimination", "ROUND_ROBIN": "round robin"}


def key(name: str | None) -> str:
    return re.sub(r"[^a-z]", "", (name or "").lower())


def tournament_id(tid: str) -> str:
    return f"{PREFIX}{tid}"


def match_id(mid: str) -> str:
    return f"{PREFIX}{mid}"


def draft_id(game_id: str) -> str:
    return f"{PREFIX}d{game_id}"


def when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC) if value else None


class Catalog:
    """nexus's character and weapon ids -> the site's agent and engine ids, by English name (the Traveler by
    element). names: {nexus id: English name}, from nexus's lists or a game's raw."""

    def __init__(self, session: Session, names: dict[str, str] | None = None):
        self.agents: dict[str, str] = {}
        self.travelers: dict[int, str] = {}
        for a in sorted(session.exec(select(Agent)), key=lambda a: a.id):
            if not a.name_en:
                continue
            self.agents.setdefault(key(a.name_en), a.id)
            if re.fullmatch(r"[A-Z]MC", a.name_en) and a.attribute:
                self.travelers.setdefault(a.attribute, a.id)
        self.engines: dict[str, str] = {}
        for e in sorted(session.exec(select(Engine)), key=lambda e: e.id):
            if e.title_en:
                self.engines.setdefault(key(e.title_en), e.id)
        self.names: dict[str, str] = dict(names or {})
        # nexus's entries in its character list that are no character in the game (no game id, e.g. "Stellar reactions
        # activator"): left out quietly
        self.not_characters: set[str] = set()
        self.unknown: set[str] = set()

    def learn(self, characters: list[dict], weapons: list[dict]) -> None:
        for item in characters + weapons:
            if item.get("id") and item.get("nameEn"):
                self.names[item["id"]] = item["nameEn"]
        for c in characters:
            if c.get("id") and not c.get("zzzAvatarId") and not c["id"].startswith("traveler-"):
                self.not_characters.add(c["id"])

    def agent(self, nexus_id: str | None, unknown: list[str] | None = None) -> str | None:
        if not nexus_id or nexus_id in self.not_characters:
            return None
        if nexus_id.startswith("traveler-"):
            found = self.travelers.get(ELEMENTS.get(nexus_id.removeprefix("traveler-"), 0))
        else:
            found = self.agents.get(key(self.names.get(nexus_id)))
        if found is None:
            self._unknown(nexus_id, unknown)
        return found

    def engine(self, nexus_id: str | None, unknown: list[str] | None = None) -> str | None:
        if not nexus_id:
            return None
        found = self.engines.get(key(self.names.get(nexus_id)))
        if found is None:
            self._unknown(nexus_id, unknown)
        return found

    def known(self, nexus_id: str) -> bool:
        k = key(self.names.get(nexus_id))
        return nexus_id.startswith("traveler-") or k in self.agents or k in self.engines

    def _unknown(self, nexus_id: str, unknown: list[str] | None) -> None:
        name = self.names.get(nexus_id) or nexus_id
        self.unknown.add(name)
        if unknown is not None and nexus_id not in unknown:
            unknown.append(nexus_id)


@dataclass
class NexusResult:
    tournaments: list[str] = field(default_factory=list)  # site tournament ids
    matches: int = 0  # played matches stored now
    forfeits: int = 0
    updated: int = 0  # stored before, changed on nexus since, stored again
    skipped: int = 0  # not finished, byes
    unknown_players: set[str] = field(default_factory=set)
    unknown_characters: set[str] = field(default_factory=set)


def is_done(t: dict) -> bool:
    return (t.get("status") or "").upper() in ("COMPLETED", "FINISHED")


def store_tournament(session: Session, t: dict) -> str | None:
    """The tournament as a site tournament with its organizer; its id, or None for one deleted on the data page
    (IgnoredTournament), which stays deleted."""
    tid = tournament_id(t["id"])
    if session.get(IgnoredTournament, tid) is not None:
        return None
    by_hand = site_settings.load(session).tournament_titles.get(tid) or {}
    session.merge(Tournament(id=tid, title=by_hand.get("title") or t["name"]))
    info = session.get(TournamentInfo, tid) or TournamentInfo(tournament_id=tid)
    org = t.get("organization") or {}
    info.organizer_id = ORGANIZER_PREFIX + (org.get("id") or t.get("createdById") or "")
    info.organizer_name = org.get("name") or t.get("creatorName")
    kind = KINDS.get(t.get("kind") or "", (t.get("kind") or "").lower())
    bracket = BRACKETS.get(t.get("bracketType") or "", (t.get("bracketType") or "").lower().replace("_", " "))
    info.system = "genshin.nexus · " + ", ".join(s for s in (kind, bracket) if s)
    if is_done(t) and not info.is_finished:
        info.finished_at = when(t.get("endsAt"))
    info.is_finished = is_done(t)
    info.links = json.dumps([{"kind": "site", "url": f"{SITE}/tournaments/{t['id']}"}])
    session.add(info)
    return tid


def kind_of(m: dict) -> str | None:
    """How a bracket match counts (see the module): "played" (its first game's draft finished), "forfeit" (decided
    with no game played: its draft never got past the start), or None (not finished, a bye)."""
    if m.get("status") != "DONE" or not m.get("aUserId") or not m.get("bUserId") or not m.get("winnerId"):
        return None
    return "played" if m.get("draftId") and (m.get("game") or {}).get("draftStatus") == "DONE" else "forfeit"


def fingerprint(m: dict) -> str:
    """What a match's import depends on, as the bracket gives it: a different one means nexus changed it."""
    data = {k: m.get(k) for k in ("status", "winnerId", "aUserId", "bUserId", "draftId")}
    data["game"] = (m.get("game") or {}).get("draftStatus")
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def drop(session: Session, mids: list[str]) -> None:
    """These matches as nexus gave them, with their games, forfeits and the winners nexus set. Times corrected by hand
    (GameResult) stay, to go back into the games when they're stored again."""
    if not mids:
        return
    drafts = select(MatchDraft.id).where(MatchDraft.match_id.in_(mids))
    session.exec(delete(MatchPick).where(MatchPick.draft_id.in_(drafts)))
    for table in (DraftAction, MatchPlayer, DraftState, MatchDraft):
        session.exec(delete(table).where(table.match_id.in_(mids)))
    session.exec(delete(MatchWinner).where(MatchWinner.match_id.in_(mids), MatchWinner.source == SET_BY))
    session.exec(delete(Match).where(Match.id.in_(mids)))
    session.exec(delete(LiveMatchResult).where(LiveMatchResult.id.in_(mids), LiveMatchResult.set_by == SET_BY))


def participant_names(t: dict) -> dict[str, list[str]]:
    """{nexus user id: their names to tie them by, the likeliest first}."""
    out: dict[str, list[str]] = {}
    for p in t.get("participants") or []:
        names = [n for n in (p.get("displayName"), p.get("discordName")) if n]
        if p.get("userId"):
            out[p["userId"]] = names
    return out


def import_tournament(
    session: Session, t: dict, games_of, catalog: Catalog, replace: bool = False, result: NexusResult | None = None
) -> NexusResult:
    """Stores tournament t (GET /api/tournaments/<id>); games_of(bracket match) gives its finished games' drafts,
    asked only for the matches stored now. replace stores every match again."""
    from .rosters import build_rosters
    from .stats import snapshot

    result = result or NexusResult()
    tid = store_tournament(session, t)
    if tid is None:
        return result
    result.tournaments.append(tid)
    prints = {
        mid: json.loads(raw).get("fingerprint")
        for mid, raw in session.exec(select(Match.id, Match.raw).where(Match.tournament_id == tid))
    }
    forfeits = {
        r.id
        for r in session.exec(
            select(LiveMatchResult).where(LiveMatchResult.tournament_id == tid, LiveMatchResult.set_by == SET_BY)
        )
    }
    names = known_players(session, snapshot(session, "full", fresh=True))
    their_names = participant_names(t)
    ties: dict[str, str | None] = {}  # nexus user id -> site player id

    def tie(uid: str, shown: str) -> str | None:
        if uid not in ties:
            ties[uid] = next((pid for n in their_names.get(uid) or [shown] if (pid := names.get(normalize(n)))), None)
            if ties[uid] is None:
                result.unknown_players.add(shown)
        return ties[uid]

    expected: dict[str, tuple[str | None, str]] = {}  # played match -> its winner (player id, name), nexus's result
    played_at: dict[tuple[str, int], list[datetime]] = {}  # (bracket, round) -> when its played matches began
    pending_forfeits = []
    changed = False
    for m in t.get("bracket") or []:
        mid = match_id(m["id"])
        kind = kind_of(m)
        stored = mid in prints or mid in forfeits
        if kind is None:
            result.skipped += 1
            if stored:
                drop(session, [mid])
                changed = True
            continue
        if stored and not replace:
            if (kind == "played" and prints.get(mid) == fingerprint(m)) or (kind == "forfeit" and mid in forfeits):
                continue
        games = games_of(m) if kind == "played" else []
        if stored:
            drop(session, [mid])
            result.updated += 1
        changed = True
        shown = [m.get("aName") or m["aUserId"], m.get("bName") or m["bUserId"]]
        ids = [tie(m["aUserId"], shown[0]), tie(m["bUserId"], shown[1])]
        w = 0 if m["winnerId"] == m["aUserId"] else 1
        if not games:
            pending_forfeits.append((mid, m, shown, ids, w))
            continue
        add_match(session, tid, mid, m, shown, ids, games, catalog)
        played_at.setdefault((m.get("bracket"), m.get("round")), []).append(
            min(when(g.get("createdAt")) for g in games)
        )
        expected[mid] = (ids[w], shown[w])
        result.matches += 1
    for mid, m, shown, ids, w in pending_forfeits:
        # nexus gives a no-show no time: the latest start of its round's played matches, else the tournament's
        same_round = played_at.get((m.get("bracket"), m.get("round")))
        at = max(same_round) if same_round else when(t.get("startsAt")) or datetime.now(UTC)
        session.add(
            LiveMatchResult(
                id=mid,
                tournament_id=tid,
                created_at=at,
                player1_id=ids[0],
                player1_name=shown[0],
                player2_id=ids[1],
                player2_name=shown[1],
                winner_id=ids[w] or f"?{shown[w]}",
                set_by=SET_BY,
                set_at=at,
            )
        )
        result.forfeits += 1
    result.unknown_characters |= catalog.unknown
    session.commit()
    if changed:
        apply_manual_results(session)
        build_rosters(session, tournaments={tid})
    settle_winners(session, expected)
    return result


def side_slots(g: dict, m: dict) -> dict[str, int]:
    """The draft's creator / opponent -> the match's slot 0 (the bracket's a) / 1 (b), by user id."""
    a_creator = g.get("creatorId") == m.get("aUserId") or g.get("opponentId") == m.get("bUserId")
    return {"creator": 0, "opponent": 1} if a_creator else {"creator": 1, "opponent": 0}


def penalties(settings: dict, system: dict) -> tuple[int, int]:
    """The seconds each boss's restarts cost: restartPenalties[k] for the k-th restart (restartPenalties2 for the
    second boss), as nexus decides a game."""
    first = system.get("restartPenalties") or []
    second = system.get("restartPenalties2") or []
    return sum(first[: settings.get("restarts") or 0]), sum(second[: settings.get("restarts2") or 0])


def room_times(settings: dict, system: dict) -> list[int]:
    """The two bosses' times with what their restarts cost, as rooms (they add up to the game's time)."""
    p1, p2 = penalties(settings, system)
    return [(settings.get("time1") or 0) + p1, (settings.get("time2") or 0) + p2]


def add_match(
    session: Session, tid: str, mid: str, m: dict, shown: list[str], ids: list, games: list[dict], catalog: Catalog
) -> None:
    first = games[0]
    session.add(
        Match(
            id=mid,
            tournament_id=tid,
            system_id=first.get("draftSystemId"),
            system_title=(first.get("draftSystem") or {}).get("name") or "nexus",
            mode=MODE,
            free_restarts=None,
            paid_restarts=None,
            created_at=min(when(g.get("createdAt")) for g in games),
            raw=json.dumps(
                {
                    "source": f"{SITE}/tournaments/{tid.removeprefix(PREFIX)}",
                    "nexus": m["id"],
                    "key": m.get("key"),
                    "bracket": m.get("bracket"),
                    "round": m.get("round"),
                    "winner": m.get("winnerName"),
                    "fingerprint": fingerprint(m),
                },
                ensure_ascii=False,
            ),
        )
    )
    for game_no, g in enumerate(sorted(games, key=lambda g: g.get("gameNumber") or 0), start=1):
        add_game(session, mid, game_no, g, m, shown, ids, catalog)


def add_game(
    session: Session, mid: str, game_no: int, g: dict, m: dict, shown: list[str], ids: list, catalog: Catalog
) -> None:
    did = draft_id(g["id"])
    slots = side_slots(g, m)
    first_pick = next((p for p in g.get("picks") or [] if p.get("type") == "pick"), None)
    session.add(
        MatchDraft(
            id=did,
            match_id=mid,
            game_no=game_no,
            status="FINISHED",
            first_pick_slot=slots.get(first_pick["side"]) if first_pick else None,
        )
    )
    system = g.get("draftSystem") or {}
    state_players: list[dict] = [{}, {}]
    for side in SIDES:
        slot = slots[side]
        settings = (g.get("matchSettings") or {}).get(side) or {}
        rooms = room_times(settings, system)
        session.add(
            MatchPlayer(
                draft_id=did,
                match_id=mid,
                slot=slot,
                user_id=ids[slot],
                full_name=shown[slot],
                restarts=(settings.get("restarts") or 0) + (settings.get("restarts2") or 0),
                clear_time=sum(rooms),
            )
        )
        state_players[slot] = {
            "fullName": shown[slot],
            **{f"clearTimeRoom{i + 1}": t for i, t in enumerate(rooms)},
        }
    pool = {b.get("id"): b for b in g.get("bossPool") or []}
    banned = [b.get("bossId") for b in g.get("bossBans") or []]
    bosses = {
        "pool": [{"id": b.get("id"), "name": b.get("name"), "image": b.get("image")} for b in pool.values()],
        "bans": [{"slot": slots.get(b.get("side")), "id": b.get("bossId")} for b in g.get("bossBans") or []],
        "played": [b for b in pool if b not in banned],
    }
    state = DraftState(
        draft_id=did,
        match_id=mid,
        status="FINISHED",
        # When its draft was made; when the game ended nexus doesn't say (its last change can be hours later)
        started_at=when(g.get("createdAt")),
        bosses=json.dumps(bosses, ensure_ascii=False),
        raw=json.dumps(
            {
                "players": state_players,
                "roomCount": ROOMS,
                "nexus": compact(g),
                "nexusSlots": slots,
                "nexusNames": {i: catalog.names[i] for i in used_ids(g) if i in catalog.names},
                "nexusNotCharacters": sorted(used_ids(g) & catalog.not_characters),
            },
            ensure_ascii=False,
        ),
    )
    session.add(state)
    session.flush()
    write_characters(session, state, catalog)


KEPT = (
    "id",
    "creatorId",
    "opponentId",
    "kind",
    "assaultMode",
    "difficulty",
    "gameNumber",
    "isDecider",
    "createdAt",
    "updatedAt",
    "picks",
    "immunes",
    "bossBans",
    "squads",
    "timers",
    "matchSettings",
    "turnTimeSpent",
    "creatorName",
    "opponentName",
    "creatorRosterChars",
    "opponentRosterChars",
)


def compact(g: dict) -> dict:
    """A nexus draft as kept in draftstate.raw: what the import reads and the page may show, not the cost tables
    (the bulk of it) nor the bosses' descriptions."""
    out = {k: g.get(k) for k in KEPT}
    system = g.get("draftSystem") or {}
    out["draftSystem"] = {
        k: system.get(k) for k in ("id", "name", "restartPenalties", "restartPenalties2", "maxRestarts", "sequence")
    }
    return out


def used_ids(g: dict) -> set[str]:
    """Every character and weapon id a draft names."""
    ids = {p.get("characterId") for p in g.get("picks") or []}
    for side in SIDES:
        squads = (g.get("squads") or {}).get(side) or {}
        ids |= set(squads.get("squad1") or []) | set(squads.get("squad2") or [])
        ids |= {a.get("ampId") for n in ("amps1", "amps2") for a in squads.get(n) or []}
        ids |= set((g.get("immunes") or {}).get(side) or [])
        ids |= {c.get("characterId") for c in g.get(f"{side}RosterChars") or []}
    ids.discard(None)
    return ids


def roster(chars: list[dict], catalog: Catalog, unknown: list[str]) -> dict:
    """A box as a draft socket roster."""
    agents = []
    for c in chars:
        agent = catalog.agent(c.get("characterId"), unknown)
        if agent:
            level = {"level": c["level"]} if c.get("level") else {}
            agents.append({"agent": agent, "mindscape": c.get("mindscape") or 0, **level})
    agents.sort(key=lambda a: a["agent"])
    return {"hash": hashlib.sha1(json.dumps(agents).encode()).hexdigest()[:16], "agents": agents}


def write_characters(session: Session, state: DraftState, catalog: Catalog) -> list[str]:
    """A game's picks (both squads, with constellation, level and weapon from the box), its immunes, bans and picks in
    order and both boxes as rosters, from the nexus draft kept in its draftstate.raw, in place of what it had. Ids the
    catalog doesn't know are left out and named in the raw's "unknownCharacters". Returns them."""
    raw = json.loads(state.raw)
    g = raw.get("nexus") or {}
    slots = raw.get("nexusSlots") or {}
    catalog.names = {**raw.get("nexusNames", {}), **catalog.names}
    catalog.not_characters |= set(raw.get("nexusNotCharacters") or [])
    did, mid = state.draft_id, state.match_id
    session.exec(delete(MatchPick).where(MatchPick.draft_id == did))
    session.exec(delete(DraftAction).where(DraftAction.draft_id == did))
    players = {p.slot: p for p in session.exec(select(MatchPlayer).where(MatchPlayer.draft_id == did))}
    unknown: list[str] = []
    for side, slot in slots.items():
        player = players.get(slot)
        if player is None:
            continue
        box = {c.get("characterId"): c for c in g.get(f"{side}RosterChars") or []}
        squads = (g.get("squads") or {}).get(side) or {}
        weapons = {a.get("charId"): a for n in ("amps1", "amps2") for a in squads.get(n) or []}
        for position, cid in enumerate((squads.get("squad1") or []) + (squads.get("squad2") or [])):
            agent = catalog.agent(cid, unknown)
            if agent is None:
                continue
            c = box.get(cid) or {}
            weapon = weapons.get(cid) or {}
            session.add(
                MatchPick(
                    player_id=player.id,
                    draft_id=did,
                    position=position,
                    agent_id=agent,
                    agent_level=c.get("level"),
                    agent_mindscape=c.get("mindscape") or 0,
                    engine_id=catalog.engine(weapon.get("ampId"), unknown),
                    engine_refinement=weapon.get("rankLevel"),
                )
            )
    seq = 0
    for side in SIDES:
        for cid in (g.get("immunes") or {}).get(side) or []:
            seq += 1
            session.add(
                DraftAction(
                    draft_id=did,
                    match_id=mid,
                    seq=seq,
                    slot=slots.get(side),
                    type="IMMUNE",
                    agent_id=catalog.agent(cid, unknown),
                )
            )
    for step in sorted(g.get("picks") or [], key=lambda p: p.get("stepIndex") or 0):
        seq += 1
        session.add(
            DraftAction(
                draft_id=did,
                match_id=mid,
                seq=seq,
                slot=slots.get(step.get("side")),
                type=(step.get("type") or "").upper(),
                agent_id=catalog.agent(step.get("characterId"), unknown),
            )
        )
    for side, slot in slots.items():
        if slot < len(raw.get("players") or []):
            raw["players"][slot]["roster"] = roster(g.get(f"{side}RosterChars") or [], catalog, unknown)
    if unknown:
        raw["unknownCharacters"] = unknown
    else:
        raw.pop("unknownCharacters", None)
    state.raw = json.dumps(raw, ensure_ascii=False)
    session.add(state)
    return unknown


def repair_characters(session: Session) -> int:
    """Writes again the games of nexus's matches that named characters or weapons the catalog didn't know then, now
    that it knows some of them. Returns how many games changed."""
    from .rosters import build_rosters

    fixed: set[str] = set()
    games = 0
    states = session.exec(
        select(DraftState).where(DraftState.match_id.startswith(PREFIX), DraftState.raw.contains("unknownCharacters"))
    ).all()
    for state in states:
        raw = json.loads(state.raw)
        catalog = Catalog(session, raw.get("nexusNames"))
        before = raw.get("unknownCharacters") or []
        if any(catalog.known(i) for i in before) and len(write_characters(session, state, catalog)) < len(before):
            fixed.add(state.match_id)
            games += 1
    session.commit()
    if fixed:
        build_rosters(session, tournaments=set(session.exec(select(Match.tournament_id).where(Match.id.in_(fixed)))))
    return games


def settle_winners(session: Session, expected: dict[str, tuple[str | None, str]]) -> None:
    """nexus's result decides: where the site's rule gives none or another winner (a series at 1:1), nexus's winner is
    set (MatchWinner, source "genshin.nexus"), as one set by hand would be."""
    from .stats import snapshot

    if not expected:
        return
    snap = snapshot(session, "full", fresh=True)
    merged = merges(session)
    for mid, (pid, name) in expected.items():
        side = merged.get(pid, pid) if pid else name
        o = snap.outcomes.get(mid)
        if o is not None and o.decided and o.winner == side:
            continue
        if session.get(MatchWinner, mid) is None:  # one set by hand stays
            session.add(MatchWinner(match_id=mid, player_id=side, source=SET_BY, created_at=datetime.now(UTC)))
    session.commit()


def stored_whole(session: Session, nexus_id: str) -> bool:
    """A finished tournament already stored as finished: nothing more to ask nexus about it."""
    info = session.get(TournamentInfo, tournament_id(nexus_id))
    return info is not None and info.is_finished


def sync_nexus(session: Session, client: NexusClient) -> NexusResult:
    """Every tournament on genshin.nexus's list that has begun: its new finished matches. A finished one stored as
    finished is skipped without asking for it; the character and weapon lists are asked for once, when needed."""
    result = NexusResult()
    catalog: Catalog | None = None
    for item in client.tournaments():
        if (item.get("status") or "").upper() in ("WAITING", "REGISTRATION", "DRAFT"):
            continue
        if is_done(item) and stored_whole(session, item["id"]):
            continue
        t = client.tournament(item["id"])
        if catalog is None:
            catalog = Catalog(session)
            catalog.learn(client.characters(), client.weapons())
        import_tournament(session, t, lambda m, t=t: client.games(t["id"], m["draftId"]), catalog, result=result)
    return result


def import_saved(session: Session, folder: Path) -> NexusResult:
    """A tournament saved by app.cli nexus-dump, replacing its matches."""
    t = json.loads((folder / "tournament.json").read_text())
    catalog = Catalog(session)
    catalog.learn(
        json.loads((folder / "characters.json").read_text()), json.loads((folder / "weapons.json").read_text())
    )

    def games_of(m):
        path = folder / f"games-{m['id']}.json"
        return json.loads(path.read_text()) if path.exists() else []

    return import_tournament(session, t, games_of, catalog, replace=True)


def running_tournaments(session: Session) -> list[dict]:
    """nexus's tournaments still being played, shaped like the tournament site's running list
    (sync.live_tournaments), so the home page's live tournaments show them beside the site's."""
    infos = session.exec(
        select(TournamentInfo).where(
            TournamentInfo.organizer_id.startswith(ORGANIZER_PREFIX),
            TournamentInfo.is_finished == False,  # noqa: E712
        )
    ).all()
    out = []
    for info in infos:
        t = session.get(Tournament, info.tournament_id)
        if t is None:
            continue
        first = session.exec(
            select(Match.created_at).where(Match.tournament_id == info.tournament_id).order_by(Match.created_at)
        ).first()
        out.append(
            {
                "_id": t.id,
                "title": t.title,
                "createdAt": first.isoformat() if first else None,
                "createdBy": info.organizer_id,
                "image": info.image,
                "links": json.loads(info.links) if info.links else [],
                "system": {"main": {"title": info.system}},
                "_titled": True,
            }
        )
    return out
