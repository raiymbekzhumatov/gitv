"""Aspig's tournaments from aspig.gg (services/aspig.py reads its API), stored like the tournament site's own.

Each stage of an aspig tournament is a site tournament "aspig-<tournament id>-<stage id>", titled "<name>: Swiss"
(or the stage's own name), so a Swiss round gets no places (match_checks.GROUP_STAGE). Its organizer is Aspig.

A match counts once aspig validated it (status "validated"; a pending one isn't over):
- played: a Match "aspig-<tournament>-<match>" with a draft (game) per game: both players with their room times
  (a room's total: its time plus the seconds lost to retries, 600 for a room not cleared, as aspig counts them),
  their teams with constellations, both boxes as rosters, and the draft's bans and picks in order (the joker bans as
  PREBAN). A game goes to the lower time and the match to the lower total, aspig's own rule; a room of 500 s or more
  is a technical defeat in that game (ADA's rule, match_checks.aspig_technical_game).
- a forfeit ("forfeit1": player 1 didn't play): a technical win without games, stored as a LiveMatchResult set by
  "aspig.gg", counted like a forfeit marked on Challonge (match records, head-to-heads, Elo).
- a bye: left out.

Players are tied to the site's by name (the draft's username, the Discord display name, then the Discord username),
as for Challonge brackets; one never tied keeps their name and shows up among the unresolved. Characters are tied
by English name (and a few French or old ones, ALIASES); the Traveler by element.

Matches already stored are kept as they are, so a sync fetches the drafts of new matches only; importing saved
files (app.cli import-aspig --json) replaces the tournament's matches.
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
from .aspig import PREFIX, AspigClient
from .challonge import normalize
from .manual_results import apply_manual_results
from .match_checks import UNKNOWN_CONSTELLATION
from .player_names import known_players, merges

SITE = "https://aspig.gg"
ORGANIZER_ID = "aspig"
ORGANIZER = "Aspig"
# Aspig's tournaments' banner (web/public/banners); the data page's banners for the organizer "aspig" override it
BANNER = "/banners/aspig.png"
SET_BY = "aspig.gg"
STAGE_TITLES = {"swiss": "Swiss", "groups": "Groups", "group": "Groups"}
# aspig's names (French, or older English ones) -> the site's English name
ALIASES = {
    "scaramouche": "wanderer",
    "shogunraiden": "raidenshogun",
    "thomas": "thoma",
    "rosalia": "rosaria",
}
TRAVELER = re.compile(r"^(voyageur|traveler|voyageuse)\b", re.IGNORECASE)
ELEMENTS = {"anemo": 11, "cryo": 12, "dendro": 13, "electro": 14, "geo": 15, "hydro": 16, "pyro": 17}


def key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def match_id(tid, mid) -> str:
    return f"{PREFIX}{tid}-{mid}"


def stage_tournament_id(tid, stage_id) -> str:
    return f"{PREFIX}{tid}-{stage_id}"


def when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value).astimezone(UTC) if value else None


class Characters:
    """aspig's character (name, element) -> the site's agent id."""

    def __init__(self, session: Session):
        self.by_name: dict[str, str] = {}
        self.travelers: dict[int, str] = {}
        for a in sorted(session.exec(select(Agent)), key=lambda a: a.id):
            if not a.name_en:
                continue
            self.by_name.setdefault(key(a.name_en), a.id)
            if re.fullmatch(r"[A-Z]MC", a.name_en) and a.attribute:
                self.travelers.setdefault(a.attribute, a.id)
        self.unknown: set[str] = set()

    def known(self, name: str) -> bool:
        """Whether a name aspig wrote is tied to a character (the Traveler always is)."""
        k = key(name)
        return bool(TRAVELER.match(name)) or ALIASES.get(k, k) in self.by_name

    def __call__(self, name: str, element: str | None) -> str | None:
        if TRAVELER.match(name):
            agent = self.travelers.get(ELEMENTS.get((element or "").lower(), 0))
        else:
            k = key(name)
            agent = self.by_name.get(ALIASES.get(k, k))
        if agent is None:
            self.unknown.add(name)
        return agent


@dataclass
class AspigResult:
    tournaments: list[str] = field(default_factory=list)  # site tournament ids
    matches: int = 0  # played matches stored now
    forfeits: int = 0
    updated: int = 0  # stored before, changed on aspig since, stored again
    removed: int = 0  # stored before, no longer validated on aspig
    skipped: int = 0  # pending, byes
    unknown_players: set[str] = field(default_factory=set)
    unknown_characters: set[str] = field(default_factory=set)


def participant_names(p: dict) -> list[str]:
    """A participant's names to tie them by, the likeliest first."""
    user = p.get("user") or {}
    return [n for n in (user.get("discordGlobalName"), p.get("discordUsername")) if n]


