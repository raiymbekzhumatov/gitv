"""Tournament results from Challonge, the first source for who won a match and who finished where.

Organizers run brackets on Challonge and link them from the tournament on the site. Challonge's pages and their
JSON are behind a bot check, which is not to be got around, so brackets come from its official API (v1, with the
key in CHALLONGE_API_KEY; fetch_store). The answer is kept in the shape of the TournamentStore the public embed page
(<bracket>/module) used to carry, the one the brackets stored before were read from, so old and new read the same
(store_from_api). Each tournament's bracket is fetched once, after it finished (fetch_challonge, run by sync for new
tournaments; the live poll reads running ones until their final has a winner), and kept in the challongebracket table.

Challonge knows players by the name they signed up with, often their Discord name, so names are matched to
the site's players by any nickname they played under or their Discord name (from the tournament's
participants list on the site, fetched with the bracket), ignoring case, spaces and punctuation.
"""

import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlmodel import Session, select

from ..config import settings
from ..models import (
    ChallongeAlias,
    ChallongeBracket,
    ChallongeTournament,
    PlayerMerge,
    TournamentInfo,
    TournamentPlayer,
)
from .darte import API

log = logging.getLogger("gitv.challonge")


class HideKey(logging.Filter):
    """httpx logs every request's URL, and Challonge's API key rides in it (api_key): masked before it reaches a log."""

    def filter(self, record: logging.LogRecord) -> bool:
        key = settings.challonge_api_key
        if key and key in record.getMessage():
            record.msg, record.args = record.getMessage().replace(key, "***"), None
        return True


logging.getLogger("httpx").addFilter(HideKey())

STORE_MARKER = "window._initialStoreState['TournamentStore'] = "
HEADERS = {"User-Agent": "Mozilla/5.0 (GITV stats)"}
# A finished bracket: finalized, or all played and only waiting for the organizer to finalize it.
FINISHED_STATES = ("complete", "awaiting_review")
# Between two Challonge pages, so a batch of brackets doesn't come in a burst.
PAUSE = 2.0
# Challonge's official API (v1): a tournament with its participants and matches
CHALLONGE_API = "https://api.challonge.com/v1/tournaments/{id}.json"
# Communities whose brackets have plain links (challonge.com/<slug>) the API answers with 404: it knows them only as
# "<community's identifier>-<slug>". The identifier isn't in the link or the API's answers; it's in the bracket page's
# source ("community_summary" ... "identifier"). Tried in turn after a 404 (fetch_store).
COMMUNITIES = ("d7c0cdaf265755bc0f6df2fc",)  # Abyss Cup (challonge.com/communities/abyss-cup)
# Challonge's free plan allows 500 API requests a month (more get 429). Each bracket is one request; the count is kept
# per calendar month (UTC) in USAGE_FILE, shared by the API and the worker beside it. A running tournament's bracket
# and the stream's are asked for at most once per LIVE_REFRESH (asked_recently, the cache in fetch_store), and only
# while the month has used fewer than LIVE_BUDGET, so finished tournaments always have the rest (up to BUDGET).
USAGE_FILE = Path(__file__).resolve().parents[2] / ".challonge-usage.json"
BUDGET = 480
LIVE_BUDGET = 380
LIVE_REFRESH = timedelta(hours=1)
# A finished tournament whose bracket the organizer left unfinished is asked for again, hourly at most, this long
REFETCH_FOR = timedelta(days=14)
# Brackets this process has fetched lately: {api id: (when, store)}
_cache: dict[str, tuple[datetime, dict]] = {}
# The ids the API knew community brackets by, so the next time takes one request: {api id of the link: that id}
_community_ids: dict[str, str] = {}
# Two scores of a set: "3-1", "-1-2" (a negative score)
SET_SCORE = re.compile(r"^\s*(-?\d+)\s*-\s*(-?\d+)\s*$")
# Path prefixes for Challonge's translations: challonge.com/ru/<slug>.
LOCALE = re.compile(r"^[a-z]{2}(-[a-z]{2})?$", re.IGNORECASE)


