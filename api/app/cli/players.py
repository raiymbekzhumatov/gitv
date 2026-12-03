"""Commands for tournament players: shown names, merged accounts, bracket names, off-site players. The same changes
are on the site's data page for admins (services/data_admin.py does both)."""

from sqlmodel import Session

from ..database import engine
from ..services import data_admin


def run(change, *args) -> None:
    with Session(engine) as session:
        try:
            print(change(session, *args))
        except ValueError as e:
            raise SystemExit(str(e)) from e


def find_player(session: Session, player: str) -> str:
    try:
        return data_admin.find_player(session, player)
    except ValueError as e:
        raise SystemExit(str(e)) from e


def set_player_name(player: str, name: str | None) -> None:
    """player is a site user id or any nickname they played under; name None goes back to the imported one."""
    run(data_admin.set_player_name, player, name)


def merge_players(player: str, into: str | None) -> None:
    """Counts player's account as into's everywhere (one person, two site accounts); into None undoes it."""
    run(data_admin.merge_players, player, into)


def set_challonge_name(name: str, player: str | None) -> None:
    """Ties a Challonge name to a player; player None removes it."""
    run(data_admin.set_bracket_name, name, player)


def add_player(name: str, challonge_names: list[str]) -> None:
    """Adds a person who never played on the site, and ties their bracket names to them."""
    with Session(engine) as session:
        try:
            pid = data_admin.add_player(session, name, challonge_names)
        except ValueError as e:
            raise SystemExit(str(e)) from e
    print(f"{name}: player {pid}.")
