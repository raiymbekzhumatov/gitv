"""Players tied to their Discord account, for the stream API's Discord bots (routers/stream_api.py).

A GITV member ties their account to the tournament player they are with "Connect Discord" on their profile page: the
site signs them in with Discord again (OAuth2, scope identify), so their Discord id and username are confirmed, and
the tie is made when the draft site's profile of exactly one player shows that Discord username (DiscordName, read
again every week by the sync: the draft site signs its players in with Discord too, but gives out no ids). One player
per account and one account per player (a unique index on user.player_id). Each sign-in refreshes the username and
the time it was confirmed; disconnecting unties them, and the stream API finds them no more.

The Discord id is how a bot finds the player by an @mention; it is kept for that alone and never shown. A player is
their account after the merges of merge-players, so a lookup reaches whichever account they play on now.
"""

import logging
import re
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from ..models import DiscordName, MatchPlayer, User
from .darte import API
from .player_names import merges

log = logging.getLogger(__name__)

# Discord usernames since the 2023 rename: 2 to 32 of lower-case letters, digits, "_" and "."
USERNAME = re.compile(r"[a-z0-9_.]{2,32}")
DISCORD_ID = re.compile(r"\d{17,20}")  # a snowflake
# The draft site's user ids; the others are Aspig's, bracket-only players and the like.
SITE_ID = re.compile(r"[0-9a-f]{24}")
RECHECK = timedelta(days=7)
BATCH = 150  # profiles read per sync, so a first run doesn't ask the site for every player at once
PAUSE = 0.3


def clean_username(raw: str) -> str | None:
    """The username as Discord has it: spaces at the ends and one leading @ dropped, lower case. None when it can't be
    a Discord username."""
    name = raw.strip().removeprefix("@").lower()
    return name if USERNAME.fullmatch(name) else None


def accounts_of(pid: str, merged: dict[str, str]) -> set[str]:
    return {pid} | {a for a, into in merged.items() if into == pid}


def aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def refresh_names(session: Session, client: httpx.Client | None = None, limit: int | None = BATCH) -> int:
    """Reads the Discord name of the players never checked or checked longest ago (none sooner than a week after the
    last time), at most `limit` of them (None: all due). Stops quietly when the site doesn't answer; the next sync goes
    on from there. Returns the profiles read."""
    now = datetime.now(UTC)
    ids = {i for i in session.exec(select(MatchPlayer.user_id).distinct()) if i and SITE_ID.fullmatch(i)}
    checked = {r.user_id: aware(r.checked_at) for r in session.exec(select(DiscordName))}
    due = sorted(
        (i for i in ids if i not in checked or checked[i] <= now - RECHECK),
        key=lambda i: (checked.get(i, datetime.min.replace(tzinfo=UTC)), i),
    )
    if limit is not None:
        due = due[:limit]
    done = 0
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        for n, uid in enumerate(due):
            if n:
                time.sleep(PAUSE)
            try:
                r = client.get(f"{API}/users/profile/{uid}")
                if r.status_code == 404:
                    name = None
                else:
                    raw = r.raise_for_status().json().get("discordName")
                    name = (raw.strip().lower() or None) if isinstance(raw, str) else None
            except (httpx.HTTPError, ValueError, AttributeError) as e:
                log.warning("discord names: %s: %s", uid, e)
                break
            session.merge(DiscordName(user_id=uid, name=name, checked_at=datetime.now(UTC)))
            done += 1
            if done % 50 == 0:
                session.commit()
        session.commit()
    finally:
        if own:
            client.close()
    return done


def players_named(session: Session, name: str, merged: dict[str, str]) -> set[str]:
    """The players whose draft-site Discord name is `name` (lower case)."""
    return {merged.get(u, u) for u in session.exec(select(DiscordName.user_id).where(DiscordName.name == name))}


def link_user(session: Session, user: User) -> str:
    """Ties a GITV account to the one player whose draft-site Discord name is its (just confirmed) username. Returns
    "linked", "already" (tied before: the tie stays), "none" (no player has that name), "ambiguous" (several do) or
    "taken" (the player is another account's: that tie stays)."""
    if user.player_id:
        return "already"
    name = clean_username(user.discord_username or "")
    merged = merges(session)
    found = players_named(session, name, merged) if name else set()
    if not found:
        return "none"
    if len(found) > 1:
        return "ambiguous"
    pid = found.pop()
    if session.exec(select(User.id).where(User.player_id.in_(accounts_of(pid, merged)))).first():
        return "taken"
    user.player_id = pid
    session.add(user)
    try:
        session.commit()
    except IntegrityError:  # tied to another account at this very moment
        session.rollback()
        return "taken"
    log.info("discord: %s tied to player %s", user.nickname, pid)
    return "linked"


def unlink_user(session: Session, user: User) -> None:
    if user.player_id:
        log.info("discord: %s untied from player %s", user.nickname, user.player_id)
    user.player_id = None
    session.add(user)
    session.commit()


def linked_users(session: Session, merged: dict[str, str]) -> dict[str, User]:
    """{player: the GITV account tied to them}."""
    users = session.exec(select(User).where(User.player_id != None)).all()  # noqa: E711
    return {merged.get(u.player_id, u.player_id): u for u in users}


def find_by_id(session: Session, discord_id: str) -> set[str]:
    user = session.exec(select(User).where(User.discord_id == discord_id)).first()
    if user is None or not user.player_id:
        return set()
    merged = merges(session)
    return {merged.get(user.player_id, user.player_id)}


def find_by_username(session: Session, name: str) -> set[str]:
    """The players whose tied account has this Discord username (clean_username's form). Several only when an old
    username is still stored for someone who hasn't signed in since renaming."""
    linked = linked_users(session, merges(session))
    return {pid for pid, u in linked.items() if (u.discord_username or "").lower() == name}


def discord_username(session: Session, pid: str) -> str | None:
    """The username of the Discord account tied to the player (never the id), None when there is none."""
    user = linked_users(session, merges(session)).get(pid)
    return user.discord_username if user else None