def store_tournament(session: Session, t: dict) -> dict[int, str]:
    """The tournament's stages as site tournaments with their organizer; {stage id: site tournament id}. A stage
    deleted on the data page (IgnoredTournament) is left out, so it doesn't come back."""
    stages = {}
    finished = t.get("status") == "finished"
    ignored = set(session.exec(select(IgnoredTournament.tournament_id)))
    for stage in t.get("stages") or []:
        sid = stage_tournament_id(t["id"], stage["id"])
        if sid in ignored:
            continue
        label = STAGE_TITLES.get((stage.get("type") or "").lower()) or stage.get("name") or ""
        title = f"{t['name']}: {label}" if label else t["name"]
        # aspig's names as they are (ADA 5): only a title set by hand on the data page replaces them
        by_hand = site_settings.load(session).tournament_titles.get(sid) or {}
        session.merge(Tournament(id=sid, title=by_hand.get("title") or title))
        info = session.get(TournamentInfo, sid) or TournamentInfo(tournament_id=sid)
        info.organizer_id, info.organizer_name = ORGANIZER_ID, ORGANIZER
        info.image = info.image or BANNER
        info.system = f"aspig {stage.get('type') or ''}".strip()
        rounds = stage.get("rounds") or []
        stage_done = finished or (
            len(rounds) >= (stage.get("roundsCount") or 0) and all(r.get("finished") for r in rounds)
        )
        if stage_done and not info.is_finished:
            info.finished_at = max(
                (w for r in rounds for m in r["matches"] if (w := when(m.get("validatedAt")))), default=None
            )
        info.is_finished = stage_done
        info.links = json.dumps([{"kind": "site", "url": f"{SITE}/tournament/{t['id']}"}])
        session.add(info)
        stages[stage["id"]] = sid
    return stages


def drop(session: Session, mids: list[str]) -> None:
    """These matches as aspig gave them: played ones with their games, forfeits, and the winners aspig set. Times
    corrected by hand (GameResult) stay, to go back into the games when they're stored again."""
    if not mids:
        return
    drafts = select(MatchDraft.id).where(MatchDraft.match_id.in_(mids))
    session.exec(delete(MatchPick).where(MatchPick.draft_id.in_(drafts)))
    for table in (DraftAction, MatchPlayer, DraftState, MatchDraft):
        session.exec(delete(table).where(table.match_id.in_(mids)))
    session.exec(delete(MatchWinner).where(MatchWinner.match_id.in_(mids), MatchWinner.source == SET_BY))
    session.exec(delete(Match).where(Match.id.in_(mids)))
    session.exec(delete(LiveMatchResult).where(LiveMatchResult.id.in_(mids), LiveMatchResult.set_by == SET_BY))


def fingerprint(m: dict) -> str:
    """What a match's import depends on, as aspig gives it: a different one means aspig changed it (a result or a
    time corrected, a dispute, other drafts tied to it)."""
    data = {k: m.get(k) for k in ("status", "result", "times", "total1", "total2", "draftGames")}
    data["players"] = [(m.get(p) or {}).get("discordId") for p in ("player1", "player2")]
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def kind_of(m: dict) -> str | None:
    """How a match counts (see the module): "played", "forfeit", or None (not validated, a bye)."""
    if m.get("status") != "validated" or m.get("result") == "bye" or not m.get("player2"):
        return None
    if (m.get("result") or "").startswith("forfeit"):
        return "forfeit"
    if m.get("result") in ("player1", "player2") and m.get("times"):
        return "played"
    return None


