"""Changes to the site's data made by hand: players' shown names, merged accounts, bracket names, off-site players,
tournament titles, winners, events and majors, organizers. One place for both the data page (routers/data_admin.py,
admins) and app.cli, so nothing needs a change in the code or a command on the server.

Each change returns a sentence saying what it did; a bad request raises ValueError with the reason.
"""

import hashlib
from datetime import UTC, datetime

from sqlmodel import Session, func, select

from ..models import (
    AdminAction,
    ChallongeAlias,
    ChallongeTournament,
    IgnoredTournament,
    Match,
    MatchPlayer,
    NameRejection,
    OffsitePlayer,
    OrganizerAlias,
    PlayerMerge,
    PlayerName,
    Tournament,
    TournamentEvent,
    TournamentInfo,
    TournamentWinner,
)
from . import site_settings
from .challonge import normalize


def now() -> datetime:
    return datetime.now(UTC)


def log(session: Session, actor: str | None, action: str, summary: str) -> None:
    """Writes the change into the data page's log (commits)."""
    if actor:
        session.add(AdminAction(actor=actor, action=action, summary=summary, created_at=now()))
        session.commit()


# Players


def find_player(session: Session, player: str) -> str:
    """The id of a player given by id or any nickname they played under, were renamed to, or are tied to by a bracket
    name."""
    ref = player.strip()
    if not ref:
        raise ValueError("Name a player: an id or a nickname.")
    ids = set(
        session.exec(
            select(MatchPlayer.user_id).where(
                (MatchPlayer.user_id == ref) | (func.lower(MatchPlayer.full_name) == ref.lower())
            )
        )
    )
    ids |= set(session.exec(select(PlayerName.user_id).where(func.lower(PlayerName.name) == ref.lower())))
    ids |= set(
        session.exec(
            select(OffsitePlayer.id).where((OffsitePlayer.id == ref) | (func.lower(OffsitePlayer.name) == ref.lower()))
        )
    )
    ids.discard(None)
    if not ids and (key := normalize(ref)) and (alias := session.get(ChallongeAlias, key)):
        ids = {alias.user_id}
    if not ids:
        raise ValueError(f"No player with id or nickname {ref!r}.")
    if len(ids) > 1:
        raise ValueError(f"{ref!r} is several players ({', '.join(sorted(ids))}); give the id instead.")
    return ids.pop()


def set_player_name(session: Session, player: str, name: str | None) -> str:
    """name None goes back to the nickname picked from their games."""
    user_id = find_player(session, player)
    current = session.get(PlayerName, user_id)
    name = " ".join((name or "").split()) or None
    if name is None:
        if current:
            session.delete(current)
    elif current:
        current.name = name
        session.add(current)
    else:
        session.add(PlayerName(user_id=user_id, name=name))
    session.commit()
    return f"Player {user_id}: " + (f"shown as {name}." if name else "back to the nickname from their games.")


def merge_players(session: Session, player: str, into: str | None) -> str:
    """Counts player's account as into's everywhere (one person, two site accounts); into None undoes it."""
    user_id = find_player(session, player)
    current = session.get(PlayerMerge, user_id)
    if into is None:
        if current:
            session.delete(current)
            session.commit()
        return f"Player {user_id} is on their own again."
    target = find_player(session, into)
    # Into an account that was itself merged: point at the final one; and anything merged into this one moves along
    # with it, so there are never chains.
    final = session.get(PlayerMerge, target)
    target = final.into_id if final else target
    if target == user_id:
        raise ValueError("That's the same account.")
    for row in session.exec(select(PlayerMerge).where(PlayerMerge.into_id == user_id)):
        row.into_id = target
        session.add(row)
    session.merge(PlayerMerge(user_id=user_id, into_id=target, created_at=now()))
    session.commit()
    return f"Player {user_id} now counts as {target}."


def set_bracket_name(session: Session, name: str, player: str | None) -> str:
    """Ties a bracket's (Challonge's, a stream's) name to a player; player None unties it."""
    key = normalize(name)
    if not key:
        raise ValueError(f"{name!r} has no letters or digits.")
    current = session.get(ChallongeAlias, key)
    if player is None:
        if current:
            session.delete(current)
        session.commit()
        return f"Bracket name {name!r} is no longer tied to anyone."
    user_id = find_player(session, player)
    session.merge(ChallongeAlias(name=key, user_id=user_id, created_at=now()))
    # Whoever said this name isn't them was wrong about this player, or the name was hidden: not any more
    for row in session.exec(select(NameRejection).where(NameRejection.name == key)):
        if row.user_id in ("", user_id):
            session.delete(row)
    session.commit()
    return f"Bracket name {name!r} is now player {user_id}."


