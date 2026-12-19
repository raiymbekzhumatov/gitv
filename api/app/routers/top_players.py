"""A year's best players (/top/{year}), HLTV style: a super admin writes a list (TopList) and its places (TopEntry) on
the page and reveals them one by one, from the last place up, the top five together on the last day.

Only a super admin sees or changes what isn't out yet. Everyone else is told the list's title and introduction once a
place is out, the places that are out, and when the next one comes out (not whose it is). A place is out once its
publish_at has passed: a super admin publishes it now, at a time, or with the reveal schedule, which puts the places
from the last to the 6th one a day apart and the top five together on the day after.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, Field
from sqlmodel import select

from ..database import SessionDep
from ..dependencies import get_current_super_admin, get_optional_user
from ..models import Role, TopEntry, TopList, User

router = APIRouter(prefix="/top-players", tags=["top players"])

TOGETHER = 5  # the top five come out together
Year = Annotated[int, Path(ge=2000, le=2100)]
Place = Annotated[int, Path(ge=1, le=50)]


class Stat(BaseModel):
    value: str = Field(max_length=40)
    label: str = Field(max_length=80)
    label_en: str = Field(default="", max_length=80)  # the caption in English; empty: the Russian one


class EntryIn(BaseModel):
    player_id: str | None = Field(default=None, max_length=64)
    player_name: str = Field(min_length=1, max_length=60)
    verdict: str = Field(default="", max_length=300)
    stats: list[Stat] = Field(default=[], max_length=4)
    body: str = Field(default="", max_length=20_000)
    up_title: str = Field(default="", max_length=80)
    up_text: str = Field(default="", max_length=2_000)
    down_title: str = Field(default="", max_length=80)
    down_text: str = Field(default="", max_length=2_000)
    note_title: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=4_000)
    # The same texts in English (the site in English shows them; an empty one falls back to its Russian)
    verdict_en: str = Field(default="", max_length=300)
    body_en: str = Field(default="", max_length=20_000)
    up_title_en: str = Field(default="", max_length=80)
    up_text_en: str = Field(default="", max_length=2_000)
    down_title_en: str = Field(default="", max_length=80)
    down_text_en: str = Field(default="", max_length=2_000)
    note_title_en: str = Field(default="", max_length=120)
    note_en: str = Field(default="", max_length=4_000)


TEXTS = ("verdict", "body", "up_title", "up_text", "down_title", "down_text", "note_title", "note")
TEXTS_EN = tuple(f"{key}_en" for key in TEXTS)


class EntryOut(EntryIn):
    place: int
    publish_at: datetime | None  # when it comes out (or came out); None: a draft, seen by a super admin only
    updated_at: datetime


class ListIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    lead: str = Field(default="", max_length=600)
    intro: str = Field(default="", max_length=20_000)
    outro: str = Field(default="", max_length=20_000)
    size: int = Field(default=15, ge=TOGETHER, le=50)
    # The same in English; empty falls back to the Russian
    title_en: str = Field(default="", max_length=120)
    lead_en: str = Field(default="", max_length=600)
    intro_en: str = Field(default="", max_length=20_000)
    outro_en: str = Field(default="", max_length=20_000)


class ListOut(ListIn):
    year: int
    entries: list[EntryOut]  # by place; for anyone but a super admin only the places that are out
    next_at: datetime | None  # when the next place comes out, if one is set to
    editable: bool  # a super admin: everything is here, drafts included
    public: bool  # open to readers; False: only a super admin sees the list at all


class VisibilityIn(BaseModel):
    public: bool


class ListSummary(BaseModel):
    year: int
    title: str
    title_en: str
    size: int
    revealed: int


class Revealed(BaseModel):
    place: int
    player_id: str | None
    player_name: str
    verdict: str
    verdict_en: str
    publish_at: datetime


class Latest(BaseModel):
    """The newest list with a place out, in short: for the home page's card."""

    year: int
    title: str
    title_en: str
    size: int
    places: list[Revealed]  # the places out, by place
    next_at: datetime | None


class PublishIn(BaseModel):
    places: list[int] = Field(min_length=1, max_length=50)
    at: datetime | None = None  # None: now
    unpublish: bool = False  # back to a draft


class ScheduleIn(BaseModel):
    start: datetime  # the first place's moment; the rest a day apart at the same time


