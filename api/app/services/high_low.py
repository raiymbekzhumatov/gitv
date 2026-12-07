"""High Low, a mini game: two players, one statistic, pick who has the better number; then the right one moves to the
left and a new player comes in on the right, whoever was better. Ten seconds a pick, three lives, three games a day per
member (Moscow time), a leaderboard.

The game runs here so the leaderboard can trust its scores: the page is told the two names and the statistic only,
and both numbers once it has picked. Only the top 50 active players by Elo are drawn (their rank on the site).
Each round's draw comes from the game's seed (the day and the attempt) and the round number, and the answers don't
change who comes next, so everyone's first game of a day meets the same players in the same order."""

import json
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, col, select

from ..models import HighLowGame, User
from .bets import aware, day_of
from .stats import elo_ratings, snapshot, summary

TOP = 50  # the players drawn: the best active players by Elo
LIVES = 3
SECONDS = 10  # to pick
REVEAL = 2.0  # seconds the page shows both numbers before the next round; the next deadline counts from after it
GRACE = 1.5  # seconds a pick may arrive late (the way to the server and back)
GAMES_PER_DAY = 3


@dataclass(frozen=True)
class Stat:
    key: str
    lower: bool = False  # times: the lower the better


STATS = {
    s.key: s
    for s in (
        Stat("elo"),
        Stat("elo_peak"),
        Stat("tournaments"),
        Stat("matches"),
        Stat("match_wins"),
        Stat("match_winrate"),
        Stat("winrate"),
        Stat("best_time", lower=True),
        Stat("avg_time", lower=True),
    )
}
STAT_KEYS = list(STATS)


class GameError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class Players:
    pool: list[str]  # the ids that may be drawn, in a fixed order
    info: dict[str, dict]  # every player's name and statistics, the pool's and anyone a game already met


_kept: tuple[object, object, Players] | None = None


def players(session: Session) -> Players:
    """The top TOP active players by Elo and their statistics, as the players page has them; worked out again only
    when the statistics are rebuilt (a new snapshot), not at every pick."""
    global _kept
    snap = snapshot(session)
    elo = elo_ratings(session, snap)
    if _kept and _kept[0] is snap and _kept[1] is elo:
        return _kept[2]
    info: dict[str, dict] = {}
    for pid, pd in snap.players.items():
        row = summary(pd)
        rating = elo.get(pid)
        row["elo"] = rating.elo if rating else None
        row["elo_peak"] = rating.peak if rating else None
        row["rank"] = rating.rank if rating else None
        info[pid] = row
    pool = sorted(
        (pid for pid, row in info.items() if row["rank"] is not None and row["rank"] <= TOP),
        key=lambda p: info[p]["rank"],
    )
    _kept = (snap, elo, Players(pool, info))
    return _kept[2]


def value(players: Players, player_id: str, stat: str) -> float | None:
    row = players.info.get(player_id)
    return None if row is None else row.get(stat)


def better(players: Players, stat: str, a: str, b: str) -> str:
    """ "a", "b" or "tie": who of the two has the better number."""
    va, vb = value(players, a, stat), value(players, b, stat)
    if va == vb:
        return "tie"
    return "a" if (va > vb) != STATS[stat].lower else "b"


def draw(players: Players, seed: str, round_no: int, champion: str, used: set[str]) -> tuple[str, str] | None:
    """The round's statistic and challenger: one both have, a player not met yet; a draw with the same number only
    when nothing else turns up. None when nobody is left."""
    rng = random.Random(f"{seed}:{round_no}")
    left = [p for p in players.pool if p not in used]
    for attempt in range(40):
        stat = rng.choice(STAT_KEYS)
        if value(players, champion, stat) is None:
            continue
        fits = [p for p in left if value(players, p, stat) is not None]
        if not fits:
            continue
        challenger = rng.choice(fits)
        if attempt < 30 and better(players, stat, champion, challenger) == "tie":
            continue
        return stat, challenger
    return None


def games_on(session: Session, user: User, day: date) -> list[HighLowGame]:
    return list(
        session.exec(
            select(HighLowGame)
            .where(HighLowGame.user_id == user.id, HighLowGame.day == day)
            .order_by(col(HighLowGame.attempt))
        )
    )


def current(session: Session, user: User) -> HighLowGame | None:
    """The member's game still running, whatever day it was started."""
    return session.exec(
        select(HighLowGame).where(HighLowGame.user_id == user.id, HighLowGame.status == "playing")
    ).first()