def remove_rejection(session: Session, name: str, user_id: str) -> str:
    row = session.get(NameRejection, (name, user_id))
    if row is None:
        raise ValueError("No such rule.")
    session.delete(row)
    session.commit()
    return f"{name!r} may be suggested for {user_id or 'anyone'} again."


def add_player(session: Session, name: str, bracket_names: list[str]) -> str:
    """Adds a person who never played on the site, and ties their bracket names to them. Returns their id."""
    from .events import slug

    name = " ".join(name.split())
    if not name:
        raise ValueError("Give the player a name.")
    # A name with no Latin letters or digits ("Японец") gets a short hash of itself instead.
    pid = "offsite-" + (slug(name) or hashlib.sha1(name.encode()).hexdigest()[:8])
    session.merge(OffsitePlayer(id=pid, name=name, created_at=now()))
    session.commit()
    for n in bracket_names:
        if n.strip():
            set_bracket_name(session, n, pid)
    return pid


def remove_offsite_player(session: Session, player_id: str) -> str:
    row = session.get(OffsitePlayer, player_id)
    if row is None:
        raise ValueError("No such off-site player.")
    for alias in session.exec(select(ChallongeAlias).where(ChallongeAlias.user_id == player_id)):
        session.delete(alias)
    session.delete(row)
    session.commit()
    return f"Off-site player {row.name} removed, with their bracket names."


# Tournaments


def find_tournament(session: Session, ref: str) -> Tournament:
    ref = ref.strip()
    found = (
        session.get(Tournament, ref)
        or session.exec(select(Tournament).where(func.lower(Tournament.title) == ref.lower())).first()
    )
    if found is None:
        raise ValueError(f"No tournament with id or title {ref!r}.")
    return found


def rename_tournament(session: Session, tournament: str, title: str | None) -> str:
    """Shows the tournament under title from now on, also after the sync reads it again; None goes back to the
    title it had before it was first renamed."""
    found = find_tournament(session, tournament)
    titles = dict(site_settings.load(session).tournament_titles)
    current = titles.get(found.id)
    title = " ".join((title or "").split()) or None
    if title is None:
        if not current:
            return f"{found.title}: not renamed."
        found.title = current.get("original") or found.title
        titles.pop(found.id)
    else:
        if len(title) > 200:
            raise ValueError("The title is too long.")
        titles[found.id] = {"title": title, "original": (current or {}).get("original") or found.title}
        found.title = title
    session.add(found)
    session.commit()
    site_settings.save(session, "tournament_titles", titles, None)
    return f"Tournament {found.id}: titled {found.title!r}."


def set_major(session: Session, tournament: str, major: bool | None) -> str:
    """Counts the tournament as a major (True) or not (False) whatever its title says; None goes back to the rule."""
    found = find_tournament(session, tournament)
    overrides = dict(site_settings.load(session).major_overrides)
    if major is None:
        overrides.pop(found.id, None)
    else:
        overrides[found.id] = major
    site_settings.save(session, "major_overrides", overrides, None)
    said = {None: "a major by the rule again", True: "a major", False: "not a major"}[major]
    return f"{found.title}: {said}."


def set_team_event(session: Session, tournament: str, team: bool) -> str:
    found = find_tournament(session, tournament)
    row = session.get(ChallongeTournament, found.id)
    if row is None:
        raise ValueError("Only a tournament known by its bracket alone can be marked a team event here.")
    row.team = team
    session.add(row)
    session.commit()
    return f"{found.title}: {'a team event' if team else 'not a team event'}."