def aware(moment: datetime | None) -> datetime | None:
    """A time in UTC. SQLite keeps times without a zone (dropping, not converting, an offset), so every time is turned
    into UTC before it's stored, and one read back without a zone is UTC."""
    if moment is None:
        return None
    return moment.astimezone(UTC) if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def is_out(entry: TopEntry, now: datetime) -> bool:
    return entry.publish_at is not None and aware(entry.publish_at) <= now


def stats_of(raw: str | None) -> list[Stat]:
    """[[value, label], ...] as first stored, or [[value, label, label in English], ...]"""
    return [
        Stat(value=row[0], label=row[1], label_en=row[2] if len(row) > 2 else "") for row in json.loads(raw or "[]")
    ]


def entry_out(entry: TopEntry) -> EntryOut:
    return EntryOut(
        place=entry.place,
        player_id=entry.player_id,
        player_name=entry.player_name,
        stats=stats_of(entry.stats),
        **{key: getattr(entry, key) for key in TEXTS + TEXTS_EN},
        publish_at=aware(entry.publish_at),
        updated_at=aware(entry.updated_at),
    )


def entries(session: SessionDep, year: int) -> list[TopEntry]:
    return list(session.exec(select(TopEntry).where(TopEntry.year == year).order_by(TopEntry.place)))


def the_list(session: SessionDep, year: int) -> TopList:
    row = session.get(TopList, year)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such list.")
    return row


def shown(session: SessionDep, year: int, editor: bool) -> ListOut:
    row = the_list(session, year)
    now = datetime.now(UTC)
    rows = entries(session, year)
    out = [r for r in rows if editor or (row.public and is_out(r, now))]
    if not out and not editor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such list.")
    upcoming = [aware(r.publish_at) for r in rows if r.publish_at is not None and not is_out(r, now)]
    return ListOut(
        year=row.year,
        title=row.title,
        lead=row.lead,
        intro=row.intro,
        outro=row.outro,
        title_en=row.title_en,
        lead_en=row.lead_en,
        intro_en=row.intro_en,
        outro_en=row.outro_en,
        size=row.size,
        entries=[entry_out(r) for r in out],
        next_at=min(upcoming, default=None),
        editable=editor,
        public=row.public,
    )


@router.get("", response_model=list[ListSummary])
def list_years(session: SessionDep, user: Annotated[User | None, Depends(get_optional_user)]):
    """The lists with a place out (all of them for a super admin), the newest year first: for the site's menu."""
    editor = user is not None and user.role == Role.super_admin
    now = datetime.now(UTC)
    found = []
    for row in session.exec(select(TopList).order_by(TopList.year.desc())):
        revealed = sum(is_out(e, now) for e in entries(session, row.year)) if row.public or editor else 0
        if revealed or editor:
            found.append(
                ListSummary(year=row.year, title=row.title, title_en=row.title_en, size=row.size, revealed=revealed)
            )
    return found


@router.get("/latest", response_model=Latest | None)
def latest(session: SessionDep):
    """The newest list with a place out, as everyone sees it (drafts never, whoever asks); None while none is out."""
    now = datetime.now(UTC)
    for row in session.exec(select(TopList).order_by(TopList.year.desc()).where(TopList.public)):
        rows = entries(session, row.year)
        out = [e for e in rows if is_out(e, now)]
        if not out:
            continue
        upcoming = [aware(e.publish_at) for e in rows if e.publish_at is not None and not is_out(e, now)]
        return Latest(
            year=row.year,
            title=row.title,
            title_en=row.title_en,
            size=row.size,
            places=[
                Revealed(
                    place=e.place,
                    player_id=e.player_id,
                    player_name=e.player_name,
                    verdict=e.verdict,
                    verdict_en=e.verdict_en,
                    publish_at=aware(e.publish_at),
                )
                for e in out
            ],
            next_at=min(upcoming, default=None),
        )
    return None


@router.get("/{year}", response_model=ListOut)
def read_list(year: Year, session: SessionDep, user: Annotated[User | None, Depends(get_optional_user)]):
    """A year's list: for a super admin every place, with when each comes out; for anyone else the places out."""
    return shown(session, year, user is not None and user.role == Role.super_admin)


