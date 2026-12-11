"""Stygian Onslaught phases from alioth.wiki, for the Onslaught pages.

alioth renders every phase at /en/gi/stygian/<n> (n = 1 for version 5.7) the way it renders the Abyss
(services/abyss.py): a Nuxt payload. A phase is three bosses; each comes in a variant per difficulty level, and
only the hardest (alioth's "N5/6": its HP on difficulty 5 and on 6) is kept, the one tournaments are played on.
Boss pictures and the element sprites alioth's advantage lines use are downloaded once into data/abyss/ and served
by the API, like the Abyss's icons.

Fetched with the Abyss, at most once a day (services/abyss.py's maybe_fetch_abyss), requests spaced by PAUSE.
"""

import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import httpx
from sqlmodel import Session, select

from ..models import StygianPhase
from .abyss import ASSETS, HEADERS, NAME, PAUSE, SITE, payload, phase_data

BOSS_IMAGE = "https://transform.alioth.wiki/i/gi/LeyLineChallenge/{}.png?w=320&f=auto"
MONSTER_ICON = "https://transform.alioth.wiki/i/gi/MonsterIcon/{}.png?w=128&f=auto"
SPRITE = "https://img.alioth.wiki/gi/Sprite/{}.png"
SPRITE_TAG = re.compile(r'<img[^>]*src="https://img\.alioth\.wiki/gi/Sprite/(\d+)\.png"[^>]*/?>')


def spans(listing: list[dict]) -> dict[int, tuple[date, date]]:
    """{phase: (start, end)} from alioth's "2026/03/04 - 2025/04/07". alioth gets the year wrong now and then, so a
    phase is put after the one before it (phases follow each other, five weeks apart, a week or so in between)
    and its end after its start."""
    out: dict[int, tuple[date, date]] = {}
    last: date | None = None
    for p in sorted(listing, key=lambda p: p["_id"]):
        start, end = (datetime.strptime(x.strip(), "%Y/%m/%d").date() for x in p["Time"].split("-"))
        if last is not None:
            while start <= last:
                start = start.replace(year=start.year + 1)
            while start - last > timedelta(days=300):
                start = start.replace(year=start.year - 1)
        end = end.replace(year=start.year)
        if end <= start:
            end = end.replace(year=end.year + 1)
        out[p["_id"]] = (start, end)
        last = end
    return out


def edge(html: str | None) -> list[dict]:
    """alioth's advantage line ('<img src=".../Sprite/11003.png" /> characters | Ranged Characters') as one item per
    "|"-separated part, each with its element or reaction sprites: [{sprites, text}]."""
    out = []
    for part in (html or "").split("|"):
        words = SPRITE_TAG.sub("", part).replace("have an advantage", "").strip()
        sprites = SPRITE_TAG.findall(part)
        if sprites or words:
            out.append({"sprites": sprites, "text": words})
    return out


def bosses(phase: dict) -> list[dict]:
    """The hardest variant of each of the phase's bosses, in alioth's order."""
    levels = sorted(phase.get("Levels") or [], key=lambda lv: lv["Level"])
    if not levels:
        raise ValueError("the phase has no bosses")
    monsters = phase.get("Monsters") or {}
    out = []
    for vid in levels[-1]["Monsters"]:
        m = monsters.get(str(vid))
        if m is None:
            raise ValueError(f"boss {vid} missing")
        stats = m.get("Stats") or {}
        name, _, variant = (m.get("Name") or "").partition(":")
        out.append(
            {
                "id": m.get("ID"),
                "name": name.strip(),
                "variant": variant.strip(),
                "title": m.get("Title"),
                "desc": m.get("Desc"),
                "image": m.get("Icon"),
                "icon": m.get("OriginalIcon"),
                "level": m.get("Level"),
                "hp5": stats.get("HP"),
                "hp6": stats.get("HP_2", stats.get("HP")),
                "res": m.get("RESShow") or [],
                "shields": m.get("Shield") or [],
                "advantage": edge(m.get("Advantage")),
                "disadvantage": edge(m.get("Disadvantage")),
                "buffs": [{"name": b.get("Name"), "desc": b.get("Desc")} for b in m.get("Buff") or []],
                "mechanics": m.get("Tutorial") or [],
            }
        )
    return out


@dataclass
class FetchResult:
    phases: list[int] = field(default_factory=list)
    icons: int = 0
    errors: list[str] = field(default_factory=list)


def fetch_stygian(session: Session, refetch: bool = False, client: httpx.Client | None = None) -> FetchResult:
    """Stores every phase alioth lists that isn't stored yet (refetch: all again), and the running and next ones
    again in case alioth corrected them; only the next phase ahead is kept, as with the Abyss."""
    result = FetchResult()
    own = client is None
    client = client or httpx.Client(timeout=30, headers=HEADERS, follow_redirects=True)
    try:
        stored = {p.id for p in session.exec(select(StygianPhase))}
        index = payload(client.get(f"{SITE}/en/gi/stygian").raise_for_status().text)["data"]["gi:en:stygian:index"]
        listing = index["Phases"]
        dates = spans(listing)
        today = date.today()
        ahead = sorted(pid for pid, (start, _) in dates.items() if start > today)[1:]
        for p in sorted(listing, key=lambda p: p["_id"]):
            pid = p["_id"]
            start, end = dates[pid]
            if pid in ahead or (pid in stored and not refetch and end <= today):
                continue
            try:
                time.sleep(PAUSE)
                page = payload(client.get(f"{SITE}/en/gi/stygian/{pid}").raise_for_status().text)["data"]
                found = bosses(phase_data(page, "stygian", pid))
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
                result.errors.append(f"onslaught {pid}: {type(e).__name__}: {e}")
                continue
            session.merge(
                StygianPhase(
                    id=pid,
                    version=p["Ver"],
                    starts_on=start,
                    ends_on=end,
                    hp5=sum(b["hp5"] or 0 for b in found),
                    hp6=sum(b["hp6"] or 0 for b in found),
                    bosses=json.dumps(found, ensure_ascii=False),
                    fetched_at=datetime.now(UTC),
                )
            )
            session.commit()
            result.phases.append(pid)
        result.icons = fetch_images(session, client, result.errors)
    finally:
        if own:
            client.close()
    return result


def fetch_images(session: Session, client: httpx.Client, errors: list[str]) -> int:
    """Downloads the bosses' pictures and icons and the advantage sprites that aren't on disk yet."""
    wanted = {}
    for p in session.exec(select(StygianPhase)):
        for b in json.loads(p.bosses):
            if b.get("image") and NAME.match(b["image"]):
                wanted[ASSETS / "stygian" / f"{b['image']}.png"] = BOSS_IMAGE.format(b["image"])
            if b.get("icon") and NAME.match(b["icon"]):
                wanted[ASSETS / "monsters" / f"{b['icon']}.png"] = MONSTER_ICON.format(b["icon"])
            for s in (x for part in b["advantage"] + b["disadvantage"] for x in part["sprites"]):
                wanted[ASSETS / "sprites" / f"{s}.png"] = SPRITE.format(s)
    saved = 0
    for path, url in wanted.items():
        if path.exists():
            continue
        time.sleep(PAUSE)
        try:
            r = client.get(url)
            r.raise_for_status()
        except httpx.HTTPError as e:
            errors.append(f"{url}: {e}")
            continue
        if not r.content.startswith(b"\x89PNG") and not r.content[:4] == b"RIFF":
            errors.append(f"{url}: not an image")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
        saved += 1
    return saved