def set_tournament_winner(session: Session, tournament: str, player: str | None, source: str | None) -> str:
    """player: id or any nickname they played under in it; None removes the winner set by hand."""
    found = find_tournament(session, tournament)
    current = session.get(TournamentWinner, found.id)
    if player is None:
        if current:
            session.delete(current)
            session.commit()
        return f"{found.title}: winner set by hand removed."
    ref = player.strip()
    ids = set(
        session.exec(
            select(MatchPlayer.user_id)
            .join(Match, Match.id == MatchPlayer.match_id)
            .where(
                Match.tournament_id == found.id,
                (MatchPlayer.user_id == ref) | (func.lower(MatchPlayer.full_name) == ref.lower()),
            )
        )
    )
    ids.discard(None)
    if not ids:
        # Someone known by their bracket alone, or by a nickname from another tournament
        ids = {find_player(session, ref)}
    if len(ids) != 1:
        raise ValueError(f"{ref!r} isn't exactly one player of {found.title}.")
    user_id = ids.pop()
    row = current or TournamentWinner(tournament_id=found.id, player_id=user_id, created_at=now())
    row.player_id, row.source = user_id, (source or "").strip() or None
    session.add(row)
    session.commit()
    return f"{found.title}: winner is {ref} ({user_id}), used when the final has no result."


def set_tournament_event(session: Session, event: str | None, stages: list[tuple[str, str | None]]) -> str:
    """Makes the tournaments (ids or exact titles, in stage order, each with its stage's name or None for its title)
    the stages of one event; event None takes them out of their event."""
    found = [(find_tournament(session, ref), label) for ref, label in stages]
    if not found:
        raise ValueError("Name the event's tournaments.")
    event = " ".join((event or "").split()) or None
    for position, (t, label) in enumerate(found):
        current = session.get(TournamentEvent, t.id)
        if event is None:
            if current:
                session.delete(current)
            continue
        session.merge(
            TournamentEvent(
                tournament_id=t.id,
                event=event,
                stage=(label or "").strip() or None,
                position=position,
                created_at=now(),
            )
        )
    session.commit()
    if event is None:
        return f"{', '.join(t.title for t, _ in found)}: no longer stages of an event."
    return f"{event}: " + ", ".join(label or t.title for t, label in found) + "."


def delete_tournament(session: Session, tournament: str) -> str:
    from .tournament_admin import delete_tournaments

    found = find_tournament(session, tournament)
    title = found.title
    counts = delete_tournaments(session, [found.id])
    return f"{title} deleted ({counts['matches']} matches); the sync won't bring it back."


def restore_tournament(session: Session, tournament_id: str) -> str:
    row = session.get(IgnoredTournament, tournament_id)
    if row is None:
        raise ValueError("That tournament isn't on the ignore list.")
    session.delete(row)
    session.commit()
    return f"{row.title or tournament_id}: the sync imports it again within the hour."


# Organizers


def find_organizer(session: Session, ref: str) -> str:
    """An organizer's site user id, from the id, their name on the site or the name set by hand."""
    ref = ref.strip()
    ids = {
        oid
        for oid, name in session.exec(select(TournamentInfo.organizer_id, TournamentInfo.organizer_name).distinct())
        if oid and (oid == ref or (name or "").casefold() == ref.casefold())
    }
    ids |= {
        a.organizer_id for a in session.exec(select(OrganizerAlias)) if a.name and a.name.casefold() == ref.casefold()
    }
    if len(ids) != 1:
        raise ValueError(f"{ref!r} isn't exactly one organizer (an id or their name on the site).")
    return ids.pop()


def set_organizer(
    session: Session, ref: str, name: str | None = None, into: str | None = None, clear: bool = False
) -> str:
    """Shows an organizer under a name of their own ("" removes it) and/or as another organizer ("" removes it);
    clear removes both."""
    oid = find_organizer(session, ref)
    row = session.get(OrganizerAlias, oid)
    if clear:
        if row:
            session.delete(row)
        session.commit()
        return f"Organizer {oid}: shown as on the site again."
    target = find_organizer(session, into) if into else None
    if target == oid:
        raise ValueError("That's the same organizer.")
    row = row or OrganizerAlias(organizer_id=oid, created_at=now())
    if name is not None:
        row.name = " ".join(name.split()) or None
    if into is not None:
        row.into_id = target
    if not row.name and not row.into_id:
        if row in session:
            session.delete(row)
        session.commit()
        return f"Organizer {oid}: shown as on the site again."
    session.add(row)
    session.commit()
    said = [f"shown as {row.name!r}" if row.name else None, f"counts as {row.into_id}" if row.into_id else None]
    return f"Organizer {oid}: " + ", ".join(filter(None, said)) + "."