@router.put("/{year}", response_model=ListOut)
def save_list(year: Year, data: ListIn, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]):
    """Makes or changes the year's list: its title, the line under it, the introduction and how many places."""
    taken = [e.place for e in entries(session, year) if e.place > data.size]
    if taken:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Remove the places past the list's size first."
        )
    row = session.get(TopList, year) or TopList(year=year, title=data.title, updated_at=datetime.now(UTC))
    row.title, row.lead, row.size = data.title.strip(), data.lead.strip(), data.size
    row.intro, row.outro = data.intro.strip(), data.outro.strip()
    for key in ("title_en", "lead_en", "intro_en", "outro_en"):
        setattr(row, key, getattr(data, key).strip())
    row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    return shown(session, year, True)


@router.put("/{year}/places/{place}", response_model=ListOut)
def save_entry(
    year: Year, place: Place, data: EntryIn, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]
):
    """Writes or rewrites a place. Rewriting one that is out changes it on the page at once; its date stays."""
    row = the_list(session, year)
    if place > row.size:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The list has fewer places.")
    entry = session.exec(select(TopEntry).where(TopEntry.year == year, TopEntry.place == place)).first()
    if entry is None:
        entry = TopEntry(year=year, place=place, player_name=data.player_name, updated_at=datetime.now(UTC))
    for key in TEXTS + TEXTS_EN:
        setattr(entry, key, getattr(data, key).strip())
    entry.player_name = data.player_name.strip()
    entry.player_id = (data.player_id or "").strip() or None
    entry.stats = json.dumps(
        [[s.value.strip(), s.label.strip(), s.label_en.strip()] for s in data.stats if s.value.strip()],
        ensure_ascii=False,
    )
    entry.updated_at = datetime.now(UTC)
    session.add(entry)
    session.commit()
    return shown(session, year, True)


@router.delete("/{year}/places/{place}", response_model=ListOut)
def delete_entry(year: Year, place: Place, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]):
    the_list(session, year)
    entry = session.exec(select(TopEntry).where(TopEntry.year == year, TopEntry.place == place)).first()
    if entry is not None:
        session.delete(entry)
        session.commit()
    return shown(session, year, True)


def check_together(places: set[int], size: int) -> None:
    """The top five come out only all at once."""
    top = set(range(1, min(TOGETHER, size) + 1))
    if places & top and not top <= places:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The top five come out together: pick all five."
        )


@router.post("/{year}/publish", response_model=ListOut)
def publish(year: Year, data: PublishIn, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]):
    """Puts places out now or at a time, or back to drafts (unpublish). The top five go only all together."""
    row = the_list(session, year)
    found = {e.place: e for e in entries(session, year)}
    places = set(data.places)
    missing = sorted(places - set(found))
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Write these places first: {', '.join(map(str, missing))}.",
        )
    if not data.unpublish:
        check_together(places, row.size)
    moment = None if data.unpublish else (aware(data.at) or datetime.now(UTC))
    for place in places:
        found[place].publish_at = moment
        session.add(found[place])
    session.commit()
    return shown(session, year, True)


@router.post("/{year}/schedule", response_model=ListOut)
def schedule(year: Year, data: ScheduleIn, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]):
    """The reveal schedule: the last place at start, each next one a day later down to the 6th, then the top five
    together a day after that. Every place has to be written first. Places already out keep their date: the schedule
    never takes back what readers have seen."""
    row = the_list(session, year)
    found = {e.place: e for e in entries(session, year)}
    missing = [p for p in range(1, row.size + 1) if p not in found]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Write these places first: {', '.join(map(str, missing))}.",
        )
    start = aware(data.start)
    now = datetime.now(UTC)
    for place, entry in found.items():
        if is_out(entry, now):
            continue
        day = row.size - max(place, TOGETHER)
        entry.publish_at = start + timedelta(days=day)
        session.add(entry)
    session.commit()
    return shown(session, year, True)


@router.post("/{year}/visibility", response_model=ListOut)
def set_visibility(
    year: Year, data: VisibilityIn, session: SessionDep, _: Annotated[User, Depends(get_current_super_admin)]
):
    """Opens the list to readers or hides it again from everyone but a super admin (the places' dates stay)."""
    row = the_list(session, year)
    row.public = data.public
    row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    return shown(session, year, True)
