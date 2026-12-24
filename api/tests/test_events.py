from datetime import UTC, datetime, timedelta

from sqlmodel import select

from app.models import LiveMatch, Match, Role, Tournament, TournamentEvent, TournamentFinish, User
from app.routers.tournaments import finish_tournament, read_tournament, reopen_tournament
from app.services.events import (
    TournamentDates,
    find_stage,
    group_label,
    running_together,
    stage_of,
    stage_title,
    tournament_events,
)
from app.services.match_views import live_matches

DAY = timedelta(days=1)
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def dates(tid, title, day):
    return TournamentDates(tid, title, T0 + day * DAY, T0 + day * DAY)


def test_abyss_cup_seasons_group_their_qualifiers(session):
    ts = [
        dates("q1b", "Summer Quals Group C & D", 1),
        dates("q1a", "Summer Quals Group A & B", 2),
        dates("q2a", "Summer Quals 2nd Stage Group A & B", 3),
        dates("p1", "Abyss Cup Summer Playoff", 5),
        dates("q3", "Qualification Stage Group A & B", 10),  # next season, no playoff yet
        dates("fs", "Abyss Fast Soup 1", 4),
    ]
    events = tournament_events(session, ts)
    season = events["p1"]
    assert season.title == "Abyss Cup Summer"
    # Each qualifier round is one stage of its groups, then the playoff.
    assert [(s.tournament_id, s.label, s.members) for s in season.stages] == [
        ("quals-1-p1", "Qualification Round 1", ["q1a", "q1b"]),
        ("quals-2-p1", "Qualification Round 2", ["q2a"]),
        ("p1", "Abyss Cup Summer Playoff", []),
    ]
    assert events["q1b"] is season and stage_of(season, "q1b").tournament_id == "quals-1-p1"
    assert "q3" not in events and "fs" not in events


def test_one_qualifier_round_is_just_qualification(session):
    ts = [dates("qa", "Qualification Stage Group A", 1), dates("p", "Abyss Cup Autumn 2025 Playoff", 2)]
    assert [s.label for s in tournament_events(session, ts)["p"].stages] == [
        "Qualification",
        "Abyss Cup Autumn 2025 Playoff",
    ]


def test_group_label():
    assert group_label("Summer Quals 2nd Stage Group A & B") == "A & B"
    assert group_label("Qualification Stage Group H") == "H"


def test_stages_set_by_hand(session):
    for tid in ("a", "b"):
        session.add(Tournament(id=tid, title=tid.upper()))
    session.add(TournamentEvent(tournament_id="b", event="AFC 4", stage="Main Stage", position=1, created_at=T0))
    session.add(TournamentEvent(tournament_id="a", event="AFC 4", stage=None, position=0, created_at=T0))
    session.commit()
    events = tournament_events(session, [dates("a", "AFC 4: Groups", 1), dates("b", "AFC 4: Main", 2)])
    assert [(s.tournament_id, s.label) for s in events["a"].stages] == [("a", "AFC 4: Groups"), ("b", "Main Stage")]
    assert events["a"] is events["b"] and events["a"].id == "event-afc-4"


def test_qualifier_groups_without_a_playoff_yet_are_one(session):
    groups = [dates(f"g{x}", f"Qualification Stage Group {x}", n) for n, x in enumerate("ABC", 1)]
    other = dates("s", "Spring Quals Group A", 1)
    events = tournament_events(session, [*groups, other])
    (stage,) = events["gA"].stages
    assert (stage.tournament_id, stage.members) == ("quals-1-gA", ["gA", "gB", "gC"])
    assert stage_title(events["gA"], stage) == "Qualification Stage" and "s" not in events
    # The second round makes it two stages, and the playoff takes them over: the old address still leads there
    second = [dates(f"r{x}", f"Qualification Stage Round 2 Group {x}", 5) for x in "AB"]
    events = tournament_events(session, [*groups, *second])
    assert [(s.tournament_id, s.label) for s in events["gA"].stages] == [
        ("quals-1-gA", "Qualification Round 1"),
        ("quals-2-rA", "Qualification Round 2"),
    ]
    events = tournament_events(session, [*groups, *second, dates("p", "Abyss Cup Winter Playoff", 9)])
    assert find_stage(events, "quals-1-gA").tournament_id == "quals-1-p"
    assert find_stage(events, "quals-2-rA").tournament_id == find_stage(events, "rB").tournament_id == "quals-2-p"
    assert find_stage(events, "p") is None and find_stage(events, "quals-1-x") is None


def test_running_groups_are_shown_as_one(session):
    live = [{"_id": f"g{x}", "createdAt": "2026-01-01T10:00:00.000Z"} for x in "BA"] + [{"_id": "c"}]
    titles = {"gA": "Quals Group A", "gB": "Quals Group B", "c": "Some Cup"}
    found = running_together(session, live, titles)
    assert [(r.id, r.title, [t["_id"] for t in r.tournaments]) for r in found] == [
        ("quals-1-gA", "Quals", ["gB", "gA"]),
        ("c", None, ["c"]),
    ]


def test_running_groups_keep_the_address_of_their_page(session):
    """With matches here only from B and C, the page is theirs, and it leads to all the groups' upcoming matches."""
    for x in "BC":
        session.add(Tournament(id=f"g{x}", title=f"Quals Group {x}"))
        session.add(Match(id=f"m{x}", tournament_id=f"g{x}", created_at=T0, raw="{}"))
    session.add(
        LiveMatch(
            id="up",
            tournament_id="gA",
            tournament_title="Quals Group A",
            created_at=T0,
            player1_name="one",
            player2_name="two",
            drafts="[]",
            updated_at=T0,
        )
    )
    session.commit()
    titles = {f"g{x}": f"Quals Group {x}" for x in "ABC"}
    (found,) = running_together(session, [{"_id": tid} for tid in titles], titles)
    assert found.id == "quals-1-gB" and len(found.tournaments) == 3
    assert [m.id for m in live_matches(session, "quals-1-gB")] == ["up"]


def test_finishing_a_round_finishes_its_groups(session):
    for x in "AB":
        session.add(Tournament(id=f"g{x}", title=f"Quals Group {x}"))
        session.add(Match(id=f"m{x}", tournament_id=f"g{x}", created_at=T0, raw="{}"))
    admin = User(nickname="boss", discord_id="1", role=Role.admin)
    session.add(admin)
    session.commit()
    finish_tournament("quals-1-gA", session, admin)
    assert {f.tournament_id for f in session.exec(select(TournamentFinish))} == {"gA", "gB"}
    assert read_tournament("gB", session).finished_by_hand == "boss"
    reopen_tournament("quals-1-gA", session, admin)
    assert not session.exec(select(TournamentFinish)).all()
