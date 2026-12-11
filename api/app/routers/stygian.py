"""Stygian Onslaught phases (from alioth.wiki, services/stygian.py): the Onslaught pages."""

import json
from datetime import date

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, TypeAdapter
from sqlmodel import Session, select

from ..database import SessionDep
from ..models import StygianPhase
from ..services.abyss import ru_texts
from ..services.stats.snapshot import cached_json
from .abyss import ASSETS_URL, ELEMENTS, Mechanic, Resistance, Shield, Text, clean, icon_url, shield, text

router = APIRouter(prefix="/stygian", tags=["stygian"])


class Edge(BaseModel):
    """One advantage or disadvantage: element or reaction icons, then words ("characters", "Ranged Characters")."""

    icons: list[str]
    text: str


class Buff(BaseModel):
    name: str
    desc: Text  # English only


class Boss(BaseModel):
    id: int
    name: str
    variant: str  # the hardest level's name for it, e.g. "Stormfang"
    title: str
    image: str | None  # the API's copy of alioth's boss picture
    icon: str | None  # its monster icon
    level: int | None
    hp5: int | None
    hp6: int | None
    resistances: list[list[Resistance]]  # the first set always, the others in its states (alioth's order)
    shields: list[Shield]
    advantage: list[Edge]
    disadvantage: list[Edge]


class BossDetail(Boss):
    desc: Text
    buffs: list[Buff]
    mechanics: list[Mechanic]


class PhaseSummary(BaseModel):
    id: int
    version: str
    starts_on: date
    ends_on: date
    current: bool  # running now, or the last one when between phases
    running: bool
    upcoming: bool  # the next phase, from alioth's beta data: may still change before it starts
    hp5: int | None
    hp6: int | None
    bosses: list[Boss]


class PhaseDetail(PhaseSummary):
    bosses: list[BossDetail]


def edges(raw: list[dict]) -> list[Edge]:
    return [
        Edge(icons=[f"{ASSETS_URL}/sprites/{s}.png" for s in e.get("sprites") or []], text=clean(e.get("text")))
        for e in raw
    ]


def boss(raw: dict, detail: bool, ru: dict[str, str]) -> Boss:
    base = dict(
        id=raw.get("id") or 0,
        name=clean(raw.get("name")),
        variant=clean(raw.get("variant")),
        title=clean(raw.get("title")),
        image=f"{ASSETS_URL}/stygian/{raw['image']}.png" if raw.get("image") else None,
        icon=icon_url(raw.get("icon")),
        level=raw.get("level"),
        hp5=raw.get("hp5"),
        hp6=raw.get("hp6"),
        resistances=[
            [Resistance(elements=[ELEMENTS.get(e, e) for e in els], value=str(v)) for els, v in group]
            for group in raw.get("res") or []
        ],
        shields=[shield(s) for s in raw.get("shields") or []],
        advantage=edges(raw.get("advantage") or []),
        disadvantage=edges(raw.get("disadvantage") or []),
    )
    if not detail:
        return Boss(**base)
    return BossDetail(
        **base,
        desc=text(raw.get("desc"), {}),
        buffs=[Buff(name=clean(b.get("name")), desc=text(b.get("desc"), {})) for b in raw.get("buffs") or []],
        mechanics=[
            Mechanic(title=text(m.get("Title"), ru), lines=[text(x, ru) for x in m.get("DescList") or []])
            for m in raw.get("mechanics") or []
        ],
    )


def phases(session: Session) -> list[StygianPhase]:
    """Every phase up to the next one (none further ahead), oldest first."""
    ordered = sorted(session.exec(select(StygianPhase)), key=lambda p: p.starts_on)
    today = date.today()
    ahead = [p for p in ordered if p.starts_on > today]
    return [p for p in ordered if p.starts_on <= today] + ahead[:1]


def current_id(ordered: list[StygianPhase]) -> int | None:
    """The phase running today; between two phases, the next one if alioth has it, else the last."""
    today = date.today()
    running = next((p for p in ordered if p.starts_on <= today < p.ends_on), None)
    if running:
        return running.id
    ahead = [p for p in ordered if p.starts_on > today]
    if ahead:
        return ahead[0].id
    return ordered[-1].id if ordered else None


def summary(p: StygianPhase, now: int | None, detail: bool = False) -> dict:
    today = date.today()
    ru = ru_texts() if detail else {}
    return dict(
        id=p.id,
        version=p.version,
        starts_on=p.starts_on,
        ends_on=p.ends_on,
        current=p.id == now,
        running=p.starts_on <= today < p.ends_on,
        upcoming=p.starts_on > today,
        hp5=p.hp5,
        hp6=p.hp6,
        bosses=[boss(b, detail, ru) for b in json.loads(p.bosses)],
    )


PHASE_LIST = TypeAdapter(list[PhaseSummary])


@router.get("", response_model=list[PhaseSummary])
def list_phases(session: SessionDep):
    """Every phase, newest first."""

    def body() -> bytes:
        ordered = phases(session)
        now = current_id(ordered)
        return PHASE_LIST.dump_json([PhaseSummary(**summary(p, now)) for p in reversed(ordered)])

    return cached_json(session, ("stygian", "list"), body)


@router.get("/current", response_model=PhaseDetail)
def read_current(session: SessionDep):
    def body() -> str:
        now = current_id(phases(session))
        if now is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No Stygian Onslaught imported yet.")
        return phase_detail(now, session).model_dump_json()

    return cached_json(session, ("stygian", "current"), body)


@router.get("/{phase_id}", response_model=PhaseDetail)
def read_phase(phase_id: int, session: SessionDep):
    return cached_json(session, ("stygian", phase_id), lambda: phase_detail(phase_id, session).model_dump_json())


def phase_detail(phase_id: int, session: Session) -> PhaseDetail:
    ordered = phases(session)
    p = next((x for x in ordered if x.id == phase_id), None)
    if p is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such Stygian Onslaught phase.")
    return PhaseDetail(**summary(p, current_id(ordered), detail=True))
