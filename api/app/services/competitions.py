"""The tournament site's newer kind of tournament ("competitions"), with its bracket on the site itself.

They live apart from the older ones: GET /competitions lists them, /competitions/<id> has the details,
/competitions/<id>/drafts the matches played in drafts and /bracket/tournaments/<id> the stages with every match,
its winner and the participants. Their ids are UUIDs, where the older tournaments' are 24 hex digits; the ids of
players, matches and drafts are the same as everywhere on the site.

Here each is put into the shapes the rest of the code already reads: a tournament as in the older list
(as_site_tournament), its matches as draft_sets/tournament gives them, and its bracket as Challonge's TournamentStore
(bracket_store), kept in the challongebracket table like the others. Unlike Challonge's, this bracket knows its
players by id and its matches by the site's own, so nothing in it is matched by names (challonge.Bracket.own).
"""

import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlmodel import Session, select

from ..models import ChallongeBracket, Tournament, TournamentPlayer
from .challonge import module_url
from .darte import API, SITE

log = logging.getLogger("gitv.competitions")

COMPETITION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
PAGE_SIZE = 100
FINISHED = {"completed", "finished", "archived"}
CANCELLED = {"cancelled", "canceled"}
# The older tournaments carry the sign, these the code
CURRENCY = {"RUB": "₽", "USD": "$", "EUR": "€"}


def is_competition(tournament_id: str) -> bool:
    return bool(COMPETITION_ID.fullmatch(tournament_id))


def page_url(competition_id: str) -> str:
    return f"{SITE}/tournaments/{competition_id}"


def _status(raw: dict) -> str:
    return (raw.get("status") or "").lower()


def started_at(c: dict) -> str | None:
    """When its matches begin: the Competition phase (registration and selection come first), else its start."""
    phases = c.get("phases") or []
    return next((p["start"] for p in phases if p.get("type") == "Competition" and p.get("start")), c.get("start"))


def is_running(c: dict, now: datetime | None = None) -> bool:
    """Its matches have begun and it isn't over. One still taking registrations isn't running yet. Organizers can open
    the Competition phase before its planned start: the phase the site says it's in counts as well as the date."""
    if _status(c) in FINISHED | CANCELLED:
        return False
    if c.get("activePhase") == "Competition":
        return True
    start = started_at(c)
    return bool(start) and datetime.fromisoformat(start) <= (now or datetime.now(UTC))


def as_site_tournament(c: dict) -> dict:
    """A competition in the shape of the older tournaments list's items. Its organizer comes with a name (_organizer),
    where the older ones only have an account to look up. A Challonge link is left out: the bracket is the site's."""
    organizer = next(iter(c.get("organizers") or []), {})
    finished = _status(c) in FINISHED
    return {
        "_id": c["id"],
        "title": c.get("name") or "",
        "system": {"main": {"title": c.get("draftSystemTitle")}},
        "createdBy": organizer.get("id"),
        "_organizer": organizer.get("name"),
        "isFinished": finished,
        "image": c.get("bannerUrl") or c.get("cardUrl"),
        "prize": c.get("prize"),
        "currency": CURRENCY.get(c.get("prizeCurrency"), c.get("prizeCurrency")),
        "links": [link for link in c.get("links") or [] if not module_url(link.get("url") or "")],
        "createdAt": started_at(c),
        # The planned end is all it has: the last change is nearer to the real one when it ended before that
        "finishedAt": min(filter(None, (c.get("end"), c.get("updatedAt"))), default=None) if finished else None,
    }


def _get(client: httpx.Client, path: str, **params):
    return client.get(f"{API}/{path}", params=params or None).raise_for_status().json()


def fetch_competitions(client: httpx.Client) -> list[dict]:
    """The site's whole list, as it gives it. ValueError when an answer isn't one."""
    items: list[dict] = []
    page = 1
    while True:
        data = _get(client, "competitions", status="all", limit=PAGE_SIZE, page=page)
        found = data.get("items") if isinstance(data, dict) else None
        if not isinstance(found, list) or any(not isinstance(c, dict) or not c.get("id") for c in found):
            raise ValueError("the list of competitions isn't in the expected shape")
        items += found
        if not found or len(items) >= (data.get("total") or 0):
            return items
        page += 1


def fetch_details(client: httpx.Client, c: dict) -> dict:
    """The competition with what the list leaves out (its links); as listed when the site doesn't give it."""
    try:
        return {**c, **_get(client, f"competitions/{c['id']}")}
    except (httpx.HTTPError, ValueError, TypeError) as e:
        log.warning("couldn't load the details of competition %s: %s", c["id"], e)
        return c


def running_competitions(client: httpx.Client) -> list[dict]:
    return [as_site_tournament(fetch_details(client, c)) for c in fetch_competitions(client) if is_running(c)]


def finished_competitions(client: httpx.Client) -> list[dict]:
    return [as_site_tournament(c) for c in fetch_competitions(client) if _status(c) in FINISHED]


