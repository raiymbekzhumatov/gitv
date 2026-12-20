"""The predictions game on a year's top players page (/top/{year}): signed-in members pick who takes each place that
isn't out yet, and may change a pick until its place comes out. Once it does, the pick is exact (3 points), near (the
player is one place away, 1 point) or a miss.

Everything here is worked out from the places that are out, as everyone sees them: nothing tells who is still to come.
That is also why a player one place off counts as a miss until their own place is out. A super admin sees the drafts,
so they can't play.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from ..database import SessionDep
from ..dependencies import get_current_active_user, get_optional_user
from ..models import Role, TopEntry, TopPick, User
from ..rate_limit import rate_limit
from ..services.stats import snapshot
from .top_players import TOGETHER, Place, Year, entries, is_out, the_list

router = APIRouter(prefix="/top-players/{year}/picks", tags=["top players"])
PICK_LIMIT = rate_limit("top-picks", 120, 60, per="user")
POINTS = {"exact": 3, "near": 1, "miss": 0}
# Who can be picked: the players who meet the year's rules (enough tournaments, both majors). A year not here: anyone.
CANDIDATES: dict[int, frozenset[str]] = {
    2026: frozenset(
        {
            "6894bfea98475bdb817c218a",  # peudan
            "687fe4e7b4d21168f24ddadd",  # Kutsuki
            "6892253098475bdb8134b0b2",  # Northwar
            "68807cd7b4d21168f24f5d0c",  # smertikk
            "688e29de1d99450394f26136",  # rpyt02
            "689226fa98475bdb813550ca",  # Rer
            "689232f498475bdb813d4fff",  # Dzen
            "68922aea98475bdb8137be95",  # koshmar
            "6894cf0c98475bdb817ccb69",  # liroy
            "68924d1598475bdb81491009",  # Baam
            "6894cf5698475bdb817ccee7",  # ardy
            "6892262b98475bdb8134ffc6",  # senoen
            "687fbe46b4d21168f24cfd45",  # Divizor
            "689224e398475bdb8134885e",  # Velliar
            "689224c298475bdb81347f4d",  # oujikun
            "6892256298475bdb8134b218",  # besforu
            "6892f95198475bdb815f5051",  # futanar1
            "6892b62b98475bdb815d785c",  # qwebob
            "6892300398475bdb813befbb",  # herumple
            "690f7ec124554a0e5527e7f7",  # Trunkscalibur
            "69518294b79407da85d149cc",  # baka
            "689227fd98475bdb8135b1d2",  # nnaiss
            "6895089698475bdb8180b073",  # soullesswriter
            "68a33c19a170389d55235eaf",  # wertmym21
        }
    ),
}
Outcome = Literal["exact", "near", "miss"]


class PickIn(BaseModel):
    player_id: str = Field(min_length=1, max_length=64)


class MyPick(BaseModel):
    place: int
    player_id: str
    player_name: str
    outcome: Outcome | None  # None: the place isn't out yet
    out_place: int | None  # where the player came out, if they have


class Score(BaseModel):
    exact: int
    near: int
    miss: int
    points: int
    rank: int  # among the members with a pick on a place that is out; equal points share a rank
    members: int


class Choice(BaseModel):
    """A player picked for a place: by how many and whom."""

    player_id: str
    player_name: str
    votes: int
    voters: list[str]  # nicknames, the earliest pick first
    mine: bool
    out_place: int | None  # already in the top at another place: this pick can't come true any more


class NextPlace(BaseModel):
    place: int
    votes: int
    choices: list[Choice]  # the most picked first


class Picks(BaseModel):
    open: list[int]  # the places that can still be picked
    next: list[NextPlace]  # what everyone picked for the place coming out next (the top five: all five)
    mine: list[MyPick]
    score: Score | None  # None: no pick of the member's has its place out yet
    candidates: list[str] | None  # the ids of the players who can be picked; None: anyone
    can_play: bool  # False for a super admin, who sees the whole list


def name_key(name: str) -> str:
    return name.strip().casefold()


class Out:
    """The places that are out, and where a player is among them: by id, or by name for a place without one."""

    def __init__(self, rows: list[TopEntry]):
        self.places = {e.place for e in rows}
        self.by_id = {e.player_id: e.place for e in rows if e.player_id}
        self.by_name = {name_key(e.player_name): e.place for e in rows if not e.player_id}

    def place_of(self, player_id: str, name: str) -> int | None:
        return self.by_id.get(player_id) or self.by_name.get(name_key(name))

    def outcome(self, pick: TopPick) -> Outcome | None:
        if pick.place not in self.places:
            return None
        real = self.place_of(pick.player_id, pick.player_name)
        if real == pick.place:
            return "exact"
        return "near" if real is not None and abs(real - pick.place) == 1 else "miss"


def open_list(session: SessionDep, year: int) -> tuple[int, Out]:
    """The list's size and its places that are out, as everyone sees them; 404 while there is nothing to see."""
    row = the_list(session, year)
    now = datetime.now(UTC)
    out = [e for e in entries(session, year) if is_out(e, now)] if row.public else []
    if not out:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such list.")
    return row.size, Out(out)


def next_places(open_: list[int]) -> list[int]:
    """The last place still closed; the top five come out together, so they are next all at once."""
    if not open_:
        return []
    return open_ if max(open_) <= TOGETHER else [max(open_)]