def import_tournament(
    session: Session, t: dict, drafts_of, replace: bool = False, result: AspigResult | None = None
) -> AspigResult:
    """Stores tournament t (GET /tournament/<id>); drafts_of(match id) gives a match's GET .../drafts, asked only for
    the matches stored now. A match stored before stays as it is while aspig gives it the same (fingerprint); one
    aspig changed is stored again, and one no longer validated is removed. replace stores every match again."""
    from .rosters import build_rosters
    from .stats import snapshot

    result = result or AspigResult()
    stages = store_tournament(session, t)
    result.tournaments += list(stages.values())
    tids = list(stages.values())
    prints = {
        mid: json.loads(raw).get("fingerprint")
        for mid, raw in session.exec(select(Match.id, Match.raw).where(Match.tournament_id.in_(tids)))
    }
    forfeits = {
        r.id: fingerprint_of_forfeit(r)
        for r in session.exec(
            select(LiveMatchResult).where(LiveMatchResult.tournament_id.in_(tids), LiveMatchResult.set_by == SET_BY)
        )
    }
    names = known_players(session, snapshot(session, fresh=True))
    chars = Characters(session)
    expected: dict[str, tuple[str | None, str]] = {}  # match -> its winner (player id, name), aspig's result
    changed = False
    for stage in t.get("stages") or []:
        if stage["id"] not in stages:
            continue
        tid = stages[stage["id"]]
        for rnd in stage.get("rounds") or []:
            for m in rnd["matches"]:
                mid = match_id(t["id"], m["id"])
                kind = kind_of(m)
                stored = mid in prints or mid in forfeits
                if kind is None:
                    result.skipped += 1
                    if stored:  # validated before, no longer (a dispute reopened it)
                        drop(session, [mid])
                        result.removed += 1
                        changed = True
                    continue
                players = [m["player1"], m["player2"]]
                shown = [shown_name(p) for p in players]
                if stored and not replace:
                    if kind == "played" and prints.get(mid) == fingerprint(m):
                        continue
                    if kind == "forfeit" and forfeits.get(mid) == (shown[0], shown[1], m["result"]):
                        continue
                if stored:
                    drop(session, [mid])
                    result.updated += 1
                changed = True
                drafts = drafts_of(m["id"]) if kind == "played" else {}
                # The draft's username (often the name they're known under here) first, by Discord id
                usernames = {
                    dp.get("discordId"): dp["username"]
                    for g in (drafts or {}).get("games") or []
                    for dp in (g.get("draft") or {}).get("players") or []
                    if dp.get("username")
                }
                # One name per person across the tournament (their Discord one): a player not tied to one is
                # counted under it, so the draft's username, which differs from match to match, only helps tie them
                ids = [tie(p, usernames.get(p.get("discordId")), names, result) for p in players]
                if kind == "forfeit":
                    add_forfeit(session, tid, mid, m, shown, ids)
                    result.forfeits += 1
                else:
                    add_match(session, tid, mid, m, rnd, players, shown, ids, drafts, chars)
                    w = 0 if m["result"] == "player1" else 1
                    expected[mid] = (ids[w], shown[w])
                    result.matches += 1
    result.unknown_characters |= chars.unknown
    session.commit()
    if changed:
        # Times corrected by hand on the match page (GameResult) go back into the games stored again
        apply_manual_results(session)
        build_rosters(session, tournaments=set(tids))
    settle_winners(session, expected)
    return result


def fingerprint_of_forfeit(r: LiveMatchResult) -> tuple[str, str, str]:
    """A stored forfeit as (player 1's name, player 2's, aspig's result), to tell whether aspig still gives it so."""
    won_by_2 = r.winner_id in (r.player2_id, f"?{r.player2_name}") and r.winner_id is not None
    return (r.player1_name, r.player2_name, "forfeit1" if won_by_2 else "forfeit2")