def stored_competitions(client: httpx.Client, imported: set[str]) -> list[dict]:
    """The competitions already here, with their details."""
    return [as_site_tournament(fetch_details(client, c)) for c in fetch_competitions(client) if c["id"] in imported]


@dataclass
class Competition:
    matches: list[dict] = field(default_factory=list)  # as draft_sets/tournament gives them
    store: dict = field(default_factory=dict)  # the bracket, as TournamentStore
    participants: list[dict] = field(default_factory=list)


def fetch_competition(client: httpx.Client, competition_id: str) -> Competition:
    """Its matches and bracket. ValueError when an answer isn't in the expected shape."""
    bracket = _get(client, f"bracket/tournaments/{competition_id}")
    sets = _get(client, f"competitions/{competition_id}/drafts")
    try:
        return read_competition(bracket, sets)
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"the bracket or its drafts aren't in the expected shape: {e!r}") from e


def read_competition(bracket: dict, sets: list[dict]) -> Competition:
    decided = {
        m["id"]: any((m.get(side) or {}).get("result") == "win" for side in ("opponent1", "opponent2"))
        for stage in bracket.get("stages") or []
        for m in stage.get("matches") or []
    }
    matches = []
    for s in sets:
        # Drafts of a match no longer on the bracket (its stage was made anew) count for nothing
        if s.get("bracketMatchId") not in decided:
            continue
        drafts = s.get("drafts") or []
        if decided[s["bracketMatchId"]]:
            # Over, whatever was left unplayed: with no game played it's the bracket's match alone
            drafts = [d for d in drafts if d.get("status") == "FINISHED"]
            if not drafts:
                continue
        matches.append(
            {**s, "drafts": drafts, "tournament": {"_id": bracket["id"], "title": bracket.get("name") or ""}}
        )
    return Competition(matches, bracket_store(bracket, matches), bracket.get("participants") or [])


def _names(bracket: dict) -> dict[str, str]:
    """{player id: name}, two players of one name told apart: the bracket is kept by names."""
    names = {p["id"]: p.get("name") for p in bracket.get("participants") or []}
    for stage in bracket.get("stages") or []:
        for m in stage.get("matches") or []:
            for o in (m.get("opponent1") or {}, m.get("opponent2") or {}):
                if o.get("id") and not names.get(o["id"]):
                    names[o["id"]] = o.get("name")
    names = {pid: (name or "").strip() or pid for pid, name in names.items()}
    same = Counter(names.values())
    return {pid: f"{name} ({pid[-4:]})" if same[name] > 1 else name for pid, name in names.items()}


def _group_tables(stages: list[dict], names: dict[str, str]) -> list[dict]:
    """The tables of every round robin stage's groups that have players: as the site ranks them, or, for a group it
    gives no standings of, counted from its matches (then without points)."""
    tables = []
    for stage in stages:
        if stage.get("type") != "round_robin":
            continue
        groups = []
        for group in sorted(stage.get("groups") or [], key=lambda g: g["number"]):
            rows = [
                {
                    "name": names.get(r["id"]) or r.get("name") or r["id"],
                    "wins": r.get("wins") or 0,
                    "draws": r.get("draws") or 0,
                    "losses": r.get("losses") or 0,
                    "points": r.get("points"),
                    "rank": r.get("rank"),
                    "qualified": bool(r.get("qualified")),
                }
                for r in stage.get("standings") or []
                if r.get("groupId") == group["id"] and r.get("id")
            ]
            if not rows:
                counted: dict[str, Counter] = {}
                for m in stage.get("matches") or []:
                    if m.get("groupId") != group["id"]:
                        continue
                    for o in (m.get("opponent1") or {}, m.get("opponent2") or {}):
                        if o.get("id"):
                            counted.setdefault(o["id"], Counter())[o.get("result")] += 1
                rows = [
                    {
                        "name": names[pid],
                        "wins": n["win"],
                        "draws": n["draw"],
                        "losses": n["loss"],
                        "points": None,
                        "rank": None,
                        "qualified": False,
                    }
                    for pid, n in counted.items()
                ]
            # Ranked ones first, by rank; the rest by their record
            rows.sort(key=lambda r: (r["rank"] is None, r["rank"] or 0, -r["wins"], r["losses"], r["name"].lower()))
            if rows:
                groups.append({"number": group["number"], "rows": rows})
        if groups:
            finished = _status(stage) in FINISHED
            tables.append({"stage": stage.get("name") or "", "finished": finished, "groups": groups})
    return tables