def module_url(url: str) -> str | None:
    """The embed page of a Challonge bracket link (challonge.com/<slug>, challonge.com/ru/<slug>,
    <community>.challonge.com/<slug>), or None for anything else."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if not (host == "challonge.com" or host.endswith(".challonge.com")):
        return None
    path = [p for p in parts.path.split("/") if p]
    if path and path[-1] == "module":
        path.pop()
    if len(path) > 1 and LOCALE.match(path[0]):
        path.pop(0)
    if len(path) != 1:
        return None
    return f"https://{host}/{path[0]}/module"


def api_id(url: str) -> str:
    """The bracket's id in Challonge's API: challonge.com/ru/afc_fast_5 -> afc_fast_5; <community>.challonge.com/x ->
    community-x. ValueError for a link that isn't a bracket."""
    module = module_url(url)
    if module is None:
        raise ValueError(f"not a Challonge bracket link: {url}")
    host, slug = re.match(r"https://([^/]+)/([^/]+)/module$", module).groups()
    sub = host.removesuffix("challonge.com").rstrip(".")
    return f"{sub}-{slug}" if sub else slug


def _scores(csv: str | None) -> list[int]:
    """A match's score from the API's scores_csv: "3-1" -> [3, 1]; several sets ("3-1,1-3,3-0") -> sets won."""
    sets = [SET_SCORE.match(part) for part in (csv or "").split(",") if part.strip()]
    sets = [(int(m.group(1)), int(m.group(2))) for m in sets if m]
    if len(sets) == 1:
        return list(sets[0])
    if not sets:
        return []
    return [sum(a > b for a, b in sets), sum(b > a for a, b in sets)]


def store_from_api(answer: dict) -> dict:
    """Challonge's API answer for a tournament (with its participants and matches) in the shape of the embed page's
    TournamentStore, which everything reading a bracket goes by: the tournament, the matches by round (the final
    stage's), the third-place match apart, and a two-stage tournament's groups (named A, B, ... in Challonge's
    order)."""
    t = answer.get("tournament") or {}
    names: dict[int, str] = {}
    for item in t.get("participants") or []:
        p = item.get("participant") or item
        name = (p.get("display_name") or p.get("name") or p.get("username") or "").strip()
        for pid in [p.get("id"), *(p.get("group_player_ids") or [])]:
            if pid is not None and name:
                names[pid] = name
    raw = [item.get("match") or item for item in t.get("matches") or []]
    identifiers = {m.get("id"): m.get("identifier") for m in raw}
    single = t.get("tournament_type") == "single elimination"

    def side(pid: int | None) -> dict | None:
        return {"id": pid, "display_name": names[pid]} if pid in names else None

    def convert(m: dict) -> dict:
        return {
            "id": m.get("id"),
            "round": m.get("round") or 0,
            "state": m.get("state"),
            "identifier": m.get("identifier"),
            "player1": side(m.get("player1_id")),
            "player2": side(m.get("player2_id")),
            "player1_prereq_identifier": identifiers.get(m.get("player1_prereq_match_id")),
            "player2_prereq_identifier": identifiers.get(m.get("player2_prereq_match_id")),
            "winner_id": m.get("winner_id"),
            "loser_id": m.get("loser_id"),
            "scores": _scores(m.get("scores_csv")),
            "underway_at": m.get("underway_at"),
            "forfeited": bool(m.get("forfeited")),
        }

    def by_round(ms: list[dict]) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for m in sorted(ms, key=lambda m: (m.get("round") or 0, m.get("suggested_play_order") or 0, m.get("id") or 0)):
            out.setdefault(str(m.get("round") or 0), []).append(convert(m))
        return out

    groups: dict[int, list[dict]] = defaultdict(list)
    final, third = [], None
    for m in raw:
        if m.get("group_id") is not None:
            groups[m["group_id"]].append(m)
        elif single and m.get("player1_is_prereq_match_loser") and m.get("player2_is_prereq_match_loser"):
            third = m  # in single elimination only the third-place match takes both semifinals' losers
        else:
            final.append(m)
    return {
        "tournament": {
            "id": t.get("id"),
            "name": t.get("name"),
            "url": t.get("url"),
            "state": t.get("state"),
            "tournament_type": t.get("tournament_type"),
            "started_at": t.get("started_at"),
            "completed_at": t.get("completed_at"),
        },
        "matches_by_round": by_round(final),
        "third_place_match": convert(third) if third else None,
        "groups": [
            {"name": chr(ord("A") + n) if n < 26 else str(n + 1), "matches_by_round": by_round(groups[gid])}
            for n, gid in enumerate(sorted(groups))
        ],
        "source": "api",
    }


