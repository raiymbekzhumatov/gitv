"""Mini games. High Low (rules in services/high_low.py): signed-in members only, three games a day; the leaderboard
is public."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..database import SessionDep
from ..dependencies import get_current_active_user, get_optional_user
from ..models import HighLowGame, User
from ..rate_limit import rate_limit
from ..services import high_low
from ..services.bets import aware, day_of
from ..services.high_low import GameError

router = APIRouter(prefix="/games/high-low", tags=["games"])
Member = Annotated[User, Depends(get_current_active_user)]
GAME_LIMIT = rate_limit("games", 120, 60, per="user")


def now() -> datetime:
    return datetime.now(UTC)


def refuse(error: GameError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.detail)


class Player(BaseModel):
    id: str
    name: str


class Round(BaseModel):
    no: int
    stat: str  # services.high_low.STATS key
    lower: bool  # the lower number is the better one (times)
    champion: Player  # the left player, "a": the previous round's right one
    challenger: Player  # the right player, "b": new this round
    seconds_left: float  # until the pick stops counting; the page's clock, the server's say


class Game(BaseModel):
    attempt: int
    status: Literal["playing", "over", "cleared"]
    score: int
    lives: int
    round: Round | None


class Rules(BaseModel):
    top: int = high_low.TOP
    lives: int = high_low.LIVES
    seconds: int = high_low.SECONDS
    reveal: float = high_low.REVEAL
    games_per_day: int = high_low.GAMES_PER_DAY


class State(BaseModel):
    day: str  # the Moscow day, YYYY-MM-DD
    games_played: int  # today, the running one included
    games_left: int
    best_today: int | None
    game: Game | None  # the running one, else today's last
    rules: Rules = Rules()


class Pick(BaseModel):
    round: int
    side: Literal["a", "b"] | None  # None: time ran out on the page


class Outcome(BaseModel):
    right: bool
    timed_out: bool
    best: Literal["a", "b", "tie"]
    stat: str
    values: tuple[float | None, float | None]  # the left player's and the right one's
    game: Game


class Leader(BaseModel):
    place: int
    nickname: str
    score: int
    me: bool


class Leaderboard(BaseModel):
    period: Literal["today", "all"]
    rows: list[Leader]
    mine: Leader | None  # the member's own row when it's below the shown ones


def player(players: high_low.Players, pid: str) -> Player:
    row = players.info.get(pid)
    return Player(id=pid, name=row["name"] if row else pid)


def game_view(game: HighLowGame, players: high_low.Players, at: datetime) -> Game:
    round_ = None
    if game.status == "playing" and game.stat and game.challenger_id:
        left = max(0.0, (aware(game.deadline) - at).total_seconds()) if game.deadline else 0.0
        round_ = Round(
            no=game.round_no,
            stat=game.stat,
            lower=high_low.STATS[game.stat].lower,
            champion=player(players, game.champion_id),
            challenger=player(players, game.challenger_id),
            seconds_left=round(left, 2),
        )
    return Game(attempt=game.attempt, status=game.status, score=game.score, lives=game.lives, round=round_)


@router.get("/state", response_model=State)
def state(session: SessionDep, user: Member):
    """Today's games of the member and the one running, if any; a round that ran out while away counts as missed."""
    at = now()
    players = high_low.players(session)
    high_low.expire(session, user, players, at)
    today = high_low.games_on(session, user, day_of(at))
    running = high_low.current(session, user)
    shown = running or (today[-1] if today else None)
    scores = [g.score for g in today if g.status != "playing"]
    played = len(today) + (1 if running and running not in today else 0)
    return State(
        day=day_of(at).isoformat(),
        games_played=played,
        games_left=max(0, high_low.GAMES_PER_DAY - len(today)),
        best_today=max(scores) if scores else None,
        game=game_view(shown, players, at) if shown else None,
    )


@router.post("/start", response_model=Game, dependencies=[Depends(GAME_LIMIT)])
def start(session: SessionDep, user: Member):
    """A new game of today's three, or the one still running."""
    at = now()
    players = high_low.players(session)
    try:
        game = high_low.start(session, user, players, at)
    except GameError as error:
        raise refuse(error) from error
    return game_view(game, players, at)


@router.post("/pick", response_model=Outcome, dependencies=[Depends(GAME_LIMIT)])
def pick(body: Pick, session: SessionDep, user: Member):
    at = now()
    players = high_low.players(session)
    try:
        outcome, game = high_low.pick(session, user, players, body.round, body.side, at)
    except GameError as error:
        raise refuse(error) from error
    return Outcome(
        right=outcome.right,
        timed_out=outcome.timed_out,
        best=outcome.best,
        stat=outcome.stat,
        values=outcome.values,
        game=game_view(game, players, at),
    )


@router.get("/leaderboard", response_model=Leaderboard)
def leaderboard(
    session: SessionDep,
    user: Annotated[User | None, Depends(get_optional_user)],
    period: Annotated[Literal["today", "all"], Query()] = "today",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    """Each member's best game, of today (Moscow time) or ever."""
    rows = high_low.leaderboard(session, day_of(now()) if period == "today" else None, limit=0)
    leaders: list[Leader] = []
    place = 0
    for i, (member, game) in enumerate(rows):
        # Equal scores share a place; the earlier game is still listed first
        if i == 0 or game.score != rows[i - 1][1].score:
            place = i + 1
        leaders.append(
            Leader(place=place, nickname=member.nickname, score=game.score, me=bool(user and member.id == user.id))
        )
    shown = leaders[:limit]
    mine = next((r for r in leaders[limit:] if r.me), None)
    return Leaderboard(period=period, rows=shown, mine=mine)
