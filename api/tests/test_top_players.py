from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import get_session
from app.main import app
from app.models import Role, User
from app.security import create_access_token


def client_for(session, role: Role | None) -> TestClient:
    app.dependency_overrides[get_session] = lambda: session
    if role is None:
        return TestClient(app)
    user = User(nickname=f"u-{role.value}", discord_id=role.value, role=role)
    session.add(user)
    session.commit()
    token = create_access_token({"sub": str(user.id), "role": user.role.value})
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def boss(session):
    yield client_for(session, Role.super_admin)
    app.dependency_overrides.clear()


@pytest.fixture
def admin(session):
    yield client_for(session, Role.admin)
    app.dependency_overrides.clear()


@pytest.fixture
def guest(session):
    yield client_for(session, None)
    app.dependency_overrides.clear()


def entry(name: str) -> dict:
    return {
        "player_name": name,
        "player_id": f"id-{name}",
        "verdict": f"{name} had a year",
        "stats": [{"value": "10", "label": "titles"}, {"value": "", "label": "dropped"}],
        "body": "First paragraph.\n\nSecond one.",
        "up_text": "Lost to the leader.",
    }


def write_list(client: TestClient, size: int = 15) -> None:
    assert (
        client.put("/api/v1/top-players/2026", json={"title": "Top 2026", "intro": "Why", "size": size}).status_code
        == 200
    )
    for place in range(1, size + 1):
        assert client.put(f"/api/v1/top-players/2026/places/{place}", json=entry(f"p{place}")).status_code == 200
    assert client.post("/api/v1/top-players/2026/visibility", json={"public": True}).status_code == 200


def test_only_a_super_admin_writes(admin, guest):
    for client in (admin, guest):
        assert client.put("/api/v1/top-players/2026", json={"title": "Top"}).status_code in (401, 403)


def test_drafts_stay_hidden_until_published(boss, guest):
    write_list(boss)
    assert guest.get("/api/v1/top-players/2026").status_code == 404
    assert guest.get("/api/v1/top-players").json() == []
    mine = boss.get("/api/v1/top-players/2026").json()
    assert mine["editable"] and len(mine["entries"]) == 15
    assert mine["entries"][0]["stats"] == [
        {"value": "10", "label": "titles", "label_en": ""}
    ]  # an empty figure is dropped

    boss.post("/api/v1/top-players/2026/publish", json={"places": [15]})
    later = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    boss.post("/api/v1/top-players/2026/publish", json={"places": [14], "at": later})
    seen = guest.get("/api/v1/top-players/2026").json()
    assert [e["place"] for e in seen["entries"]] == [15]
    assert not seen["editable"] and seen["title"] == "Top 2026"
    assert seen["next_at"].startswith(later[:16])
    assert "p14" not in str(seen)  # who is next isn't told
    assert guest.get("/api/v1/top-players").json()[0]["revealed"] == 1

    boss.post("/api/v1/top-players/2026/publish", json={"places": [15], "unpublish": True})
    assert guest.get("/api/v1/top-players/2026").status_code == 404


def test_the_top_five_come_out_together(boss, guest):
    write_list(boss)
    one = boss.post("/api/v1/top-players/2026/publish", json={"places": [1]})
    assert one.status_code == 422
    assert boss.post("/api/v1/top-players/2026/publish", json={"places": [1, 2, 3, 4, 5]}).status_code == 200
    assert [e["place"] for e in guest.get("/api/v1/top-players/2026").json()["entries"]] == [1, 2, 3, 4, 5]


def test_the_schedule_reveals_a_place_a_day_and_the_top_five_last(boss):
    write_list(boss)
    start = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    rows = boss.post("/api/v1/top-players/2026/schedule", json={"start": start.isoformat()}).json()["entries"]
    days = {e["place"]: (datetime.fromisoformat(e["publish_at"]) - start).days for e in rows}
    assert days[15] == 0 and days[14] == 1 and days[6] == 9
    assert {days[p] for p in range(1, 6)} == {10}


def test_the_schedule_needs_every_place(boss):
    boss.put("/api/v1/top-players/2026", json={"title": "Top", "size": 15})
    boss.put("/api/v1/top-players/2026/places/15", json=entry("last"))
    answer = boss.post("/api/v1/top-players/2026/schedule", json={"start": "2026-12-20T15:00:00Z"})
    assert answer.status_code == 422 and "1, 2, 3" in answer.json()["detail"]