def read_usage(now: datetime | None = None) -> dict:
    """This month's use of Challonge's API: {"month": "2026-12", "count": requests, "asked": {api id: ISO time}}."""
    month = (now or datetime.now(UTC)).strftime("%Y-%m")
    try:
        usage = json.loads(USAGE_FILE.read_text())
    except (OSError, ValueError):
        usage = {}
    if usage.get("month") != month:
        usage = {"month": month, "count": 0, "asked": usage.get("asked") or {}}
    return usage


def asked_recently(url: str, within: timedelta = LIVE_REFRESH, now: datetime | None = None) -> bool:
    """Whether Challonge was asked for this bracket less than `within` ago (by any process)."""
    try:
        when = read_usage(now)["asked"].get(api_id(url))
    except ValueError:
        return False
    return bool(when) and (now or datetime.now(UTC)) - datetime.fromisoformat(when) < within


def _count(bracket: str, now: datetime) -> None:
    usage = read_usage(now)
    usage["count"] += 1
    usage["asked"] = {k: v for k, v in usage["asked"].items() if now - datetime.fromisoformat(v) < timedelta(days=2)}
    usage["asked"][bracket] = now.isoformat()
    try:
        USAGE_FILE.write_text(json.dumps(usage))
    except OSError:
        log.warning("couldn't record Challonge API use in %s", USAGE_FILE)


def fetch_store(url: str, client: httpx.Client | None = None, live: bool = False) -> dict:
    """A Challonge bracket by its link, from Challonge's API (store_from_api). live (a running tournament, the stream):
    the copy fetched in the last LIVE_REFRESH when there is one, and nothing past LIVE_BUDGET. ValueError without the
    API key, for a link that isn't a bracket, over the month's budget, or when Challonge doesn't give it (the message
    never carries the key)."""
    key = settings.challonge_api_key
    if not key:
        raise ValueError("CHALLONGE_API_KEY is not set")
    bracket = api_id(url)
    now = datetime.now(UTC)
    if live and bracket in _cache and now - _cache[bracket][0] < LIVE_REFRESH:
        return _cache[bracket][1]
    ids = [bracket]
    if bracket in _community_ids:
        ids = [_community_ids[bracket]]
    elif (urlsplit(url.strip()).hostname or "").lower() == "challonge.com":
        ids += [f"{community}-{bracket}" for community in COMMUNITIES]
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        for asked in ids:
            used = read_usage(now)["count"]
            if used >= (LIVE_BUDGET if live else BUDGET):
                raise ValueError(f"Challonge API: this month's budget is used ({used} requests)")
            r = client.get(
                CHALLONGE_API.format(id=asked),
                params={"api_key": key, "include_participants": 1, "include_matches": 1},
                headers={"Accept": "application/json", "User-Agent": "GITV stats"},
            )
            _count(bracket, now)  # under the link's own id, the one asked_recently looks for
            if r.status_code != 404:
                break
        if r.status_code == 200 and asked != bracket:
            _community_ids[bracket] = asked
        if r.status_code != 200:
            raise ValueError(f"Challonge API answered {r.status_code}")
        store = store_from_api(r.json())
    except httpx.HTTPError as e:
        raise ValueError(f"Challonge API unreachable: {type(e).__name__}") from None
    finally:
        if own:
            client.close()
    _cache[bracket] = (now, store)
    return store


def challonge_link(links: list[dict] | None) -> str | None:
    """The first Challonge bracket among a tournament's links on the site."""
    for link in links or []:
        url = link.get("url") or ""
        if module_url(url):
            return url
    return None


