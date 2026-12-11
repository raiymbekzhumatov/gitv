"""The current user."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import func, select

from ..database import SessionDep
from ..dependencies import get_current_active_user
from ..models import NICKNAME_PATTERN, User, UserPublic
from ..rate_limit import rate_limit
from ..security import clear_session_cookie
from ..services.discord_players import unlink_user
from ..services.organizers import user_organizers
from ..services.player_names import display_names, merges

router = APIRouter(prefix="/users", tags=["users"])


class NicknameUpdate(BaseModel):
    nickname: str = Field(min_length=3, max_length=32, pattern=NICKNAME_PATTERN)


def own_view(session: SessionDep, user: User) -> UserPublic:
    """The member as they see themselves: with the organizers whose tournaments they run, for the site to show them
    the tools of those tournaments."""
    return UserPublic.model_validate(user, update={"organizers": sorted(user_organizers(session, user))})


@router.get("/me", response_model=UserPublic)
def read_users_me(
    current_user: Annotated[User, Depends(get_current_active_user)],
    session: SessionDep,
):
    return own_view(session, current_user)


@router.patch("/me", response_model=UserPublic, dependencies=[Depends(rate_limit("nickname", 10, 3600, per="user"))])
def update_users_me(
    data: NicknameUpdate,
    current_user: Annotated[User, Depends(get_current_active_user)],
    session: SessionDep,
):
    # Same case-insensitive uniqueness as sign-up; changing only the capitals of your own nickname is allowed.
    taken = session.exec(
        select(User).where(func.lower(User.nickname) == data.nickname.lower(), User.id != current_user.id)
    ).first()
    if taken:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This nickname is taken.")
    current_user.nickname = data.nickname
    session.add(current_user)
    try:
        session.commit()
    except IntegrityError as error:  # taken just now
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This nickname is taken.") from error
    session.refresh(current_user)
    return own_view(session, current_user)


@router.post("/me/sign-out-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def sign_out_everywhere(
    response: Response,
    current_user: Annotated[User, Depends(get_current_active_user)],
    session: SessionDep,
):
    """Ends every session of the user, on every device: tokens carry the version they were issued under, and
    get_current_user turns away any that isn't the current one. This browser's cookie goes too."""
    current_user.token_version += 1
    session.add(current_user)
    session.commit()
    clear_session_cookie(response)


class LinkedPlayer(BaseModel):
    id: str
    name: str


class DiscordLink(BaseModel):
    """The member's Discord account as GITV knows it (never its id) and the tournament player it's tied to."""

    username: str | None
    confirmed_at: datetime | None
    player: LinkedPlayer | None


def discord_link(session: SessionDep, user: User) -> DiscordLink:
    player = None
    if user.player_id:
        pid = merges(session).get(user.player_id, user.player_id)
        player = LinkedPlayer(id=pid, name=display_names(session).get(pid, pid))
    return DiscordLink(username=user.discord_username, confirmed_at=user.discord_confirmed_at, player=player)


@router.get("/me/discord", response_model=DiscordLink)
def read_my_discord(current_user: Annotated[User, Depends(get_current_active_user)], session: SessionDep):
    """Tying happens on "Connect Discord": a Discord sign-in (routers/discord.py, ?link=1)."""
    return discord_link(session, current_user)


@router.delete("/me/discord", response_model=DiscordLink)
def disconnect_my_discord(current_user: Annotated[User, Depends(get_current_active_user)], session: SessionDep):
    """Unties the account from its player: the stream API finds them by neither their Discord id nor username."""
    unlink_user(session, current_user)
    return discord_link(session, current_user)