def test_places_fit_the_list(boss):
    boss.put("/api/v1/top-players/2026", json={"title": "Top", "size": 10})
    assert boss.put("/api/v1/top-players/2026/places/11", json=entry("x")).status_code == 422
    boss.put("/api/v1/top-players/2026/places/10", json=entry("x"))
    assert boss.put("/api/v1/top-players/2026", json={"title": "Top", "size": 8}).status_code == 422
    assert boss.delete("/api/v1/top-players/2026/places/10").json()["entries"] == []


def test_the_schedule_keeps_what_is_out(boss):
    write_list(boss)
    boss.post("/api/v1/top-players/2026/publish", json={"places": [15]})
    start = datetime.now(UTC) + timedelta(days=2)
    rows = boss.post("/api/v1/top-players/2026/schedule", json={"start": start.isoformat()}).json()["entries"]
    by = {e["place"]: datetime.fromisoformat(e["publish_at"]) for e in rows}
    assert by[15] <= datetime.now(UTC)  # still out
    assert (by[14] - start).days == 1


def test_the_home_card_shows_only_what_is_out(boss, guest):
    assert guest.get("/api/v1/top-players/latest").json() is None
    write_list(boss)
    assert boss.get("/api/v1/top-players/latest").json() is None  # drafts never, even for a super admin
    boss.post("/api/v1/top-players/2026/publish", json={"places": [15, 14]})
    later = (datetime.now(UTC) + timedelta(hours=5)).isoformat()
    boss.post("/api/v1/top-players/2026/publish", json={"places": [13], "at": later})
    card = guest.get("/api/v1/top-players/latest").json()
    assert [p["place"] for p in card["places"]] == [14, 15]
    assert card["size"] == 15 and card["next_at"].startswith(later[:16])
    assert "p13" not in str(card)


def test_a_time_with_an_offset_is_kept_as_the_same_moment(boss):
    write_list(boss)
    rows = boss.post(
        "/api/v1/top-players/2026/publish", json={"places": [13], "at": "2026-12-22T18:00:00+03:00"}
    ).json()["entries"]
    at = next(datetime.fromisoformat(e["publish_at"]) for e in rows if e["place"] == 13)
    assert at == datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
    rows = boss.post("/api/v1/top-players/2026/schedule", json={"start": "2026-12-20T18:00:00+03:00"}).json()["entries"]
    at = next(datetime.fromisoformat(e["publish_at"]) for e in rows if e["place"] == 15)
    assert at == datetime(2026, 12, 20, 15, 0, tzinfo=UTC)


def test_texts_in_english_are_kept_beside_the_russian(boss):
    boss.put("/api/v1/top-players/2026", json={"title": "Топ-15", "title_en": "Top 15", "intro_en": "Why", "size": 15})
    english = {
        **entry("x"),
        "verdict_en": "A year",
        "body_en": "In English.",
        "stats": [{"value": "10", "label": "титулов", "label_en": "titles"}],
    }
    rows = boss.put("/api/v1/top-players/2026/places/15", json=english).json()
    assert rows["title_en"] == "Top 15" and rows["intro_en"] == "Why"
    place = rows["entries"][0]
    assert place["verdict_en"] == "A year" and place["body_en"] == "In English."
    assert place["stats"] == [{"value": "10", "label": "титулов", "label_en": "titles"}]
    boss.post("/api/v1/top-players/2026/publish", json={"places": [15]})
    boss.post("/api/v1/top-players/2026/visibility", json={"public": True})
    card = boss.get("/api/v1/top-players/latest").json()
    assert card["title_en"] == "Top 15" and card["places"][0]["verdict_en"] == "A year"


def test_a_hidden_list_shows_nothing_to_anyone_but_a_super_admin(boss, guest, admin):
    write_list(boss)
    boss.post("/api/v1/top-players/2026/publish", json={"places": [15, 14]})
    assert len(guest.get("/api/v1/top-players/2026").json()["entries"]) == 2
    hidden = boss.post("/api/v1/top-players/2026/visibility", json={"public": False}).json()
    assert hidden["public"] is False and len(hidden["entries"]) == 15  # the super admin still sees it all
    for client in (guest, admin):
        assert client.get("/api/v1/top-players/2026").status_code == 404
        assert client.get("/api/v1/top-players/latest").json() is None
        assert client.get("/api/v1/top-players").json() == []
    assert admin.post("/api/v1/top-players/2026/visibility", json={"public": True}).status_code == 403
    boss.post("/api/v1/top-players/2026/visibility", json={"public": True})
    assert [p["place"] for p in guest.get("/api/v1/top-players/latest").json()["places"]] == [14, 15]