def parse_store(html: str) -> dict:
    """The TournamentStore JSON of an embed page; ValueError if the page doesn't have it."""
    start = html.find(STORE_MARKER)
    if start < 0:
        raise ValueError("no TournamentStore on the page")
    store, _ = json.JSONDecoder().raw_decode(html, start + len(STORE_MARKER))
    return store


@dataclass
class BracketMatch:
    id: int  # 0 when Challonge leaves it out
    round: int
    player1: str | None
    player2: str | None
    winner: str | None  # a player's name; None until the match is decided
    loser: str | None
    scores: list[int]
    underway_at: str | None = None
    forfeited: bool = False
    # The site's own matches played for it: known only for a bracket of the site itself (services/competitions.py)
    site_matches: list[str] = field(default_factory=list)
    group: str | None = None  # the group's name for a group-stage match


@dataclass
class Bracket:
    type: str  # "single elimination", "double elimination", "round robin", "swiss", ...
    state: str  # "complete", "underway", "pending", "group_stages_finalized", ...
    matches: list[BracketMatch]
    third_place: BracketMatch | None = None
    # A two-stage tournament's group matches (round robin groups played before the bracket); not part of places
    group_matches: list[BracketMatch] = field(default_factory=list)
    # A bracket of the tournament site itself (services/competitions.py): {name: player id}, so nobody in it is
    # looked for by name, and its matches know the site's own (BracketMatch.site_matches)
    player_ids: dict[str, str] | None = None
    group_tables: list[dict] = field(default_factory=list)  # and its groups' tables (competitions._group_tables)

    @property
    def own(self) -> bool:
        return self.player_ids is not None

    @property
    def players(self) -> list[str]:
        seen = dict.fromkeys(n for m in self.all_matches for n in (m.player1, m.player2) if n)
        return list(seen)

    @property
    def all_matches(self) -> list[BracketMatch]:
        return self.group_matches + self.matches + ([self.third_place] if self.third_place else [])

    @property
    def final_decided(self) -> bool:
        """The bracket is finalized, or its last match (the final; in double elimination the grand final) has a
        winner: the moment a running tournament has its champion."""
        if self.state == "complete":
            return True
        main = [m for m in self.matches if m.round > 0]
        return bool(main) and max(main, key=lambda m: m.round).winner is not None


def _match(raw: dict, group: str | None = None) -> BracketMatch:
    def name(side: str) -> str | None:
        return ((raw.get(side) or {}).get("display_name") or "").strip() or None

    ids = {(raw.get(side) or {}).get("id"): name(side) for side in ("player1", "player2")}
    ids.pop(None, None)
    return BracketMatch(
        id=raw.get("id") or 0,
        round=raw.get("round") or 0,
        player1=name("player1"),
        player2=name("player2"),
        winner=ids.get(raw.get("winner_id")),
        loser=ids.get(raw.get("loser_id")),
        scores=raw.get("scores") or [],
        underway_at=raw.get("underway_at"),
        forfeited=bool(raw.get("forfeited")),
        site_matches=raw.get("site_matches") or [],
        group=group,
    )


def bracket_from_store(store: dict) -> Bracket:
    tournament = store.get("tournament") or {}
    matches = [_match(m) for ms in (store.get("matches_by_round") or {}).values() for m in ms]
    third = store.get("third_place_match")
    groups = [
        _match(m, g.get("name") or "")
        for g in store.get("groups") or []
        for ms in (g.get("matches_by_round") or {}).values()
        for m in ms
    ]
    return Bracket(
        type=tournament.get("tournament_type") or "",
        state=tournament.get("state") or "",
        matches=matches,
        third_place=_match(third) if third else None,
        group_matches=groups,
        player_ids=store.get("player_ids"),
        group_tables=store.get("group_tables") or [],
    )


