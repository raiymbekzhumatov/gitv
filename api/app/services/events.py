"""Tournaments run in stages, shown as one event: the tournaments list opens an event to its stages and a stage's
page switches between them.

Stages are set by hand (app.cli set-tournament-event, table tournamentevent), e.g. Abyss Fight Club 4's two group
stages and main stage. Abyss Cup seasons group themselves: the season's qualifiers and its playoff, the same seasons
qualifiers.qualification_results reads (a qualifier belongs to the first playoff after it). The qualifier groups of
one round (A & B, C & D, ... and the second round's) are played side by side, so each round is one stage made of
them (Stage.members, id "quals-<round>-<playoff id>"): its page shows all its groups together. Groups with no playoff
after them yet are put together by the title they share ("Qualification Stage Group A" ... "Group H": "Qualification
Stage"), the stage's id then ending in its first group's: it goes on working once the playoff is there.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlmodel import Session, func, select

from ..models import Match, Tournament, TournamentEvent
from .match_checks import CUP_PLAYOFF, QUALIFIER, QUALIFIER_STAGE_2


@dataclass
class Stage:
    tournament_id: str
    label: str  # the stage's name within the event
    position: int
    # A stage made of several tournaments (a qualifier round's groups): their ids; tournament_id is then the stage's own
    members: list[str] = field(default_factory=list)


@dataclass
class Event:
    id: str
    title: str
    stages: list[Stage]  # in order


@dataclass
class TournamentDates:
    id: str
    title: str
    first: datetime | None
    last: datetime | None


GROUP = re.compile(r"[\s:,—–-]*\bgroups?\s+(\S.*)$", re.IGNORECASE)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def tournament_events(session: Session, tournaments: list[TournamentDates]) -> dict[str, Event]:
    """{tournament id: its event} for every tournament that is a stage of one."""
    by_id = {t.id: t for t in tournaments}

    def order(tid: str) -> tuple:
        t = by_id.get(tid)
        return (t.first or datetime.min, t.last or datetime.min) if t else (datetime.min, datetime.min)

    events: dict[str, Event] = {}
    found: dict[str, Event] = {}
    for row in session.exec(select(TournamentEvent)):
        if row.tournament_id not in by_id:
            continue
        event = events.setdefault(row.event, Event(id="event-" + slug(row.event), title=row.event, stages=[]))
        event.stages.append(Stage(row.tournament_id, row.stage or by_id[row.tournament_id].title, row.position))
        found[row.tournament_id] = event
    for event in events.values():
        event.stages.sort(key=lambda s: (s.position, order(s.tournament_id)))

    # Abyss Cup seasons: each qualifier goes to the first playoff that ended after it.
    playoffs = sorted(
        (t for t in tournaments if CUP_PLAYOFF.search(t.title) and t.id not in found and t.last),
        key=lambda t: t.last,
    )
    seasons: dict[str, list[str]] = {p.id: [] for p in playoffs}
    for t in tournaments:
        if t.id in found or not QUALIFIER.search(t.title) or not t.last:
            continue
        playoff = next((p for p in playoffs if p.last > t.last), None)
        if playoff:
            seasons[playoff.id].append(t.id)
    for p in playoffs:
        if not seasons[p.id]:
            continue
        title = re.sub(r"\s*play-?offs?\s*", " ", p.title, flags=re.IGNORECASE).strip() or p.title
        stages = round_stages(seasons[p.id], by_id, p.id)  # then the playoff
        stages.append(Stage(p.id, by_id[p.id].title, len(stages)))
        event = Event(id="event-" + p.id, title=title, stages=stages)
        for stage in stages:
            for tid in stage.members or [stage.tournament_id]:
                found[tid] = event

    # Qualifier groups whose playoff isn't there yet, by the title they share without its round and group.
    waiting: dict[str, tuple[str, list[str]]] = {}
    for t in tournaments:
        if t.id in found or not t.last or not QUALIFIER.search(t.title) or not GROUP.search(t.title):
            continue
        title = " ".join(QUALIFIER_STAGE_2.sub(" ", GROUP.sub("", t.title)).split())
        waiting.setdefault(title.casefold(), (title, []))[1].append(t.id)
    for title, tids in waiting.values():
        if len(tids) < 2:
            continue
        event = Event(id="event-quals-" + min(tids), title=title, stages=round_stages(tids, by_id))
        for tid in tids:
            found[tid] = event
    return found


def round_stages(tids: list[str], by_id: dict[str, TournamentDates], playoff: str | None = None) -> list[Stage]:
    """Each qualifier round as one stage of its groups (by name: A & B, C & D, ...)."""
    rounds: dict[int, list[str]] = {}
    for tid in tids:
        rounds.setdefault(2 if QUALIFIER_STAGE_2.search(by_id[tid].title) else 1, []).append(tid)
    return [
        Stage(
            f"quals-{n}-{playoff or min(groups)}",
            "Qualification" if len(rounds) == 1 else f"Qualification Round {n}",
            position,
            members=sorted(groups, key=lambda tid: by_id[tid].title),
        )
        for position, (n, groups) in enumerate(sorted(rounds.items()))
    ]


def stage_title(event: Event, stage: Stage) -> str:
    """The name of a stage made of qualifier groups, apart from its event."""
    return event.title if len(event.stages) == 1 else f"{event.title} — {stage.label}"


def find_stage(events: dict[str, Event], tid: str) -> Stage | None:
    """The stage made of several tournaments that an id stands for: its own, one of its groups', or the one it had
    before its playoff was there (named after a group)."""
    named = tid.split("-", 2)[2] if re.match(r"quals-\d-", tid) else tid
    event = events.get(named)
    if event is None:
        return None
    return next((s for s in event.stages if s.members and (s.tournament_id == tid or named in s.members)), None)


def stage_of(event: Event, tid: str) -> Stage:
    """The stage a tournament is, or is one of the groups of."""
    return next(s for s in event.stages if s.tournament_id == tid or tid in s.members)


def group_label(title: str) -> str:
    """A qualifier group's short name: "Summer Quals 2nd Stage Group A & B" -> "A & B"."""
    found = re.search(r"\bgroups?\s+(.+)$", title, re.IGNORECASE)
    return found.group(1) if found else title


