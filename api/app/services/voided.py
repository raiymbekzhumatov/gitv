"""Results an event organizer or admin voids by hand: a game annulled on the match page (models.AnnulledGame), and a
player removed from a tournament on its page (models.RemovedPlayer).

An annulled game stays on its match page, marked, but counts for nothing: no winner, no times, no picks or bans,
left out of the match's score (match_views.score_match) and of the statistics and Elo (stats/snapshot.build). A
removed player's matches in that tournament count for nothing the same way, for their opponents too; they leave its
table, and their Challonge-only matches there go as well. Both are undone by removing the row.

A cancelled game (AnnulledGame.cancelled) is one that was never played: a stray or test draft, a game entered by
mistake. It counts for nothing like an annulled one, whatever was entered for it by hand (its times and technical
defeat stay stored, to come back with it), and the match page leaves it out, listing it only for its editors.

A cancelled match (models.CancelledMatch) is a whole match never played: one stored with its games counts as if each
were annulled (so it still stands for its bracket match, which doesn't come back as a Challonge-only one), a
Challonge-only or hand-resolved one ("ch-...") is left out of the statistics; either leaves the match lists, and its
tournament's page lists it for its editors to bring back.
"""

from collections import defaultdict
from datetime import UTC, datetime

from sqlmodel import Session, select

from ..models import AnnulledGame, CancelledMatch, MatchDraft, MatchPlayer, RemovedPlayer
from .player_names import player_key


def annulled_drafts(session: Session, match_ids: list[str] | None = None) -> dict[str, str]:
    """{draft id: who annulled it}, for every game or those of the given matches."""
    query = select(AnnulledGame.draft_id, AnnulledGame.set_by)
    if match_ids is not None:
        query = query.where(AnnulledGame.match_id.in_(match_ids))
    return dict(session.exec(query).all())


def cancelled_drafts(session: Session, match_ids: list[str] | None = None) -> dict[str, str]:
    """{draft id: who cancelled it}, for every game or those of the given matches (a part of annulled_drafts)."""
    query = select(AnnulledGame.draft_id, AnnulledGame.set_by).where(AnnulledGame.cancelled)
    if match_ids is not None:
        query = query.where(AnnulledGame.match_id.in_(match_ids))
    return dict(session.exec(query).all())


def removed_players(session: Session, tournament_ids: list[str] | None = None) -> dict[str, set[str]]:
    """{tournament id: the player keys removed from it}."""
    query = select(RemovedPlayer.tournament_id, RemovedPlayer.player_id)
    if tournament_ids is not None:
        query = query.where(RemovedPlayer.tournament_id.in_(tournament_ids))
    out: dict[str, set[str]] = defaultdict(set)
    for tid, pid in session.exec(query):
        out[tid].add(pid)
    return out


def has_removed(players: list[MatchPlayer], merged: dict[str, str], removed: set[str]) -> bool:
    """Whether one of a match's players was removed from its tournament."""
    return bool(removed) and any(player_key(p, merged) in removed for p in players)


def annul_game(session: Session, draft_id: str, nickname: str, cancelled: bool = False) -> None:
    """Annuls the game, or cancels it (see the module). Raises LookupError when there's no such game."""
    draft = session.get(MatchDraft, draft_id)
    if draft is None:
        raise LookupError(draft_id)
    row = session.get(AnnulledGame, draft_id) or AnnulledGame(
        draft_id=draft_id, match_id=draft.match_id, set_by=nickname, created_at=datetime.now(UTC)
    )
    row.set_by, row.created_at, row.cancelled = nickname, datetime.now(UTC), cancelled
    session.add(row)
    session.commit()


def restore_game(session: Session, draft_id: str) -> bool:
    """Takes the annulment or cancellation back; returns whether the game was annulled or cancelled."""
    row = session.get(AnnulledGame, draft_id)
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True


def remove_player(session: Session, tournament_id: str, player_id: str, name: str, nickname: str) -> None:
    row = session.get(RemovedPlayer, (tournament_id, player_id)) or RemovedPlayer(
        tournament_id=tournament_id, player_id=player_id, name=name, set_by=nickname, created_at=datetime.now(UTC)
    )
    row.set_by, row.created_at = nickname, datetime.now(UTC)
    session.add(row)
    session.commit()


def restore_player(session: Session, tournament_id: str, player_id: str) -> bool:
    """Puts a removed player back; returns whether they were removed."""
    row = session.get(RemovedPlayer, (tournament_id, player_id))
    if row is None:
        return False
    session.delete(row)
    session.commit()
    return True


def cancelled_matches(session: Session, tournament_id: str | None = None) -> list[CancelledMatch]:
    query = select(CancelledMatch).order_by(CancelledMatch.created_at.desc())
    if tournament_id is not None:
        query = query.where(CancelledMatch.tournament_id == tournament_id)
    return list(session.exec(query))


def cancelled_match_ids(session: Session) -> set[str]:
    return set(session.exec(select(CancelledMatch.match_id)))


def cancel_match(session: Session, match_id: str, tournament_id: str, name: str, nickname: str) -> None:
    row = session.get(CancelledMatch, match_id) or CancelledMatch(
        match_id=match_id, tournament_id=tournament_id, name=name, set_by=nickname, created_at=datetime.now(UTC)
    )
    row.set_by, row.created_at = nickname, datetime.now(UTC)
    session.add(row)
    session.commit()


def restore_match(session: Session, match_id: str) -> CancelledMatch | None:
    """Takes the cancellation back; returns the row it was, or None when the match wasn't cancelled."""
    row = session.get(CancelledMatch, match_id)
    if row is None:
        return None
    session.delete(row)
    session.commit()
    return row