def places(bracket: Bracket) -> dict[str, tuple[int, int]]:
    """{player name: (best, worst) place} for a finished elimination bracket, as Challonge counts them:
    the final's winner and loser are 1st and 2nd, the third-place match (if any) gives 3rd and 4th, and the
    rest share places by the round they were knocked out in (3-4, 5-8, ... in single elimination; by losers'
    bracket round in double elimination). Round robin and Swiss give nothing: their places are a score.
    A bracket whose matches are all played but that the organizer never finalized (awaiting_review) counts too."""
    decided = [m for m in bracket.matches if m.winner and m.loser]
    if bracket.state not in FINISHED_STATES or not decided:
        return {}
    double = bracket.type == "double elimination"
    if bracket.type != "single elimination" and not double:
        return {}
    # The final is the last winners'-side round (in double elimination: the grand final, and its reset if played).
    final = max((m for m in decided if m.round > 0), key=lambda m: (m.round, m.id), default=None)
    if final is None:
        return {}
    result = {final.winner: (1, 1), final.loser: (2, 2)}
    third = bracket.third_place if bracket.third_place and bracket.third_place.winner else None
    if third:
        result[third.winner], result[third.loser] = (3, 3), (4, 4)
    # How far each other player got: the round of the match that knocked them out.
    out: dict[str, int] = {}
    for m in decided:
        if m.loser in result:
            continue
        if double and m.round > 0:
            continue  # a winners'-bracket loss sends the player to the losers' bracket
        out[m.loser] = max(out.get(m.loser, 0), abs(m.round))
    start = len(result) + 1
    for reached in sorted(set(out.values()), reverse=True):
        group = [n for n, r in out.items() if r == reached]
        for name in group:
            result[name] = (start, start + len(group) - 1)
        start += len(group)
    return result


@lru_cache(maxsize=65536)
def normalize(name: str) -> str:
    """Names compared without case, spaces or punctuation: "Rer" = "rer", "Divizor_" = "divizor". Remembered: a build
    of the statistics asks for the same few thousand names a couple of hundred thousand times."""
    return "".join(ch for ch in name.casefold() if ch.isalnum())


# "nick (discord)": both halves are tried.
BRACKETED = re.compile(r"^(.*?)\s*\((.+)\)\s*$")
# Challonge shows a participant whose account was deleted as "Deleted <name>".
DELETED = re.compile(r"^Deleted\s+(.+)$")


def name_variants(name: str) -> list[str]:
    m = BRACKETED.match(name)
    variants = [name, *m.groups()] if m else [name]
    if d := DELETED.match(name):
        variants.append(d.group(1))
    return variants


def match_names(
    names: list[str], candidates: dict[str, set[str]], forced: dict[str, str] | None = None
) -> tuple[dict[str, str], list[str]]:
    """({Challonge name: player id}, unmatched names). candidates: {player id: every nickname they played under}.
    A name matches when exactly one player has a nickname equal to it once normalized; "nick (discord)" is
    tried whole, then by each half. forced: {normalized name: player id} set by hand, which wins over a nickname
    two players share, as long as that player is among the candidates."""
    by_key: dict[str, set[str]] = defaultdict(set)
    for pid, nicks in candidates.items():
        for nick in nicks:
            if key := normalize(nick):
                by_key[key].add(pid)
    for key, pid in (forced or {}).items():
        if pid in candidates:
            by_key[key] = {pid}
    found, missing = {}, []
    for name in names:
        for variant in name_variants(name):
            owners = by_key.get(normalize(variant), set())
            if len(owners) == 1:
                found[name] = next(iter(owners))
                break
        else:
            missing.append(name)
    return found, missing


@dataclass
class ChallongeResult:
    """One tournament's Challonge results in terms of the site's players."""

    places: dict[str, tuple[int, int]] = field(default_factory=dict)  # player id -> (best, worst)
    # frozenset of the two player ids -> winners of their decided matches, in bracket order
    winners: dict[frozenset, list[str]] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)  # Challonge names no player could be found for
    bracket: Bracket | None = None  # the bracket itself, for showing it
    ids: dict[str, str] = field(default_factory=dict)  # Challonge name -> player id
    places_by_name: dict[str, tuple[int, int]] = field(default_factory=dict)  # Challonge name -> (best, worst)
    # The site's match id -> its winner, for a bracket of the site itself, which knows its matches
    by_match: dict[str, str] = field(default_factory=dict)


# Of several players an unmatched name could be by its opponents, the likeliest is taken when one of their nicknames
# looks this much like it (difflib's ratio) and this much more than the next one's.
OPPONENT_LIKENESS = 0.5
OPPONENT_MARGIN = 0.2


