"""Settings admins change on the site's data page instead of in the code (table sitesetting, value JSON).

Each setting has a default here (what the code used to hold); a row overrides it. The API process reads them again
whenever the database changes (stats.snapshot.data_key calls load), and a change made on the site applies at once,
so nobody needs a deploy to add a series banner, a fast cup or a major's word.

Phrases (fast cups, media, majors' words) match a tournament's title regardless of case as whole words, spaces
optional between their words: "322 cup" matches "322 Cup" and "322cup", "qual" doesn't match "quality".
"""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from sqlmodel import Session, select

from ..models import SiteSetting


@dataclass(frozen=True)
class Spec:
    key: str
    kind: str  # "map" (text -> text), "weights" (class -> number), "list" (phrases), "text"; "hidden" for internal ones
    default: Any
    label: tuple[str, str]  # English, Russian
    hint: tuple[str, str] = ("", "")
    # For a map: what its keys and values are, in words (English, Russian)
    key_label: tuple[str, str] = ("", "")
    value_label: tuple[str, str] = ("", "")


# Elo weight of each tournament class (services/stats/elo.py tournament_kind); "aspig" is every tournament played
# on aspig.gg and "nexus" every one on genshin.nexus, whatever its title.
ELO_WEIGHTS_DEFAULT = {
    "media": 0.0,
    "major": 1.0,
    "series": 0.85,
    "fast": 0.7,
    "other": 0.5,
    "aspig": 0.5,
    "nexus": 0.5,
}

SPECS: list[Spec] = [
    Spec(
        "banners_series",
        "map",
        {
            "abyss fast soup": "/banners/fast-soup.svg",
            "abyss fast beer": "/banners/fast-beer.jpg",
            "new gen all-star": "/banners/new-gen-all-star.jpg",
        },
        ("Series banners", "Баннеры серий"),
        (
            "A tournament whose title starts with the text gets this picture instead of its own.",
            "Турнир, название которого начинается с этого текста, получает эту картинку вместо своей.",
        ),
        ("Title starts with", "Название начинается с"),
        ("Picture address", "Адрес картинки"),
    ),
    Spec(
        "banners_organizer",
        "map",
        {"689310f298475bdb81632e61": "/banners/astro-liber.svg"},
        ("Organizer banners", "Баннеры организаторов"),
        (
            "Every tournament of the organizer gets this picture, unless a series banner fits.",
            "Все турниры организатора получают эту картинку, если не подошёл баннер серии.",
        ),
        ("Organizer", "Организатор"),
        ("Picture address", "Адрес картинки"),
    ),
    Spec(
        "elo_weights",
        "weights",
        ELO_WEIGHTS_DEFAULT,
        ("Elo weights", "Веса Эло"),
        (
            "How much a tournament's matches move ratings, by its class: 1 counts fully, 0 not at all.",
            "Насколько матчи турнира двигают рейтинг, по его классу: 1 — полностью, 0 — не учитываются.",
        ),
    ),
    Spec(
        "elo_series_organizers",
        "list",
        ["Abyss Ascend", "Abyss New Gen"],
        ("Series organizers", "Организаторы серий"),
        (
            "Their tournaments are of the class «series» (organizer names as the site shows them).",
            "Их турниры получают класс «серия» (имена организаторов, как их показывает сайт).",
        ),
    ),
    Spec(
        "elo_fast_words",
        "list",
        ["fast soup", "fast beer", "weekend", "fast cup", "322 cup"],
        ("Fast cups", "Быстрые кубки"),
        ("A title with one of these is of the class «fast».", "Название с одной из фраз — класс «быстрый»."),
    ),
    Spec(
        "elo_media_words",
        "list",
        ["abyss cup media"],
        ("Media tournaments", "Медиа-турниры"),
        ("A title with one of these is of the class «media».", "Название с одной из фраз — класс «медиа»."),
    ),
    Spec(
        "major_system",
        "text",
        "Abyss Cup",
        ("Majors' draft system", "Драфт-система мейджоров"),
        (
            "A site tournament with this draft system and a major's word in its title is a major.",
            "Турнир сайта с этой драфт-системой и словом мейджора в названии — мейджор.",
        ),
    ),
    Spec(
        "major_title_words",
        "list",
        ["qual", "quals", "qualification", "qualifications", "playoff", "playoffs"],
        ("Majors' words", "Слова мейджоров"),
        ("See the draft system above.", "См. драфт-систему выше."),
    ),
    # Set from the tournaments tab, not the settings one
    Spec("tournament_titles", "hidden", {}, ("Titles set by hand", "Названия, заданные вручную")),
    Spec("major_overrides", "hidden", {}, ("Majors set by hand", "Мейджоры, заданные вручную")),
]
BY_KEY = {s.key: s for s in SPECS}
WEIGHT_CLASSES = tuple(ELO_WEIGHTS_DEFAULT)


@dataclass
class Values:
    raw: dict[str, Any] = field(default_factory=dict)
    fingerprint: tuple = ()

    def __getattr__(self, key: str) -> Any:
        if key in BY_KEY:
            spec = BY_KEY[key]
            value = self.raw.get(key, spec.default)
            if spec.kind == "weights" and isinstance(value, dict):
                # A class added since the weights were last saved has its default
                return spec.default | value
            return value
        raise AttributeError(key)