def score_of(picks: list[TopPick], out: Out, user_id: uuid.UUID) -> Score | None:
    outcomes: dict[uuid.UUID, list[Outcome]] = defaultdict(list)
    for pick in picks:
        outcome = out.outcome(pick)
        if outcome is not None:
            outcomes[pick.user_id].append(outcome)
    if user_id not in outcomes:
        return None
    points = {member: sum(POINTS[o] for o in got) for member, got in outcomes.items()}
    mine = outcomes[user_id]
    return Score(
        exact=mine.count("exact"),
        near=mine.count("near"),
        miss=mine.count("miss"),
        points=points[user_id],
        rank=1 + sum(p > points[user_id] for p in points.values()),
        members=len(points),
    )


def choices_for(place: int, rows: list[tuple[TopPick, str]], out: Out, user: User | None) -> NextPlace:
    groups: dict[str, list[tuple[TopPick, str]]] = defaultdict(list)
    for pick, nickname in rows:
        if pick.place == place:
            groups[pick.player_id].append((pick, nickname))
    choices = [
        Choice(
            player_id=player_id,
            player_name=group[-1][0].player_name,
            votes=len(group),
            voters=[nickname for _, nickname in group],
            mine=user is not None and any(pick.user_id == user.id for pick, _ in group),
            out_place=out.place_of(player_id, group[-1][0].player_name),
        )
        for player_id, group in groups.items()
    ]
    choices.sort(key=lambda c: (-c.votes, c.player_name.casefold()))
    return NextPlace(place=place, votes=sum(c.votes for c in choices), choices=choices)


def view(session: SessionDep, year: int, user: User | None) -> Picks:
    size, out = open_list(session, year)
    rows = list(
        session.exec(
            select(TopPick, User.nickname)
            .join(User, User.id == TopPick.user_id)
            # A banned member's picks don't count; a super admin has seen the list (one may have picked before)
            .where(TopPick.year == year, User.disabled.is_(False), User.role != Role.super_admin)
            .order_by(TopPick.updated_at, TopPick.id)
        )
    )
    picks = [pick for pick, _ in rows]
    open_ = [p for p in range(1, size + 1) if p not in out.places]
    return Picks(
        open=open_,
        next=[choices_for(place, rows, out, user) for place in next_places(open_)],
        mine=[
            MyPick(
                place=pick.place,
                player_id=pick.player_id,
                player_name=pick.player_name,
                outcome=out.outcome(pick),
                out_place=out.place_of(pick.player_id, pick.player_name),
            )
            for pick in sorted(picks, key=lambda p: p.place)
            if user is not None and pick.user_id == user.id
        ],
        score=score_of(picks, out, user.id) if user is not None else None,
        candidates=sorted(CANDIDATES[year]) if year in CANDIDATES else None,
        can_play=user is None or user.role != Role.super_admin,
    )


def check_open(session: SessionDep, year: int, place: int, user: User) -> Out:
    if user.role == Role.super_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You can see the whole list already, so you can't play."
        )
    size, out = open_list(session, year)
    if place > size:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The list has fewer places.")
    if place in out.places:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This place is already out.")
    return out


Member = Annotated[User, Depends(get_current_active_user)]


@router.get("", response_model=Picks)
def read_picks(year: Year, session: SessionDep, user: Annotated[User | None, Depends(get_optional_user)]):
    """What everyone picked for the next place, and the member's own picks and score."""
    return view(session, year, user)


@router.put("/{place}", response_model=Picks, dependencies=[Depends(PICK_LIMIT)])
def save_pick(year: Year, place: Place, data: PickIn, session: SessionDep, user: Member):
    """Picks a player for a place, in place of the one picked before. A player stands at one closed place at a time:
    picking them again moves them. Picks on places already out stay as they were."""
    out = check_open(session, year, place, user)
    player = snapshot(session).players.get(data.player_id)
    if player is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such player.")
    if year in CANDIDATES and player.id not in CANDIDATES[year]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="This player can't be picked.")
    if out.place_of(player.id, player.name) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This player is already in the top.")
    mine = list(session.exec(select(TopPick).where(TopPick.year == year, TopPick.user_id == user.id)))
    for other in mine:
        if other.player_id == player.id and other.place != place and other.place not in out.places:
            session.delete(other)
    pick = next((p for p in mine if p.place == place), None) or TopPick(
        year=year, place=place, user_id=user.id, player_id="", player_name="", updated_at=datetime.now(UTC)
    )
    pick.player_id, pick.player_name, pick.updated_at = player.id, player.name, datetime.now(UTC)
    session.add(pick)
    try:
        session.commit()
    except IntegrityError:
        # The same place picked twice at the same moment (two tabs): the first one stays
        session.rollback()
    return view(session, year, user)


@router.delete("/{place}", response_model=Picks, dependencies=[Depends(PICK_LIMIT)])
def delete_pick(year: Year, place: Place, session: SessionDep, user: Member):
    check_open(session, year, place, user)
    pick = session.exec(
        select(TopPick).where(TopPick.year == year, TopPick.place == place, TopPick.user_id == user.id)
    ).first()
    if pick is not None:
        session.delete(pick)
        session.commit()
    return view(session, year, user)