def settle_winners(session: Session, expected: dict[str, tuple[str | None, str]]) -> None:
    """aspig's validated result decides: where the site's rule (the lower total time) gives none or another winner,
    e.g. a room time never entered (0), aspig's winner is set (MatchWinner, source "aspig.gg"), as one set by hand
    would be. A side is a player id, or the name of a player not tied to one (player_names.player_key)."""
    from .stats import snapshot

    if not expected:
        return
    snap = snapshot(session, fresh=True)
    merged = merges(session)
    for mid, (pid, name) in expected.items():
        side = merged.get(pid, pid) if pid else name
        o = snap.outcomes.get(mid)
        if o is not None and o.decided and o.winner == side:
            continue
        if session.get(MatchWinner, mid) is None:  # one set by hand stays
            session.add(MatchWinner(match_id=mid, player_id=side, source=SET_BY, created_at=datetime.now(UTC)))
    session.commit()


def tie(p: dict, username: str | None, names: dict[str, str], result: AspigResult) -> str | None:
    for name in ([username] if username else []) + participant_names(p):
        if pid := names.get(normalize(name)):
            return pid
    result.unknown_players.add(username or shown_name(p))
    return None


def shown_name(p: dict) -> str:
    return next(iter(participant_names(p)), str(p.get("id")))


def add_forfeit(session: Session, tid: str, mid: str, m: dict, shown: list[str], ids: list) -> None:
    """A technical win (see the module): the winner as a player id, or "?<name>" for one not tied to a player, which
    is how the statistics name such a side (snapshot.add_hand_results)."""
    loser = 0 if m["result"] == "forfeit1" else 1
    winner = 1 - loser
    at = when(m.get("validatedAt")) or when(m.get("submittedAt")) or datetime.now(UTC)
    session.add(
        LiveMatchResult(
            id=mid,
            tournament_id=tid,
            created_at=at,
            player1_id=ids[0],
            player1_name=shown[0],
            player2_id=ids[1],
            player2_name=shown[1],
            winner_id=ids[winner] or f"?{shown[winner]}",
            set_by=SET_BY,
            set_at=at,
        )
    )


def roster(box: dict, chars: Characters, unknown: list[str] | None = None) -> dict:
    """A draft box as a draft socket roster (characters not owned left out); names the catalog lacks go to unknown."""
    agents = []
    for c in box.get("characters") or []:
        if c.get("constellation") is None or c["constellation"] < 0:
            continue
        agent = chars(c["name"], c.get("element"))
        if agent is None and unknown is not None and c["name"] not in unknown:
            unknown.append(c["name"])
        if agent:
            level = {"level": c["lvl"]} if c.get("lvl") else {}
            agents.append({"agent": agent, "mindscape": c["constellation"], **level})
    agents.sort(key=lambda a: a["agent"])
    return {"hash": hashlib.sha1(json.dumps(agents).encode()).hexdigest()[:16], "agents": agents}


