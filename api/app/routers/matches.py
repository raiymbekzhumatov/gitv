"""Imported tournament matches, public: the matches list and everything the match page shows.

The response models live in schemas/matches.py and what the pages show is computed in services/match_views.py."""

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import func, select

from ..database import MAX_ROW_ID, SessionDep
from ..dependencies import get_current_result_editor
from ..models import (
    CancelledMatch,
    IgnoredTournament,
    LiveMatch,
    LiveMatchResult,
    Match,
    MatchDraft,
    MatchPlayer,
    MatchWinner,
    Tournament,
    User,
)
from ..rate_limit import rate_limit
from ..schemas.matches import (
    CancelledMatchOut,
    Character,  # noqa: F401 -- other routers import it from here
    CharacterArt,
    GameResultIn,
    GroupedPage,
    LiveMatchOut,
    LiveResultIn,
    LiveTournament,
    MatchDetail,
    MatchPage,
    Organizer,  # noqa: F401 -- other routers import it from here
    PopularAbyss,
    PopularCharacters,
    RefetchOut,
    TechnicalDefeatIn,
    TopPick,
    TournamentItem,
    UnresolvedMatch,
    WinnerIn,
)
from ..services import manual_results, voided
from ..services.aspig_import import running_tournaments
from ..services.draft_actions import refetch_match
from ..services.draft_links import OFF_SITE
from ..services.events import running_together
from ..services.match_checks import tidy_title
from ..services.match_views import (
    SITE_SOURCE,
    challonge_match_detail,
    grouped_page,
    live_matches,
    match_detail,
    match_page,
    organizers,  # noqa: F401 -- other routers import it from here
    summaries,  # noqa: F401 -- kept importable from here
    unresolved_matches,
)
from ..services.nexus_import import running_tournaments as nexus_running
from ..services.organizers import can_run_tournament
from ..services.stats import latest_top_pick, popular_characters, settled_phase, snapshot
from ..services.stats.elo import live_weights
from ..services.sync import live_tournaments
from ..services.tournament_info import discord_link
from .abyss import current_id, phases

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("", response_model=MatchPage)
def list_matches(
    session: SessionDep,
    q: Annotated[str, Query(max_length=64)] = "",
    tournament: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=MAX_ROW_ID)] = 0,
):
    """Last played first. q matches a player's name (any nickname they played under) or the tournament title."""
    return match_page(session, q, tournament, limit, offset)


@router.get("/by-tournament", response_model=GroupedPage)
def list_matches_by_tournament(
    session: SessionDep,
    q: Annotated[str, Query(max_length=64)] = "",
    tournament: str | None = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 3,
    offset: Annotated[int, Query(ge=0, le=MAX_ROW_ID)] = 0,
):
    """Matches grouped by tournament, the most recent tournament first; paged by tournament so a group is
    never split. Same filters as the flat list."""
    return grouped_page(session, q, tournament, limit, offset)


@router.get("/popular-characters", response_model=PopularCharacters | None)
def list_popular_characters(
    session: SessionDep, limit: int = Query(5, ge=1, le=20), tournament: str | None = None, abyss: bool = False
):
    """The most popular characters of all time, of one tournament, or (abyss, for the home page) of the current Abyss
    phase once a tournament has been played on it, else of the one before; of all time while no phase has seen one.
    Picks and bans both count."""
    snap = snapshot(session)
    ordered = phases(session) if abyss else []
    phase = settled_phase(snap, ordered, date.today())
    days = (phase.starts_on, phase.ends_on) if phase else None
    data = popular_characters(snap, tournament, count=limit, days=days)
    if data is None:
        return None
    if phase:
        data["abyss"] = PopularAbyss(
            id=phase.id, version=phase.version, starts_on=phase.starts_on, current=phase.id == current_id(ordered)
        )
    for c in data["characters"]:
        a = snap.agents.get(c["character"])
        c["character"] = CharacterArt(
            id=c["character"],
            name=(a and (a.name_en or a.name_ru)) or c["character"],
            name_ru=a and a.name_ru,
            icon=a and a.icon,
            rarity=a and a.rarity,
            splash=a and a.splash,
            card=a and a.card,
        )
    return data


@router.get("/top-pick", response_model=TopPick | None)
def top_pick(session: SessionDep):
    """The most picked character of the latest tournament, for the home page."""
    return latest_top_pick(snapshot(session))


@router.get("/unresolved", response_model=list[UnresolvedMatch])
def list_unresolved(session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]):
    """Matches without a result in the tournaments the editor runs (organizers.can_run_tournament: all of them for
    event organizers and admins, a member granted organizers only theirs), newest first: for them to set the winner by
    hand on the match page. Team events aren't in the statistics, so not here either."""
    return unresolved_matches(session, editor)