def utc_naive(at: datetime | None) -> datetime | None:
    return at.astimezone(UTC).replace(tzinfo=None) if at and at.tzinfo else at


def site_events(session: Session, running: list[TournamentDates] = ()) -> dict[str, Event]:
    """tournament_events for the site's own tournaments (all the qualifier groups are); running: tournaments under way,
    whose qualifier groups count too before their first match is imported."""
    rows = session.exec(
        select(Tournament.id, Tournament.title, func.min(Match.created_at), func.max(Match.created_at))
        .join(Match, Match.tournament_id == Tournament.id)
        .group_by(Tournament.id)
    ).all()
    known = {r[0]: TournamentDates(r[0], r[1], utc_naive(r[2]), utc_naive(r[3])) for r in rows}
    for t in running:
        if t.id not in known and QUALIFIER.search(t.title):
            known[t.id] = TournamentDates(t.id, t.title, utc_naive(t.first), utc_naive(t.last))
    return tournament_events(session, list(known.values()))


@dataclass
class Running:
    """What the home page shows as one running tournament: a tournament, or a qualifier round's running groups."""

    id: str
    title: str | None  # the round's, None for a tournament on its own
    tournaments: list[dict]  # from the running list


def running_together(session: Session, live: list[dict], titles: dict[str, str]) -> list[Running]:
    """The running list with each qualifier round's groups as one, in the place of its first."""
    now = datetime.now(UTC)
    dates = []
    for t in live:
        at = t.get("createdAt")
        at = datetime.fromisoformat(at) if isinstance(at, str) else at or now
        dates.append(TournamentDates(t["_id"], titles[t["_id"]], at, at))
    imported, events = site_events(session), site_events(session, dates)
    out: dict[str, Running] = {}
    for t in live:
        stage = find_stage(events, t["_id"])
        if stage is None:
            out[t["_id"]] = Running(t["_id"], None, [t])
            continue
        if stage.tournament_id not in out:
            # The address its page has: known only from the groups with matches here
            page = next((s for m in stage.members if (s := find_stage(imported, m))), stage)
            title = stage_title(events[t["_id"]], stage)
            out[stage.tournament_id] = Running(page.tournament_id, title, [])
        out[stage.tournament_id].tournaments.append(t)
    return list(out.values())


def stage_members(session: Session, tid: str) -> list[str] | None:
    """The groups of a stage made of several tournaments ("quals-..."), None for any other id."""
    if not tid.startswith("quals-"):
        return None
    stage = find_stage(site_events(session), tid)
    return stage.members if stage else []