def add_match(
    session: Session,
    tid: str,
    mid: str,
    m: dict,
    rnd: dict,
    players: list[dict],
    shown: list[str],
    ids: list,
    drafts: dict,
    chars: Characters,
) -> None:
    """A played match (see the module). shown: each side's name, the same in every game, so a player not tied to
    one is still one side of the match."""
    games = {g["game"]: g.get("draft") for g in (drafts or {}).get("games") or []}
    times = [m["times"].get("player1") or [], m["times"].get("player2") or []]
    first = next((d for d in games.values() if d), None)
    created = (first and when(first.get("createdAt"))) or when(m.get("submittedAt")) or when(m.get("validatedAt"))
    session.add(
        Match(
            id=mid,
            tournament_id=tid,
            system_title="aspig",
            free_restarts=None,
            paid_restarts=None,
            created_at=created,
            raw=json.dumps(
                {
                    "source": f"{SITE}/tournament/{mid.removeprefix(PREFIX).split('-')[0]}",
                    "aspig": m["id"],
                    "round": rnd.get("number"),
                    "result": m.get("result"),
                    "totals": [m.get("total1"), m.get("total2")],
                    "discord": m.get("discordChannelUrl"),
                    "fingerprint": fingerprint(m),
                },
                ensure_ascii=False,
            ),
        )
    )
    discord_slot = {p.get("discordId"): slot for slot, p in enumerate(players)}
    for game_no in range(1, max(len(times[0]), len(times[1])) + 1):
        draft = games.get(game_no)
        draft_id = f"{PREFIX}d{draft['id']}" if draft else f"{mid}-g{game_no}"
        # The draft's team 1 / 2 -> the match's player 1 / 2, by Discord id
        team_slot = {}
        for dp in (draft or {}).get("players") or []:
            if dp.get("discordId") in discord_slot:
                team_slot[dp["team"]] = discord_slot[dp["discordId"]]
        if len(team_slot) != 2:
            team_slot = {1: 0, 2: 1}
        sequence = (draft or {}).get("sequence") or []
        first_pick = next((s for s in sequence if s.get("action") == "pick"), None)
        session.add(
            MatchDraft(
                id=draft_id,
                match_id=mid,
                game_no=game_no,
                status="FINISHED",
                first_pick_slot=team_slot.get(first_pick["team"]) if first_pick else None,
            )
        )
        state_players: list[dict] = [{}, {}]
        for slot in (0, 1):
            rooms = times[slot][game_no - 1] if game_no <= len(times[slot]) else []
            team = next((t for t, s in team_slot.items() if s == slot), slot + 1)
            session.add(
                MatchPlayer(
                    draft_id=draft_id,
                    match_id=mid,
                    slot=slot,
                    user_id=ids[slot],
                    full_name=shown[slot],
                    prebans=len((draft or {}).get(f"jokerBansTeam{team}") or []),
                    restarts=sum(len(r.get("retries") or []) for r in rooms),
                    clear_time=sum(r.get("total") or 0 for r in rooms),
                )
            )
            state_players[slot] = {
                "fullName": shown[slot],
                **{f"clearTimeRoom{i + 1}": r.get("total") for i, r in enumerate(rooms)},
            }
        state = DraftState(
            draft_id=draft_id,
            match_id=mid,
            status="FINISHED",
            # When its draft began; when the game ended aspig doesn't say (only when the whole match was reported)
            started_at=when((draft or {}).get("createdAt")),
            raw=json.dumps(
                {"players": state_players, "aspig": compact(draft), "aspigSlots": team_slot}, ensure_ascii=False
            ),
        )
        session.add(state)
        session.flush()
        write_characters(session, state, chars)


def compact(draft: dict | None) -> dict | None:
    """aspig's draft as kept in draftstate.raw, to tie its characters again later (write_characters): all of it but
    the boxes' characters not owned, the bulk of it."""
    if not draft:
        return None
    out = dict(draft)
    out["players"] = [
        {
            **p,
            "box": {
                "characters": [
                    c
                    for c in (p.get("box") or {}).get("characters") or []
                    if c.get("constellation") is not None and c["constellation"] >= 0
                ]
            },
        }
        for p in draft.get("players") or []
    ]
    return out


def write_characters(session: Session, state: DraftState, chars: Characters) -> list[str]:
    """A game's picks, bans (joker bans as PREBAN) and both boxes as rosters, from the aspig draft kept in its
    draftstate.raw, in place of what it had. A character the catalog doesn't know is left out and named in the raw's
    "unknownCharacters", so it's written once the catalog has it (repair_characters). Returns those names."""
    raw = json.loads(state.raw)
    draft = raw.get("aspig") or {}
    team_slot = {int(t): s for t, s in (raw.get("aspigSlots") or {}).items()}
    draft_id, mid = state.draft_id, state.match_id
    session.exec(delete(MatchPick).where(MatchPick.draft_id == draft_id))
    session.exec(delete(DraftAction).where(DraftAction.draft_id == draft_id))
    players = {p.slot: p for p in session.exec(select(MatchPlayer).where(MatchPlayer.draft_id == draft_id))}
    unknown: list[str] = []

    def agent(c: dict) -> str | None:
        found = chars(c["name"], c.get("element"))
        if found is None and c["name"] not in unknown:
            unknown.append(c["name"])
        return found

    rosters = {
        team_slot[dp["team"]]: roster(dp.get("box") or {}, chars, unknown)
        for dp in draft.get("players") or []
        if dp.get("team") in team_slot
    }
    for team, slot in team_slot.items():
        player = players.get(slot)
        if player is None:
            continue
        for position, c in enumerate(draft.get(f"picksTeam{team}") or []):
            if (a := agent(c)) is None:
                continue
            cons = c.get(f"p{team}Constellation")
            session.add(
                MatchPick(
                    player_id=player.id,
                    draft_id=draft_id,
                    position=position,
                    agent_id=a,
                    agent_mindscape=UNKNOWN_CONSTELLATION if cons is None else cons,
                )
            )
    seq = 0
    for team in (1, 2):
        for c in draft.get(f"jokerBansTeam{team}") or []:
            seq += 1
            session.add(
                DraftAction(
                    draft_id=draft_id, match_id=mid, seq=seq, slot=team_slot.get(team), type="PREBAN", agent_id=agent(c)
                )
            )
    for step in sorted(draft.get("sequence") or [], key=lambda x: x.get("order") or 0):
        seq += 1
        session.add(
            DraftAction(
                draft_id=draft_id,
                match_id=mid,
                seq=seq,
                slot=team_slot.get(step.get("team")),
                type=(step.get("action") or "").upper(),
                agent_id=agent(step) if step.get("name") else None,
            )
        )
    for slot, player in enumerate(raw.get("players") or []):
        if slot in rosters:
            player["roster"] = rosters[slot]
    if unknown:
        raw["unknownCharacters"] = unknown
    else:
        raw.pop("unknownCharacters", None)
    state.raw = json.dumps(raw, ensure_ascii=False)
    session.add(state)
    return unknown