@router.get("/live-tournaments", response_model=list[LiveTournament])
def list_live_tournaments(session: SessionDep):
    """Tournaments running on the site now (from its public list, asked for at most once an hour), the ones weighing
    most in the Elo rating first, then the newest; not those whose final already has a winner on Challonge. A qualifier
    round's groups are one."""
    ignored = set(session.exec(select(IgnoredTournament.tournament_id))) | snapshot(session, "full").decided
    # The tournament site's, Aspig's running on aspig.gg and genshin.nexus's
    running = live_tournaments() + running_tournaments(session) + nexus_running(session)
    items = [t for t in running if t["_id"] not in ignored]
    counts = dict(
        session.exec(
            select(Match.tournament_id, func.count(Match.id))
            .where(Match.tournament_id.in_([t["_id"] for t in items]))
            .group_by(Match.tournament_id)
        ).all()
    )
    titles = {t["_id"]: t["title"] if t.get("_titled") else tidy_title(t.get("title", "")) for t in items}
    together = running_together(session, items, titles)
    rows = [
        LiveTournament(
            id=r.id,
            title=r.title or titles[t["_id"]],
            system=((t.get("system") or {}).get("main") or {}).get("title"),
            started_at=t.get("createdAt"),
            image=t.get("image"),
            imported_matches=sum(counts.get(m["_id"], 0) for m in r.tournaments),
            discord=discord_link(t.get("links")),
            members=[m["_id"] for m in r.tournaments],
        )
        for r in together
        for t in r.tournaments[:1]
    ]
    by_tournament = live_weights(session, items)
    weights = {r.id: max(by_tournament[t["_id"]] for t in r.tournaments) for r in together}
    return sorted(rows, key=lambda r: (weights[r.id], r.started_at.timestamp() if r.started_at else 0), reverse=True)


@router.get("/live-matches", response_model=list[LiveMatchOut])
def list_live_matches(session: SessionDep, tournament: str | None = None):
    """Unfinished matches of the tournaments running now (kept by the live poll, at most two minutes old), the
    ones being played first, then by when they were set up; each game links to its draft on the tournament site.
    A match begun that hasn't moved on for STALLED is left out."""
    return live_matches(session, tournament)


@router.put("/live-matches/{live_id}/result", status_code=status.HTTP_204_NO_CONTENT)
def resolve_live_match(
    live_id: str, data: LiveResultIn, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Resolves an upcoming match that won't be played on the tournament site by hand: a technical win for one of
    them (counted like a forfeit marked on Challonge), or side None, "won't be played". It leaves the upcoming
    matches; an admin or the tournament's organizer only."""
    m = session.get(LiveMatch, live_id)
    row = session.get(LiveMatchResult, live_id)
    if m is None and row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such match.")
    tournament_id = m.tournament_id if m else row.tournament_id
    if not can_run_tournament(session, editor, tournament_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only fill in results of your own tournaments."
        )
    if m is not None:
        row = row or LiveMatchResult(
            id=live_id,
            tournament_id=m.tournament_id,
            created_at=m.created_at,
            player1_name="",
            player2_name="",
            set_by="",
            set_at=datetime.now(UTC),
        )
        row.player1_id, row.player1_name, row.player2_id, row.player2_name = (
            m.player1_id,
            m.player1_name,
            m.player2_id,
            m.player2_name,
        )
    winner = None
    if data.side is not None:
        if data.side not in (0, 1):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No such side in this match.")
        winner = (row.player1_id, row.player2_id)[data.side]
        if winner is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This player has no page on the site, so they can't be set as the winner.",
            )
    row.winner_id, row.set_by, row.set_at = winner, editor.nickname, datetime.now(UTC)
    session.add(row)
    session.commit()


