"""The data page (admins and super admins): everything that used to take a command on the server or a change in the
code. Players' shown names, merged accounts, bracket names, off-site players; tournaments' titles, winners, majors,
events, Challonge links, deletion; organizers' names and merges; settings (banners, Elo weights, which tournaments
are fast, media or major); the Challonge check; and a log of who changed what.

The changes themselves are services/data_admin.py's (app.cli uses the same); statistics follow by themselves, since
their data_key covers every table and setting touched here.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlmodel import Session, func, select

from ..database import SessionDep
from ..dependencies import get_current_staff
from ..messages import request_lang, translate
from ..models import (
    AdminAction,
    ChallongeAlias,
    ChallongeTournament,
    IgnoredTournament,
    Match,
    MatchPlayer,
    NameRejection,
    OrganizerAlias,
    PlayerMerge,
    PlayerName,
    SiteSetting,
    Tournament,
    TournamentEvent,
    TournamentInfo,
    TournamentWinner,
    User,
)
from ..services import data_admin, site_settings
from ..services.challonge import normalize
from ..services.organizers import organizer_resolver
from ..services.player_names import display_names

router = APIRouter(prefix="/admin/data", tags=["admin"])
Staff = Annotated[User, Depends(get_current_staff)]


def apply(session: Session, actor: User, action: str, change, *args) -> dict:
    """Runs a change from services/data_admin, logs it and answers what it did; its ValueError is a 422."""
    try:
        summary = change(session, *args)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
    if not isinstance(summary, str):
        summary = f"{action}: {summary}"
    data_admin.log(session, actor.nickname, action, summary)
    return {"message": summary}


# Players


class PlayerRow(BaseModel):
    id: str
    name: str
    nicknames: list[str]
    matches: int
    last_played: datetime | None
    offsite: bool
    merged_into: str | None
    renamed: bool


def player_rows(session: Session) -> dict[str, PlayerRow]:
    names = display_names(session)
    merged = data_admin_merges(session)
    renamed = set(session.exec(select(PlayerName.user_id)))
    nicks: dict[str, dict[str, int]] = defaultdict(dict)
    stats: dict[str, list] = {}
    rows = session.exec(
        select(MatchPlayer.user_id, MatchPlayer.full_name, func.count(), func.max(Match.created_at))
        .join(Match, Match.id == MatchPlayer.match_id)
        .where(MatchPlayer.user_id.is_not(None))
        .group_by(MatchPlayer.user_id, MatchPlayer.full_name)
    ).all()
    for uid, nick, games, last in rows:
        nicks[uid][nick.strip()] = nicks[uid].get(nick.strip(), 0) + games
        s = stats.setdefault(uid, [0, None])
        s[0] += games
        s[1] = max(filter(None, [s[1], last]), default=None)
    out = {}
    for uid in set(nicks) | set(names):
        out[uid] = PlayerRow(
            id=uid,
            name=names.get(uid) or next(iter(nicks.get(uid, {})), uid),
            nicknames=sorted(nicks.get(uid, {}), key=lambda n: -nicks[uid][n]),
            matches=stats.get(uid, [0])[0],
            last_played=stats.get(uid, [0, None])[1],
            offsite=uid.startswith("offsite-"),
            merged_into=merged.get(uid),
            renamed=uid in renamed,
        )
    return out


def data_admin_merges(session: Session) -> dict[str, str]:
    return dict(session.exec(select(PlayerMerge.user_id, PlayerMerge.into_id)).all())


@router.get("/players", response_model=list[PlayerRow])
def search_players(session: SessionDep, actor: Staff, q: Annotated[str, Query(max_length=64)] = ""):
    """Players whose id, shown name, any nickname or bracket name has q in it; the most played first (30 at most)."""
    rows = player_rows(session)
    needle = q.strip().casefold()
    if needle:
        key = normalize(q)
        by_alias = {a.user_id for a in session.exec(select(ChallongeAlias)) if key and (key in a.name or a.name in key)}
        found = [
            r
            for r in rows.values()
            if needle in r.id.casefold()
            or needle in r.name.casefold()
            or any(needle in n.casefold() for n in r.nicknames)
            or r.id in by_alias
        ]
    else:
        found = list(rows.values())
    found.sort(key=lambda r: (r.name.casefold() != needle, -r.matches, r.name.casefold()))
    return found[:30]


class BracketName(BaseModel):
    key: str
    user_id: str
    player: str
    created_at: datetime


class Rejection(BaseModel):
    name: str
    user_id: str
    player: str | None
    created_at: datetime


class PlayerDetail(PlayerRow):
    shown_by_hand: str | None
    merged_from: list[PlayerRow]
    merged_into_name: str | None
    bracket_names: list[BracketName]
    rejections: list[Rejection]


@router.get("/players/{player_id}", response_model=PlayerDetail)
def player_detail(player_id: str, session: SessionDep, actor: Staff):
    rows = player_rows(session)
    row = rows.get(player_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such player.")
    names = {pid: r.name for pid, r in rows.items()}
    by_hand = session.get(PlayerName, player_id)
    return PlayerDetail(
        **row.model_dump(),
        shown_by_hand=by_hand.name if by_hand else None,
        merged_from=[r for r in rows.values() if r.merged_into == player_id],
        merged_into_name=names.get(row.merged_into) if row.merged_into else None,
        bracket_names=[
            BracketName(key=a.name, user_id=a.user_id, player=names.get(a.user_id, a.user_id), created_at=a.created_at)
            for a in session.exec(select(ChallongeAlias).where(ChallongeAlias.user_id == player_id))
        ],
        rejections=[
            Rejection(name=r.name, user_id=r.user_id, player=names.get(r.user_id), created_at=r.created_at)
            for r in session.exec(select(NameRejection).where(NameRejection.user_id == player_id))
        ],
    )


class NameIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class IntoIn(BaseModel):
    into: str = Field(min_length=1, max_length=64)


@router.put("/players/{player_id}/name")
def set_player_name(player_id: str, data: NameIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "player.name", data_admin.set_player_name, player_id, data.name)


@router.delete("/players/{player_id}/name")
def reset_player_name(player_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "player.name", data_admin.set_player_name, player_id, None)


@router.put("/players/{player_id}/merge")
def merge_player(player_id: str, data: IntoIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "player.merge", data_admin.merge_players, player_id, data.into)


@router.delete("/players/{player_id}/merge")
def unmerge_player(player_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "player.merge", data_admin.merge_players, player_id, None)


class OffsiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    bracket_names: list[Annotated[str, Field(max_length=64)]] = Field(default=[], max_length=20)


@router.post("/offsite-players")
def add_offsite_player(data: OffsiteIn, session: SessionDep, actor: Staff):
    def change(session, name, bracket_names):
        pid = data_admin.add_player(session, name, bracket_names)
        return f"Off-site player {name} added as {pid}."

    return apply(session, actor, "player.offsite", change, data.name, data.bracket_names)


@router.delete("/offsite-players/{player_id}")
def remove_offsite_player(player_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "player.offsite", data_admin.remove_offsite_player, player_id)


# Bracket names (Challonge's, streams') tied to players, and the names said not to be someone


@router.get("/bracket-names", response_model=list[BracketName])
def list_bracket_names(session: SessionDep, actor: Staff):
    names = display_names(session)
    rows = session.exec(select(ChallongeAlias).order_by(ChallongeAlias.created_at.desc()))
    return [
        BracketName(key=a.name, user_id=a.user_id, player=names.get(a.user_id, a.user_id), created_at=a.created_at)
        for a in rows
    ]


class TieIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    player: str = Field(min_length=1, max_length=64)


@router.post("/bracket-names")
def tie_bracket_name(data: TieIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "bracket.tie", data_admin.set_bracket_name, data.name, data.player)


@router.delete("/bracket-names/{name}")
def untie_bracket_name(name: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "bracket.tie", data_admin.set_bracket_name, name, None)


@router.get("/rejections", response_model=list[Rejection])
def list_rejections(session: SessionDep, actor: Staff):
    names = display_names(session)
    rows = session.exec(select(NameRejection).order_by(NameRejection.created_at.desc()))
    return [
        Rejection(name=r.name, user_id=r.user_id, player=names.get(r.user_id), created_at=r.created_at) for r in rows
    ]


@router.delete("/rejections")
def remove_rejection(
    session: SessionDep,
    actor: Staff,
    name: Annotated[str, Query(max_length=64)],
    user_id: Annotated[str, Query(max_length=64)] = "",
):
    return apply(session, actor, "bracket.rejection", data_admin.remove_rejection, name, user_id)


# Tournaments


class TournamentAdminRow(BaseModel):
    id: str
    title: str
    original_title: str | None  # when renamed by hand
    matches: int
    first_match: datetime | None
    last_match: datetime | None
    organizer: str | None
    system: str | None
    major: bool
    major_by_hand: bool | None
    bracket_only: bool  # known by its bracket alone (Challonge, or entered by hand)
    team: bool
    challonge_url: str | None
    winner_by_hand: str | None
    winner_source: str | None
    event: str | None
    stage: str | None
    position: int | None


def tournament_rows(session: Session) -> list[TournamentAdminRow]:
    settings = site_settings.load(session)
    names = display_names(session)
    resolve = organizer_resolver(session, names)
    infos = {i.tournament_id: i for i in session.exec(select(TournamentInfo))}
    only = {c.tournament_id: c for c in session.exec(select(ChallongeTournament))}
    winners = {w.tournament_id: w for w in session.exec(select(TournamentWinner))}
    events = {e.tournament_id: e for e in session.exec(select(TournamentEvent))}
    counts = {
        tid: (n, first, last)
        for tid, n, first, last in session.exec(
            select(Match.tournament_id, func.count(), func.min(Match.created_at), func.max(Match.created_at)).group_by(
                Match.tournament_id
            )
        )
    }
    out = []
    for t in session.exec(select(Tournament)):
        info, ch, w, e = infos.get(t.id), only.get(t.id), winners.get(t.id), events.get(t.id)
        n, first, last = counts.get(t.id, (0, None, None))
        if ch:
            first = first or ch.started_at
            last = last or ch.ended_at or ch.started_at
        organizer = resolve(info.organizer_id, info.organizer_name) if info else None
        renamed = settings.tournament_titles.get(t.id)
        out.append(
            TournamentAdminRow(
                id=t.id,
                title=t.title,
                original_title=renamed.get("original") if renamed else None,
                matches=n,
                first_match=first,
                last_match=last,
                organizer=organizer.name if organizer else (info.organizer_name if info else None),
                system=info.system if info else None,
                major=site_settings.is_major(t.id, info.system if info else None, t.title, bool(ch and ch.major)),
                major_by_hand=settings.major_overrides.get(t.id),
                bracket_only=ch is not None,
                team=bool(ch and ch.team),
                challonge_url=(info.challonge_url if info else None) or (ch.url if ch else None) or None,
                winner_by_hand=names.get(w.player_id, w.player_id) if w else None,
                winner_source=w.source if w else None,
                event=e.event if e else None,
                stage=e.stage if e else None,
                position=e.position if e else None,
            )
        )
    return sorted(out, key=lambda r: r.last_match or datetime.min, reverse=True)


@router.get("/tournaments", response_model=list[TournamentAdminRow])
def list_admin_tournaments(session: SessionDep, actor: Staff):
    """Every tournament, the latest first."""
    return tournament_rows(session)


class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class MajorIn(BaseModel):
    major: bool | None


class TeamIn(BaseModel):
    team: bool


class WinnerIn(BaseModel):
    player: str = Field(min_length=1, max_length=64)
    source: str | None = Field(default=None, max_length=300)


class ChallongeIn(BaseModel):
    url: str | None = Field(default=None, max_length=300)


@router.put("/tournaments/{tournament_id}/title")
def rename_tournament(tournament_id: str, data: TitleIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.title", data_admin.rename_tournament, tournament_id, data.title)


@router.delete("/tournaments/{tournament_id}/title")
def reset_tournament_title(tournament_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.title", data_admin.rename_tournament, tournament_id, None)


@router.put("/tournaments/{tournament_id}/major")
def set_major(tournament_id: str, data: MajorIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.major", data_admin.set_major, tournament_id, data.major)


@router.put("/tournaments/{tournament_id}/team")
def set_team(tournament_id: str, data: TeamIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.team", data_admin.set_team_event, tournament_id, data.team)


@router.put("/tournaments/{tournament_id}/winner")
def set_winner(tournament_id: str, data: WinnerIn, session: SessionDep, actor: Staff):
    return apply(
        session, actor, "tournament.winner", data_admin.set_tournament_winner, tournament_id, data.player, data.source
    )


@router.delete("/tournaments/{tournament_id}/winner")
def remove_winner(tournament_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.winner", data_admin.set_tournament_winner, tournament_id, None, None)


@router.put("/tournaments/{tournament_id}/challonge")
def set_challonge(tournament_id: str, data: ChallongeIn, session: SessionDep, actor: Staff):
    """Links a site tournament to its Challonge bracket (empty unlinks it) and fetches the bracket now."""

    def change(session, tid, url):
        from ..services.challonge import fetch_challonge
        from ..services.challonge_import import set_challonge_url

        found = data_admin.find_tournament(session, tid)
        if session.get(ChallongeTournament, found.id):
            raise ValueError("A tournament known by its bracket alone keeps the link it was added with.")
        set_challonge_url(session, found.id, url)
        errors = fetch_challonge(session).errors if url else []
        said = f"{found.title}: Challonge {'link ' + url if url else 'link removed'}."
        return said + "".join(f" Error: {e}" for e in errors)

    url = (data.url or "").strip() or None
    return apply(session, actor, "tournament.challonge", change, tournament_id, url)


class StageIn(BaseModel):
    tournament: str = Field(min_length=1, max_length=200)
    stage: str | None = Field(default=None, max_length=100)


class EventIn(BaseModel):
    event: str = Field(min_length=1, max_length=100)
    stages: list[StageIn] = Field(min_length=1, max_length=20)


@router.put("/events")
def set_event(data: EventIn, session: SessionDep, actor: Staff):
    stages = [(s.tournament, s.stage) for s in data.stages]
    return apply(session, actor, "tournament.event", data_admin.set_tournament_event, data.event, stages)


@router.delete("/tournaments/{tournament_id}/event")
def leave_event(tournament_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.event", data_admin.set_tournament_event, None, [(tournament_id, None)])


@router.delete("/tournaments/{tournament_id}")
def delete_tournament(tournament_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.delete", data_admin.delete_tournament, tournament_id)


class IgnoredRow(BaseModel):
    id: str
    title: str | None
    created_at: datetime


@router.get("/ignored", response_model=list[IgnoredRow])
def list_ignored(session: SessionDep, actor: Staff):
    rows = session.exec(select(IgnoredTournament).order_by(IgnoredTournament.created_at.desc()))
    return [IgnoredRow(id=r.tournament_id, title=r.title, created_at=r.created_at) for r in rows]


@router.delete("/ignored/{tournament_id}")
def restore_tournament(tournament_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "tournament.restore", data_admin.restore_tournament, tournament_id)


class ChallongeTournamentIn(BaseModel):
    url: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1, max_length=200)
    organizer: str | None = Field(default=None, max_length=100)
    started: datetime | None = None
    ended: datetime | None = None
    team: bool = False
    major: bool = False


@router.post("/challonge-tournaments")
def add_challonge_tournament(data: ChallongeTournamentIn, session: SessionDep, actor: Staff):
    """Adds a tournament played only on Challonge: its bracket is read now."""

    def change(session, data):
        from ..services.challonge_import import add_challonge_tournament as add

        if data.ended and not data.started:
            raise ValueError("Give the start date too.")
        started = data.started.replace(tzinfo=UTC) if data.started and data.started.tzinfo is None else data.started
        ended = data.ended.replace(tzinfo=UTC) if data.ended and data.ended.tzinfo is None else data.ended
        try:
            row = add(
                session,
                data.url.strip(),
                data.title.strip(),
                (data.organizer or "").strip() or None,
                started,
                data.team,
                major=data.major,
                ended_at=ended,
            )
        except ValueError:
            raise
        except Exception as e:  # the bracket couldn't be read: a bad link, Challonge down
            raise ValueError(f"Couldn't read the bracket: {e}") from e
        when = row.started_at.date().isoformat() + (" (estimated)" if row.date_estimated else "")
        return f"{data.title}: added as {row.tournament_id}, {when}."

    return apply(session, actor, "tournament.add", change, data)


# Organizers


class OrganizerRow(BaseModel):
    id: str
    site_name: str | None
    shown: str
    name_by_hand: str | None
    into_id: str | None
    into_name: str | None
    tournaments: int


@router.get("/organizers", response_model=list[OrganizerRow])
def list_organizers(session: SessionDep, actor: Staff):
    names = display_names(session)
    resolve = organizer_resolver(session, names)
    aliases = {a.organizer_id: a for a in session.exec(select(OrganizerAlias))}
    found: dict[str, list] = {}
    for oid, oname in session.exec(select(TournamentInfo.organizer_id, TournamentInfo.organizer_name)):
        if oid:
            row = found.setdefault(oid, [oname, 0])
            row[0] = row[0] or oname
            row[1] += 1
    out = []
    for oid, (oname, n) in found.items():
        alias = aliases.get(oid)
        shown = resolve(oid, oname)
        into = alias.into_id if alias else None
        out.append(
            OrganizerRow(
                id=oid,
                site_name=oname,
                shown=shown.name if shown else (oname or oid),
                name_by_hand=alias.name if alias else None,
                into_id=into,
                into_name=(resolve(into, None).name if into and resolve(into, None) else None),
                tournaments=n,
            )
        )
    return sorted(out, key=lambda o: (-o.tournaments, o.shown.casefold()))


class OrganizerIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)  # "" removes the name set by hand
    into: str | None = Field(default=None, max_length=100)  # "" removes the merge


@router.put("/organizers/{organizer_id}")
def set_organizer(organizer_id: str, data: OrganizerIn, session: SessionDep, actor: Staff):
    return apply(session, actor, "organizer", data_admin.set_organizer, organizer_id, data.name, data.into)


@router.delete("/organizers/{organizer_id}")
def reset_organizer(organizer_id: str, session: SessionDep, actor: Staff):
    return apply(session, actor, "organizer", data_admin.set_organizer, organizer_id, None, None, True)


# Settings


class SettingOut(BaseModel):
    key: str
    kind: str
    label: list[str]
    hint: list[str]
    key_label: list[str]
    value_label: list[str]
    value: Any
    default: Any
    changed: bool
    updated_by: str | None
    updated_at: datetime | None


@router.get("/settings", response_model=list[SettingOut])
def list_settings(session: SessionDep, actor: Staff):
    values = site_settings.load(session)
    rows = {r.key: r for r in session.exec(select(SiteSetting))}
    return [
        SettingOut(
            key=s.key,
            kind=s.kind,
            label=list(s.label),
            hint=list(s.hint),
            key_label=list(s.key_label),
            value_label=list(s.value_label),
            value=getattr(values, s.key),
            default=s.default,
            changed=s.key in rows,
            updated_by=rows[s.key].updated_by if s.key in rows else None,
            updated_at=rows[s.key].updated_at if s.key in rows else None,
        )
        for s in site_settings.SPECS
        if s.kind != "hidden"
    ]


class SettingIn(BaseModel):
    value: Any


def visible_setting(key: str) -> site_settings.Spec:
    spec = site_settings.BY_KEY.get(key)
    if spec is None or spec.kind == "hidden":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such setting.")
    return spec


@router.put("/settings/{key}")
def save_setting(key: str, data: SettingIn, session: SessionDep, actor: Staff):
    spec = visible_setting(key)

    def change(session, key, value):
        site_settings.save(session, key, value, actor.nickname)
        return f"Setting «{spec.label[0]}» changed."

    return apply(session, actor, "setting", change, key, data.value)


@router.delete("/settings/{key}")
def reset_setting(key: str, session: SessionDep, actor: Staff):
    spec = visible_setting(key)

    def change(session, key):
        site_settings.save(session, key, None, actor.nickname)
        return f"Setting «{spec.label[0]}» back to its default."

    return apply(session, actor, "setting", change, key)


# The Challonge check and the log


class CheckIssue(BaseModel):
    tournament_id: str
    tournament: str
    kind: str
    label: str
    details: str
    match_id: str | None


@router.get("/checks/challonge", response_model=list[CheckIssue])
def challonge_issues(session: SessionDep, actor: Staff):
    """Where tournaments' Challonge brackets and their matches on the site disagree (app.cli check-challonge)."""
    from ..services.challonge_check import find_issues

    return [
        CheckIssue(
            tournament_id=i.tournament_id,
            tournament=i.tournament,
            kind=i.kind,
            label=i.label,
            details=i.details,
            match_id=i.match_id,
        )
        for i in find_issues(session)
    ]


class LogRow(BaseModel):
    id: int
    actor: str
    action: str
    summary: str
    created_at: datetime


@router.get("/log", response_model=list[LogRow])
def change_log(request: Request, session: SessionDep, actor: Staff, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    """The latest changes, each said in the reader's language (written in English, messages.py has the Russian)."""
    lang = request_lang(request)
    rows = session.exec(select(AdminAction).order_by(AdminAction.created_at.desc(), AdminAction.id.desc()).limit(limit))
    return [
        LogRow(id=r.id, actor=r.actor, action=r.action, summary=translate(r.summary, lang), created_at=r.created_at)
        for r in rows
    ]
