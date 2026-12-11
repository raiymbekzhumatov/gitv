import json
from datetime import UTC, date, datetime, timedelta

from app.models import StygianPhase
from app.services.stygian import bosses, edge, spans

ICON = '<img class="h-[20px]" src="https://img.alioth.wiki/gi/Sprite/{}.png" />'

PHASE = {
    "Levels": [{"Level": 5, "Monsters": [11]}, {"Level": 3, "Monsters": [10]}],
    "Monsters": {
        "10": {"Name": "Crab: Normal", "ID": 7, "Stats": {"HP": 1}},
        "11": {
            "Name": "Crab: Ordained Conquest",
            "ID": 7,
            "Title": "Searing Tide",
            "Icon": "UI_Img_LeyLineChallenge_Crab",
            "OriginalIcon": "UI_MonsterIcon_Crab",
            "Level": 105,
            "Stats": {"HP": 100, "HPMult": 7.6, "HP_2": 250, "HPMult_2": 11.4},
            "RESShow": [[[["Fire"], "60%"]], [[["All"], "160%"]]],
            "Shield": [{"Type": "Fire", "Value": 64}],
            "Advantage": ICON.format(11003) + " characters | Ranged Characters",
            "Disadvantage": "",
            "Buff": [{"Name": "Molten Crown", "Desc": "Pyro <color>organs</color>"}],
            "Tutorial": [{"Title": "Molten Crown", "DescList": ["@64# units"]}],
        },
    },
}


def test_spans_fix_alioths_years():
    listing = [
        {"_id": 6, "Time": "2026/01/21 - 2026/02/24"},
        {"_id": 7, "Time": "2026/03/04 - 2025/04/07"},
        {"_id": 8, "Time": "2025/04/15 - 2025/05/19"},
        {"_id": 5, "Time": "2025/12/10 - 2026/01/13"},
    ]
    found = spans(listing)
    assert found[7] == (date(2026, 3, 4), date(2026, 4, 7))
    assert found[8] == (date(2026, 4, 15), date(2026, 5, 19))
    assert found[5] == (date(2025, 12, 10), date(2026, 1, 13))


def test_edge_keeps_icons_with_their_words():
    assert edge(ICON.format(11028) + ICON.format(11024) + " reactions have an advantage") == [
        {"sprites": ["11028", "11024"], "text": "reactions"}
    ]
    assert edge("Melee Characters | " + ICON.format(1) + " characters") == [
        {"sprites": [], "text": "Melee Characters"},
        {"sprites": ["1"], "text": "characters"},
    ]
    assert edge("") == []


def test_bosses_are_the_hardest_level():
    (b,) = bosses(PHASE)
    assert (b["name"], b["variant"], b["hp5"], b["hp6"]) == ("Crab", "Ordained Conquest", 100, 250)
    assert b["advantage"] == [
        {"sprites": ["11003"], "text": "characters"},
        {"sprites": [], "text": "Ranged Characters"},
    ]


def test_onslaught_pages(session):
    import importlib

    from fastapi.testclient import TestClient

    from app.database import get_session
    from app.main import app

    importlib.import_module("app.services.stats.snapshot")._responses.clear()
    today = date.today()
    found = bosses(PHASE)
    for pid, start in (
        (1, today - timedelta(days=60)),
        (2, today - timedelta(days=5)),
        (3, today + timedelta(days=30)),
    ):
        session.add(
            StygianPhase(
                id=pid,
                version=f"7.{pid}",
                starts_on=start,
                ends_on=start + timedelta(days=34),
                hp5=100,
                hp6=250,
                bosses=json.dumps(found),
                fetched_at=datetime.now(UTC),
            )
        )
    session.commit()
    app.dependency_overrides[get_session] = lambda: session
    try:
        client = TestClient(app)
        listed = client.get("/api/v1/stygian").json()
        assert [(p["id"], p["current"], p["upcoming"]) for p in listed] == [
            (3, False, True),
            (2, True, False),
            (1, False, False),
        ]
        current = client.get("/api/v1/stygian/current").json()
        boss = current["bosses"][0]
        assert current["id"] == 2 and boss["image"].endswith("/stygian/UI_Img_LeyLineChallenge_Crab.png")
        assert boss["resistances"][0] == [{"elements": ["Pyro"], "value": "60%"}]
        assert boss["advantage"][0]["icons"] == ["/api/v1/abyss-assets/sprites/11003.png"]
        assert boss["mechanics"][0]["lines"][0]["en"] == "64 units"
        assert client.get("/api/v1/stygian/9").status_code == 404
        pages = client.get("/api/v1/preview/pages").json()
        assert pages["stygian"] == [1, 2, 3]
    finally:
        app.dependency_overrides.clear()