def match_by_opponents(
    bracket: Bracket,
    ids: dict[str, str],
    unmatched: list[str],
    opponents: dict[str, set[str]],
    candidates: dict[str, set[str]],
) -> list[str]:
    """Finds unmatched names by whom they played: malin vs Panika in the bracket, and on the site Panika played
    meylin, whom no bracket name is matched to: malin is meylin. Each of the name's bracket opponents that is matched
    gives the players they met on the site no bracket name is matched to; the one player all of them share is it, or,
    of several, the one whose nickname looks clearly most like it. Fills ids in; returns the names still unmatched.
    opponents: {player id: the players they met on the site in this tournament}; candidates: {player id: names}."""
    unmatched = list(unmatched)
    progress = True
    while progress and unmatched:
        progress = False
        taken = set(ids.values())
        for name in list(unmatched):
            shared: set[str] | None = None
            for m in bracket.all_matches:
                if name not in (m.player1, m.player2):
                    continue
                other = m.player2 if m.player1 == name else m.player1
                met = {p for p in opponents.get(ids.get(other or ""), ()) if p not in taken and p in candidates}
                if met:
                    shared = met if shared is None else shared & met
            options = sorted(shared or ())
            if len(options) > 1:
                key = normalize(name)
                score = {
                    p: max((SequenceMatcher(None, key, normalize(n)).ratio() for n in candidates[p]), default=0)
                    for p in options
                }
                options.sort(key=score.get, reverse=True)
                best, second = score[options[0]], score[options[1]]
                options = options[:1] if best >= OPPONENT_LIKENESS and best - second >= OPPONENT_MARGIN else []
            if len(options) == 1:
                ids[name] = options[0]
                taken.add(options[0])
                unmatched.remove(name)
                log.info("Challonge: %s is %s by their opponents", name, options[0])
                progress = True
    return unmatched


def result_for(
    bracket: Bracket,
    candidates: dict[str, set[str]],
    everyone: dict[str, set[str]] | None = None,
    forced: dict[str, str] | None = None,
    opponents: dict[str, set[str]] | None = None,
    merged: dict[str, str] | None = None,
) -> ChallongeResult:
    """candidates: the tournament's players and their names; everyone: all players, tried for names the
    tournament's players don't have (someone who signed up but has no match on the site); forced: names tied by
    hand (see match_names); opponents: {player id: whom they met on the site in this tournament}, for the names
    still unmatched (match_by_opponents). A bracket of the site itself has its players' ids (merged: accounts counted as
    another's): someone who never played here stays a name without a player, never tied to a namesake."""
    if bracket.own:
        ids = {name: (merged or {}).get(pid, pid) for name, pid in bracket.player_ids.items()}
        ids = {name: pid for name, pid in ids.items() if pid in candidates or pid in (everyone or {})}
        unmatched = []
    else:
        ids, unmatched = match_names(bracket.players, candidates, forced)
        if everyone and unmatched:
            more, unmatched = match_names(unmatched, everyone, forced)
            ids.update(more)
        if opponents and unmatched:
            unmatched = match_by_opponents(bracket, ids, unmatched, opponents, candidates)
    result = ChallongeResult(unmatched=unmatched, bracket=bracket, ids=ids, places_by_name=places(bracket))
    for name, place in result.places_by_name.items():
        if name in ids:
            result.places[ids[name]] = place
    # Group matches come before the bracket's.
    ordered = sorted(bracket.all_matches, key=lambda m: (m.group is None, m.underway_at or "", abs(m.round), m.id))
    for m in ordered:
        if m.winner and m.player1 in ids and m.player2 in ids:
            pair = frozenset((ids[m.player1], ids[m.player2]))
            if len(pair) == 2:
                result.winners.setdefault(pair, []).append(ids[m.winner])
                result.by_match.update(dict.fromkeys(m.site_matches, ids[m.winner]))
    return result