def _finish(game: HighLowGame, status: str, now: datetime) -> None:
    game.status = status
    game.challenger_id = None
    game.stat = None
    game.deadline = None
    game.finished_at = now


def _next_round(game: HighLowGame, players: Players, now: datetime, wait: float) -> None:
    used = set(json.loads(game.used))
    round_ = draw(players, game.seed, game.round_no, game.champion_id, used)
    if round_ is None:
        _finish(game, "cleared", now)
        return
    game.stat, game.challenger_id = round_
    game.used = json.dumps([*json.loads(game.used), game.challenger_id])
    game.deadline = now + timedelta(seconds=wait + SECONDS)


def start(session: Session, user: User, players: Players, now: datetime) -> HighLowGame:
    """A new game, or the one still running."""
    running = current(session, user)
    if running:
        return running
    day = day_of(now)
    attempt = len(games_on(session, user, day)) + 1
    if attempt > GAMES_PER_DAY:
        raise GameError(409, "You've played all of today's games. Come back tomorrow.")
    if len(players.pool) < 2:
        raise GameError(503, "There aren't enough players for the game yet.")
    seed = f"high-low:{day.isoformat()}:{attempt}"
    first = random.Random(seed).choice(players.pool)
    game = HighLowGame(
        user_id=user.id,
        day=day,
        attempt=attempt,
        seed=seed,
        lives=LIVES,
        champion_id=first,
        used=json.dumps([first]),
        started_at=now,
    )
    _next_round(game, players, now, 0)
    session.add(game)
    session.commit()
    session.refresh(game)
    return game


@dataclass
class Outcome:
    right: bool
    timed_out: bool
    best: str  # a, b or tie
    stat: str
    values: tuple[float | None, float | None]  # the left player's and the right one's


def pick(session: Session, user: User, players: Players, round_no: int, side: str | None, now: datetime):
    """The member's pick in the round asked ("a" the left player, "b" the right one, None when time ran out on
    the page). A pick after the deadline counts as a miss. Returns the outcome and the game after it."""
    game = current(session, user)
    if game is None:
        raise GameError(404, "You have no game running.")
    if game.round_no != round_no or game.stat is None or game.challenger_id is None:
        raise GameError(409, "This round is over already.")
    late = game.deadline is not None and now > aware(game.deadline) + timedelta(seconds=GRACE)
    champion, challenger, stat = game.champion_id, game.challenger_id, game.stat
    best = better(players, stat, champion, challenger)
    timed_out = side is None or late
    right = not timed_out and (best == "tie" or best == side)
    outcome = Outcome(right, timed_out, best, stat, (value(players, champion, stat), value(players, challenger, stat)))
    if right:
        game.score += 1
    else:
        game.lives -= 1
    # The right player moves to the left for the next round, better or not
    game.champion_id = challenger
    game.round_no += 1
    if game.lives <= 0:
        _finish(game, "over", now)
    else:
        _next_round(game, players, now, REVEAL)
    session.add(game)
    session.commit()
    session.refresh(game)
    return outcome, game


def expire(session: Session, user: User, players: Players, now: datetime) -> None:
    """A round whose time ran out while the page was away (closed, reloaded) counts as missed when the member comes
    back, so leaving can't buy time; the next round's clock starts then."""
    game = current(session, user)
    if game and game.deadline and now > aware(game.deadline) + timedelta(seconds=GRACE):
        pick(session, user, players, game.round_no, None, now)


def leaderboard(session: Session, day: date | None, limit: int = 50) -> list[tuple[User, HighLowGame]]:
    """Each member's best finished game (of one day, or ever), best score first; the earlier game wins a tie."""
    query = select(HighLowGame).where(HighLowGame.status != "playing")
    if day is not None:
        query = query.where(HighLowGame.day == day)
    best: dict = {}
    for game in session.exec(query.order_by(col(HighLowGame.score).desc(), col(HighLowGame.finished_at))):
        best.setdefault(game.user_id, game)
    users = {u.id: u for u in session.exec(select(User).where(col(User.id).in_(list(best))))} if best else {}
    rows = [(users[uid], g) for uid, g in best.items() if uid in users and not users[uid].disabled]
    return rows[:limit] if limit else rows


def now_utc() -> datetime:
    return datetime.now(UTC)