def repair_characters(session: Session) -> int:
    """Writes again the games of aspig's matches that named characters the catalog didn't know then, now that it knows
    some of them (a new character the catalog gained since). Returns how many games changed."""
    from .rosters import build_rosters

    chars = Characters(session)
    fixed: set[str] = set()  # the matches of the games written again
    games = 0
    states = session.exec(
        select(DraftState).where(DraftState.match_id.startswith(PREFIX), DraftState.raw.contains("unknownCharacters"))
    ).all()
    for state in states:
        names = json.loads(state.raw).get("unknownCharacters") or []
        if any(chars.known(n) for n in names):
            before = len(names)
            if len(write_characters(session, state, chars)) < before:
                fixed.add(state.match_id)
                games += 1
    session.commit()
    if fixed:
        build_rosters(session, tournaments=set(session.exec(select(Match.tournament_id).where(Match.id.in_(fixed)))))
    return games


def sync_aspig(session: Session, client: AspigClient) -> AspigResult:
    """Every tournament on aspig.gg's list that has begun: its new validated matches."""
    result = AspigResult()
    for item in client.get("tournaments"):
        if not item.get("matchesPlayed"):
            continue
        t = client.tournament(item["id"])
        import_tournament(session, t, client.match_drafts, result=result)
    return result


def import_saved(session: Session, folder: Path) -> AspigResult:
    """A tournament saved by app.cli aspig-dump (tournament.json, drafts-<match>.json), replacing its matches."""
    t = json.loads((folder / "tournament.json").read_text())

    def drafts_of(m):
        path = folder / f"drafts-{m}.json"
        return json.loads(path.read_text()) if path.exists() else {}

    return import_tournament(session, t, drafts_of, replace=True)


def running_tournaments(session: Session) -> list[dict]:
    """Aspig's stages still being played, shaped like the tournament site's running list (sync.live_tournaments), so
    the home page's live tournaments and banners show them beside the site's."""
    infos = session.exec(
        select(TournamentInfo).where(TournamentInfo.organizer_id == ORGANIZER_ID, TournamentInfo.is_finished == False)  # noqa: E712
    ).all()
    out = []
    for info in infos:
        t = session.get(Tournament, info.tournament_id)
        first = session.exec(
            select(Match.created_at).where(Match.tournament_id == info.tournament_id).order_by(Match.created_at)
        ).first()
        if t is None:
            continue
        out.append(
            {
                "_id": t.id,
                "title": t.title,
                "createdAt": first.isoformat() if first else None,
                "createdBy": ORGANIZER_ID,
                "image": info.image,
                "links": json.loads(info.links) if info.links else [],
                "system": {"main": {"title": info.system}},
                "_titled": True,  # its title is final (ADA 5): not tidied again like the site's
            }
        )
    return out