_current: Values | None = None


def load(session: Session) -> Values:
    """The settings as stored now (defaults where there's no row), kept for current()."""
    global _current
    rows = list(session.exec(select(SiteSetting)))
    fingerprint = tuple(sorted((r.key, r.value) for r in rows))
    if _current is not None and _current.fingerprint == fingerprint:
        return _current
    raw = {}
    for r in rows:
        if r.key in BY_KEY:
            try:
                raw[r.key] = json.loads(r.value)
            except ValueError:
                continue
    _current = Values(raw, fingerprint)
    return _current


def current() -> Values:
    """The settings last loaded; loaded now if they never were."""
    if _current is None:
        from ..database import engine

        try:
            with Session(engine) as session:
                return load(session)
        except Exception:  # no such table yet (before the migration): the defaults, asked again next time
            return Values()
    return _current


def use_defaults() -> None:
    """Every setting at its default until the next load (tests start each on a fresh database)."""
    global _current
    _current = Values()


def clean(key: str, value: Any) -> Any:
    """value checked and tidied for the setting key; ValueError says what's wrong."""
    spec = BY_KEY.get(key)
    if spec is None:
        raise ValueError(f"No setting {key!r}.")
    if spec.kind in ("map", "hidden") and key != "major_overrides":
        if not isinstance(value, dict):
            raise ValueError("Expected pairs.")
        out = {}
        for k, v in value.items():
            if isinstance(v, dict) and key == "tournament_titles":
                out[str(k)] = {"title": str(v.get("title", "")).strip(), "original": str(v.get("original", ""))}
                continue
            k, v = str(k).strip(), str(v).strip()
            if not k or not v:
                raise ValueError("Every pair needs both sides filled in.")
            if len(k) > 200 or len(v) > 500:
                raise ValueError("Too long.")
            if key == "banners_series":
                k = k.casefold()
            out[k] = v
        return out
    if key == "major_overrides":
        if not isinstance(value, dict) or not all(isinstance(v, bool) for v in value.values()):
            raise ValueError("Expected tournament ids with yes or no.")
        return {str(k): v for k, v in value.items()}
    if spec.kind == "weights":
        if not isinstance(value, dict):
            raise ValueError("Expected a number for each class.")
        out = {}
        for c in WEIGHT_CLASSES:
            try:
                w = float(value.get(c, spec.default[c]))
            except (TypeError, ValueError):
                raise ValueError(f"The weight of {c} isn't a number.") from None
            if not 0 <= w <= 2:
                raise ValueError("Weights go from 0 to 2.")
            out[c] = w
        return out
    if spec.kind == "list":
        if not isinstance(value, list):
            raise ValueError("Expected a list.")
        items = [" ".join(str(v).split()) for v in value]
        items = list(dict.fromkeys(v for v in items if v))
        if any(len(v) > 100 for v in items):
            raise ValueError("Too long.")
        return items
    if spec.kind == "text":
        text = " ".join(str(value).split())
        if not text or len(text) > 100:
            raise ValueError("Fill it in (up to 100 characters).")
        return text
    raise ValueError(f"No setting {key!r}.")


def save(session: Session, key: str, value: Any, actor: str | None) -> Any:
    """Stores the setting (None puts its default back) and returns what it is now. Commits."""
    row = session.get(SiteSetting, key)
    if value is None:
        if key not in BY_KEY:
            raise ValueError(f"No setting {key!r}.")
        if row:
            session.delete(row)
    else:
        value = clean(key, value)
        row = row or SiteSetting(key=key, value="", updated_at=datetime.now(UTC))
        row.value = json.dumps(value, ensure_ascii=False, sort_keys=True)
        row.updated_by, row.updated_at = actor, datetime.now(UTC)
        session.add(row)
    session.commit()
    return getattr(load(session), key)


@lru_cache(maxsize=32)
def phrases_pattern(phrases: tuple[str, ...]) -> re.Pattern | None:
    parts = [r"\s*".join(re.escape(w) for w in p.split()) for p in phrases if p.split()]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE) if parts else None


def matches_any(phrases: list[str], title: str) -> bool:
    pattern = phrases_pattern(tuple(phrases))
    return bool(pattern and pattern.search(title or ""))


def is_major(tournament_id: str, system: str | None, title: str, marked: bool | None = False) -> bool:
    """A major: set so by hand (major_overrides), else marked on its Challonge-only entry, else a tournament of the
    majors' draft system with a major's word in its title."""
    s = current()
    if (by_hand := s.major_overrides.get(tournament_id)) is not None:
        return by_hand
    return bool(marked) or (system == s.major_system and matches_any(s.major_title_words, title))


def title_for(tournament_id: str, title: str, session: Session | None = None) -> str:
    """The tournament's title as set by hand on the data page, else title tidied (match_checks.tidy_title). With a
    session the settings are read again first (the sync's worker process has no other moment to)."""
    from .match_checks import tidy_title

    by_hand = (load(session) if session is not None else current()).tournament_titles.get(tournament_id)
    return by_hand["title"] if by_hand and by_hand.get("title") else tidy_title(title)