def match_winner(result: ChallongeResult | None, a: str, b: str, nth: int = 0, of: int = 1) -> str | None:
    """Who Challonge says won the match between players a and b: the nth (from 0) of `of` matches they played
    in the tournament, in order. Only when Challonge has exactly as many of their matches as the site: then they
    pair up in order. Otherwise (a rematch on the site that isn't on the bracket, or the other way round) there's no
    telling which is which, and None leaves the match to its own games."""
    if result is None:
        return None
    winners = result.winners.get(frozenset((a, b)))
    if not winners or len(winners) != of or not 0 <= nth < of:
        return None
    return winners[nth]


def site_match_winners(
    results: dict[str, ChallongeResult], matches: dict[str, tuple[str, object, str, str]]
) -> dict[str, str]:
    """{match id: winner's player id} for the site's matches Challonge has a result for.
    matches: {match id: (tournament id, start time, player a, player b)}. When two players met more than once
    in a tournament, their matches are paired with Challonge's in order; a bracket of the site itself knows which is
    which."""
    meetings: dict[tuple[str, frozenset], list[tuple[object, str]]] = defaultdict(list)
    winners = {}
    for mid, (tid, start, a, b) in matches.items():
        if tid not in results:
            continue
        if results[tid].bracket and results[tid].bracket.own:
            if results[tid].by_match.get(mid) in (a, b):
                winners[mid] = results[tid].by_match[mid]
        else:
            meetings[(tid, frozenset((a, b)))].append((start, mid))
    for (tid, pair), found in meetings.items():
        found.sort()
        a, b = tuple(pair)
        for nth, (_, mid) in enumerate(found):
            winner = match_winner(results[tid], a, b, nth, len(found))
            if winner:
                winners[mid] = winner
    return winners


def stored_results(
    session: Session,
    candidates: dict[str, dict[str, set[str]]],
    only: set[str] | None = None,
    opponents: dict[str, dict[str, set[str]]] | None = None,
) -> dict[str, ChallongeResult]:
    """{tournament id: ChallongeResult} for every stored bracket (or those of the only tournaments). candidates:
    {tournament id: {player id: names}}; each player's Discord names are added to them. opponents: {tournament id:
    {player id: whom they met there on the site}}, to find the names left by whom they played (match_by_opponents)."""
    merged = dict(session.exec(select(PlayerMerge.user_id, PlayerMerge.into_id)).all())
    discord: dict[str, set[str]] = defaultdict(set)
    for user_id, name in session.exec(select(TournamentPlayer.user_id, TournamentPlayer.discord_name)):
        if name:
            discord[merged.get(user_id, user_id)].add(name)
    candidates = {
        tid: {pid: nicks | discord.get(pid, set()) for pid, nicks in players.items()}
        for tid, players in candidates.items()
    }
    # Names set by hand count as one more nickname, and win over a nickname two players share.
    forced = {}
    for name, user_id in session.exec(select(ChallongeAlias.name, ChallongeAlias.user_id)):
        user_id = merged.get(user_id, user_id)
        forced[name] = user_id
        for players in candidates.values():
            if user_id in players:
                players[user_id] = players[user_id] | {name}
    everyone: dict[str, set[str]] = defaultdict(set)
    for players in candidates.values():
        for pid, nicks in players.items():
            everyone[pid] |= nicks
    results = {}
    rows = select(ChallongeBracket)
    if only is not None:
        rows = rows.where(ChallongeBracket.tournament_id.in_(only))
    for row in session.exec(rows):
        try:
            bracket = bracket_from_store(json.loads(row.raw))
        except (ValueError, KeyError, TypeError):
            log.warning("unreadable Challonge bracket for %s", row.tournament_id)
            continue
        results[row.tournament_id] = result_for(
            bracket,
            candidates.get(row.tournament_id, {}),
            everyone,
            forced,
            (opponents or {}).get(row.tournament_id),
            merged,
        )
    return results


def recently_finished(info: TournamentInfo) -> bool:
    """Finished on the site less than REFETCH_FOR ago (or when isn't known)."""
    if info.finished_at is None:
        return True
    when = info.finished_at if info.finished_at.tzinfo else info.finished_at.replace(tzinfo=UTC)
    return datetime.now(UTC) - when < REFETCH_FOR