def bracket_store(bracket: dict, matches: list[dict]) -> dict:
    """The bracket in the shape of Challonge's TournamentStore. The last elimination stage is the bracket itself; every
    stage before it, and round robins, are its groups. Rounds are Challonge's: 1, 2, ... for the upper side with the
    grand final after them, -1, -2, ... for the lower one. Added to that shape: the players' ids by their names
    ("player_ids"), the site's own matches of each bracket match ("site_matches") and the groups' tables
    ("group_tables")."""
    names = _names(bracket)
    stages = sorted(bracket.get("stages") or [], key=lambda s: s.get("number") or 0)
    site_matches: dict[str, list[str]] = defaultdict(list)
    for m in matches:
        site_matches[m["bracketMatchId"]].append(m["_id"])

    def convert(m: dict, stage: dict, round_no: int) -> dict:
        sides = [m.get("opponent1") or {}, m.get("opponent2") or {}]
        won = [o.get("result") == "win" for o in sides]
        ids = [o.get("id") for o in sides]
        # Games won; where nobody entered them (0:0), the total times
        scores = next(
            (
                [o[key] for o in sides]
                for key in ("score", "time")
                if all(isinstance(o.get(key), int | float) for o in sides) and any(o[key] for o in sides)
            ),
            [],
        )
        return {
            # Unique in the tournament and in playing order; the site numbers each stage's matches from 1
            "id": (stage.get("number") or 0) * 10000 + (m.get("displayNumber") or 0),
            "round": round_no,
            "state": "complete" if any(won) else "open",
            "player1": {"id": ids[0], "display_name": names[ids[0]]} if ids[0] else None,
            "player2": {"id": ids[1], "display_name": names[ids[1]]} if ids[1] else None,
            "winner_id": ids[won.index(True)] if any(won) else None,
            "loser_id": ids[1 - won.index(True)] if any(won) else None,
            "scores": scores,
            "underway_at": m.get("scheduledAt"),
            "forfeited": any(o.get("forfeit") for o in sides),
            "site_matches": site_matches.get(m["id"], []),
        }

    def by_round(converted: list[dict]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for m in sorted(converted, key=lambda m: (m["round"], m["id"])):
            out.setdefault(str(m["round"]), []).append(m)
        return out

    final = stages[-1] if stages and (stages[-1].get("type") or "").endswith("_elimination") else None
    double = bool(final) and final["type"] == "double_elimination"
    main: list[dict] = []
    third = None
    groups = []
    for stage in stages:
        number_of = {g["id"]: g["number"] for g in stage.get("groups") or []}
        rounds = {r["id"]: r["number"] for r in stage.get("rounds") or []}
        by_group: dict[int, list[tuple[dict, int]]] = defaultdict(list)
        for m in stage.get("matches") or []:
            by_group[number_of[m["groupId"]]].append((m, rounds[m["roundId"]]))
        upper = max((r for _, r in by_group.get(1, [])), default=0)
        for number, found in sorted(by_group.items()):
            if stage is final and number == 1:
                main += [convert(m, stage, r) for m, r in found]
            elif stage is final and double and number == 2:
                main += [convert(m, stage, -r) for m, r in found]
            elif stage is final and double and number == 3:
                main += [convert(m, stage, upper + r) for m, r in found]
            elif stage is final and not double and number == 2 and len(found) == 1:
                third = convert(found[0][0], stage, upper)
            else:
                name = f"{stage.get('name') or stage.get('number')} · {number}"
                groups.append({"name": name, "matches_by_round": by_round([convert(m, stage, r) for m, r in found])})
    if _status(bracket) in FINISHED:
        state = "complete"
    else:
        state = "awaiting_review" if final and _status(final) in FINISHED else "underway"
    return {
        "tournament": {
            "id": None,
            "name": bracket.get("name"),
            "url": page_url(bracket["id"]),
            "state": state,
            "tournament_type": final["type"].replace("_", " ") if final else "round robin",
        },
        "matches_by_round": by_round(main),
        "third_place_match": third,
        "groups": groups,
        "group_tables": _group_tables(stages, names),
        "player_ids": {name: pid for pid, name in names.items()},
        "source": "competition",
    }


def save_bracket(session: Session, competition_id: str, competition: Competition) -> bool:
    """Keeps its bracket and its participants' Discord names, once the tournament is here (its first match brings it).
    An unchanged bracket leaves its row alone: a new date would have all the statistics rebuilt."""
    if session.get(Tournament, competition_id) is None:
        return False
    known = {
        p.user_id: p
        for p in session.exec(select(TournamentPlayer).where(TournamentPlayer.tournament_id == competition_id))
    }
    for p in competition.participants:
        old = known.get(p["id"])
        if not old or (old.discord_name, old.full_name) != (p.get("discordName"), p.get("name")):
            session.merge(
                TournamentPlayer(
                    tournament_id=competition_id,
                    user_id=p["id"],
                    discord_name=p.get("discordName"),
                    full_name=p.get("name"),
                )
            )
    raw = json.dumps(competition.store, ensure_ascii=False)
    row = session.get(ChallongeBracket, competition_id)
    changed = row is None or row.raw != raw
    if changed:
        session.merge(
            ChallongeBracket(
                tournament_id=competition_id,
                url=page_url(competition_id),
                state=competition.store["tournament"]["state"],
                tournament_type=competition.store["tournament"]["tournament_type"],
                raw=raw,
                fetched_at=datetime.now(UTC),
            )
        )
    session.commit()
    return changed