@router.delete("/live-matches/{live_id}/result", status_code=status.HTTP_204_NO_CONTENT)
def unresolve_live_match(
    live_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Takes the result set by hand back: the match is upcoming again (while the tournament site still has it)."""
    row = session.get(LiveMatchResult, live_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This match wasn't resolved by hand.")
    if not can_run_tournament(session, editor, row.tournament_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only fill in results of your own tournaments."
        )
    session.delete(row)
    session.commit()


@router.get("/tournaments", response_model=list[TournamentItem])
def list_match_tournaments(session: SessionDep):
    """Tournaments with imported matches, newest first, for the matches filter."""
    rows = session.exec(
        select(Tournament.id, Tournament.title, func.count(Match.id), func.max(Match.created_at))
        .join(Match, Match.tournament_id == Tournament.id)
        .group_by(Tournament.id)
        .order_by(func.max(Match.created_at).desc())
    ).all()
    return [TournamentItem(id=i, title=t, matches=n, last_match=last) for i, t, n, last in rows]


@router.get("/cancelled", response_model=list[CancelledMatchOut])
def list_cancelled_matches(session: SessionDep, tournament: str):
    """The tournament's matches cancelled by hand as never played, last first, for its editors to bring back."""
    return [
        CancelledMatchOut(id=r.match_id, name=r.name, cancelled_by=r.set_by, cancelled_at=r.created_at)
        for r in voided.cancelled_matches(session, tournament)
    ]


@router.get("/{match_id}", response_model=MatchDetail)
def read_match(match_id: str, session: SessionDep):
    m = session.get(Match, match_id)
    if m is None:
        detail = challonge_match_detail(session, match_id) if match_id.startswith("ch-") else None
        if detail is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such match.")
        return detail
    return match_detail(session, m)


# Results filled in by hand on the match page (services/manual_results.py)


def fresh_detail(session: SessionDep, m: Match) -> MatchDetail:
    """The match as it is now, right after a change to it. match_detail reads the match's games and its winner set by
    hand from the database, and the rest (its Challonge result, whether its tournament runs) doesn't change with an
    edit here, so the snapshot at hand will do. Asking for it starts a rebuild with the change in the background,
    which the rest of the site shows once ready. A build here (fresh=True) took seconds, and every request needing
    statistics waited for it on the snapshot's lock."""
    return match_detail(session, m)


def editable_match(session: SessionDep, match_id: str, editor: User) -> Match:
    m = session.get(Match, match_id)
    if m is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such match.")
    if not can_run_tournament(session, editor, m.tournament_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only fill in results of your own tournaments."
        )
    return m


def match_draft(session: SessionDep, m: Match, draft_id: str) -> MatchDraft:
    d = session.get(MatchDraft, draft_id)
    if d is None or d.match_id != m.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such game in this match.")
    return d


@router.put("/{match_id}/games/{draft_id}/result", response_model=MatchDetail)
def fill_game_result(
    match_id: str,
    draft_id: str,
    data: GameResultIn,
    session: SessionDep,
    editor: Annotated[User, Depends(get_current_result_editor)],
):
    """Enters a game's times by hand, missing or not: each player's room times (0 for one still unknown) and
    restarts. They win over the draft site's until removed."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    entries = [manual_results.Entry(slot=p.slot, rooms=p.rooms, restarts=p.restarts) for p in data.players]
    try:
        manual_results.set_game_result(session, draft_id, entries, editor.nickname)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    return fresh_detail(session, m)


@router.delete("/{match_id}/games/{draft_id}/result", response_model=MatchDetail)
def clear_game_result(
    match_id: str, draft_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Removes the times filled in by hand: the game goes back to what the draft site has."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    if not manual_results.clear_game_result(session, draft_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This game has no times filled in by hand.")
    return fresh_detail(session, m)


@router.put("/{match_id}/games/{draft_id}/technical", response_model=MatchDetail)
def set_technical_defeat(
    match_id: str,
    draft_id: str,
    data: TechnicalDefeatIn,
    session: SessionDep,
    editor: Annotated[User, Depends(get_current_result_editor)],
):
    """Gives a player a technical defeat in a game by hand: it comes before whatever the game's times say, and a
    running tournament's match gets its result from it at once (match_checks.match_outcome)."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    try:
        manual_results.set_technical_defeat(session, draft_id, data.slot, editor.nickname)
    except ValueError as e:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    return fresh_detail(session, m)


@router.delete("/{match_id}/games/{draft_id}/technical", response_model=MatchDetail)
def clear_technical_defeat(
    match_id: str, draft_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Removes the technical defeat given by hand: the game's result comes from its times again."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    if not manual_results.clear_technical_defeat(session, draft_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This game has no technical defeat given by hand."
        )
    return fresh_detail(session, m)


@router.put("/{match_id}/games/{draft_id}/annulled", response_model=MatchDetail)
def annul_game(
    match_id: str, draft_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Annuls a game's result: it stays on the page but counts for nothing, in the match's score, the statistics and
    Elo alike (services/voided.py), until taken back."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    voided.annul_game(session, draft_id, editor.nickname)
    return fresh_detail(session, m)


@router.put("/{match_id}/games/{draft_id}/cancelled", response_model=MatchDetail)
def cancel_game(
    match_id: str, draft_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Cancels a game that was never played: it leaves the match page and counts for nothing, whatever times or
    technical defeat were entered for it by hand (services/voided.py), until taken back like an annulment."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    voided.annul_game(session, draft_id, editor.nickname, cancelled=True)
    return fresh_detail(session, m)


@router.delete("/{match_id}/games/{draft_id}/annulled", response_model=MatchDetail)
def restore_game(
    match_id: str, draft_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Takes the annulment or cancellation back: the game counts (and shows) again."""
    m = editable_match(session, match_id, editor)
    match_draft(session, m, draft_id)
    if not voided.restore_game(session, draft_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This game wasn't annulled.")
    return fresh_detail(session, m)


# Whole matches cancelled as never played (services/voided.py)


def check_runs(session: SessionDep, editor: User, tournament_id: str) -> None:
    if not can_run_tournament(session, editor, tournament_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can only fill in results of your own tournaments."
        )


@router.put("/{match_id}/cancelled", status_code=status.HTTP_204_NO_CONTENT)
def cancel_match(match_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]):
    """Cancels a whole match as never played: one stored with its games, a Challonge-only bracket match or one
    resolved by hand. It leaves the match lists and counts for nothing in the statistics and Elo, until taken back."""
    m = session.get(Match, match_id)
    if m is not None:
        check_runs(session, editor, m.tournament_id)
        first = session.exec(
            select(MatchDraft.id).where(MatchDraft.match_id == m.id).order_by(MatchDraft.game_no)
        ).first()
        names = session.exec(
            select(MatchPlayer.full_name).where(MatchPlayer.draft_id == first).order_by(MatchPlayer.slot)
        ).all()
        tournament_id = m.tournament_id
    else:
        cm = snapshot(session).challonge_matches.get(match_id)
        if cm is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such match.")
        check_runs(session, editor, cm.tournament_id)
        names, tournament_id = list(cm.names.values()), cm.tournament_id
    voided.cancel_match(session, match_id, tournament_id, " – ".join(names) or match_id, editor.nickname)


@router.delete("/{match_id}/cancelled", status_code=status.HTTP_204_NO_CONTENT)
def restore_match(match_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]):
    """Takes the cancellation back: the match is listed and counts again."""
    row = session.get(CancelledMatch, match_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This match wasn't cancelled.")
    check_runs(session, editor, row.tournament_id)
    voided.restore_match(session, match_id)


@router.put("/{match_id}/winner", response_model=MatchDetail)
def set_winner(
    match_id: str, data: WinnerIn, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]
):
    """Sets the match's winner by hand, whatever decided it before (none, the bracket, the times, a technical defeat):
    the winner set by hand comes first in match_checks.match_outcome, until removed."""
    m = editable_match(session, match_id, editor)
    current = session.get(MatchWinner, m.id)
    detail = match_detail(session, m)
    if not 0 <= data.side < len(detail.sides):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No such side in this match.")
    player = detail.sides[data.side].user_id
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This player has no page on the site, so they can't be set as the winner.",
        )
    row = current or MatchWinner(match_id=m.id, player_id=player, created_at=datetime.now(UTC))
    row.player_id, row.source, row.created_at = player, SITE_SOURCE + editor.nickname, datetime.now(UTC)
    session.add(row)
    session.commit()
    return fresh_detail(session, m)


@router.delete("/{match_id}/winner", response_model=MatchDetail)
def clear_winner(match_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]):
    """Removes the winner set by hand: the result comes from the bracket and the games again."""
    m = editable_match(session, match_id, editor)
    current = session.get(MatchWinner, m.id)
    if current is not None:
        session.delete(current)
        session.commit()
    return fresh_detail(session, m)


@router.post(
    "/{match_id}/refetch",
    response_model=RefetchOut,
    dependencies=[Depends(rate_limit("refetch-match", 20, 600, per="user"))],
)
def refetch(match_id: str, session: SessionDep, editor: Annotated[User, Depends(get_current_result_editor)]):
    """Reads the match's games again from the draft site (draft_actions.refetch_match), for a result that changed
    there since it was stored: a game with times filled in by hand keeps them. 502 when no game could be read."""
    m = editable_match(session, match_id, editor)
    if m.tournament_id.startswith(OFF_SITE) or "-" in m.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This match isn't on the draft site.")
    done = refetch_match(session, m.id)
    if done.games == 0 and done.errors:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="The draft site didn't answer. Try again later."
        )
    session.expire_all()
    return RefetchOut(games=done.games, kept=done.kept, errors=len(done.errors), match=fresh_detail(session, m))