def taken_before_the_end(row: ChallongeBracket, info: TournamentInfo) -> bool:
    """The stored bracket was fetched while the tournament still ran: it wants one more look now it's over."""
    if info.finished_at is None or row.fetched_at is None:
        return False
    aware = lambda d: d if d.tzinfo else d.replace(tzinfo=UTC)  # noqa: E731
    return aware(row.fetched_at) < aware(info.finished_at)


@dataclass
class FetchResult:
    fetched: list[str] = field(default_factory=list)  # tournament ids
    errors: list[str] = field(default_factory=list)


def stored_bracket(row: ChallongeBracket) -> Bracket:
    try:
        return bracket_from_store(json.loads(row.raw))
    except (ValueError, KeyError, TypeError):
        return Bracket(type="", state="", matches=[])


def fetch_challonge(session: Session, refetch: bool = False, running: set[str] | None = None) -> FetchResult:
    """Fetches the Challonge bracket of every finished tournament that links one and doesn't have a finished
    bracket stored yet (refetch: all of them again). Needs fetch-tournaments, which stores the links.

    running: instead, the brackets of these running tournaments whose final has no winner yet (the live poll),
    with the participants list only the first time."""
    stored = {b.tournament_id: b for b in session.exec(select(ChallongeBracket))}
    infos = session.exec(select(TournamentInfo).where(TournamentInfo.challonge_url.is_not(None))).all()
    if running is not None:
        wanted = [
            i
            for i in infos
            if i.tournament_id in running
            and not (i.tournament_id in stored and stored_bracket(stored[i.tournament_id]).final_decided)
            and not asked_recently(i.challonge_url)
        ]
    else:
        wanted = [
            i
            for i in infos
            if i.is_finished
            and (
                refetch
                or i.tournament_id not in stored
                or (
                    stored[i.tournament_id].state not in FINISHED_STATES
                    and (recently_finished(i) or taken_before_the_end(stored[i.tournament_id], i))
                )
            )
        ]
    have_players = set(session.exec(select(TournamentPlayer.tournament_id)))
    # Challonge-only tournaments have no participants list on the site.
    only = set(session.exec(select(ChallongeTournament.tournament_id)))
    result = FetchResult()
    if wanted and not settings.challonge_api_key:
        result.errors.append("Challonge: CHALLONGE_API_KEY is not set, brackets aren't fetched")
        return result
    with httpx.Client(timeout=30, headers=HEADERS, follow_redirects=True) as client:
        for n, info in enumerate(wanted):
            if n:
                time.sleep(PAUSE)
            try:
                store = fetch_store(info.challonge_url, client, live=running is not None)
                participants = []
                if info.tournament_id not in only and not (running is not None and info.tournament_id in have_players):
                    response = client.get(f"{API}/drafts/players", params={"tournament": info.tournament_id})
                    participants = response.raise_for_status().json()
            except (httpx.HTTPError, ValueError) as e:
                result.errors.append(f"{info.challonge_url}: {e}")
                continue
            for p in participants:
                if p.get("_id"):
                    session.merge(
                        TournamentPlayer(
                            tournament_id=info.tournament_id,
                            user_id=p["_id"],
                            discord_name=p.get("discordName"),
                            full_name=p.get("fullName"),
                        )
                    )
            tournament = store.get("tournament") or {}
            raw = json.dumps(store, ensure_ascii=False)
            known = stored.get(info.tournament_id)
            # The same bracket again leaves the row alone: a new date would have all the statistics rebuilt (data_key),
            # and the live poll asks for running tournaments' brackets every hour.
            # One taken while the tournament ran gets today's date even unchanged, so it isn't asked for again.
            info_stale = known is not None and running is None and taken_before_the_end(known, info)
            if not known or known.raw != raw or known.url != info.challonge_url or info_stale:
                session.merge(
                    ChallongeBracket(
                        tournament_id=info.tournament_id,
                        url=info.challonge_url,
                        state=tournament.get("state"),
                        tournament_type=tournament.get("tournament_type"),
                        raw=raw,
                        fetched_at=datetime.now(UTC),
                    )
                )
            session.commit()
            result.fetched.append(info.tournament_id)
    return result
