"""Aspig's tournaments (aspig.gg, a French organizer's own tournament site), read through its API at api.aspig.gg.

The API answers only a signed-in Discord account, and it signs in with cookies alone: a short-lived access cookie
and a refresh cookie. When the access one runs out the API answers 401 and the site posts /token/refresh, which
sets new cookies; once the refresh cookie is no good either, the site sends you back to Discord. AspigClient does
the same: it keeps the cookies in a file (settings.aspig_cookie_file, never in git, readable by its owner only),
refreshes on a 401 and writes the new cookies back, so signing in again is needed only when the refresh cookie
itself expires. The cookies are a member's, given once from a signed-in browser (app.cli aspig-login).

Reads used (from the site's own code): GET /tournament/<id>, /tournament/stage/<id>/standings and
/tournament/match/<id>/drafts (each game's draft and timers).
"""

import json
import os
from pathlib import Path

import httpx

from ..config import settings

API = "https://api.aspig.gg/"
PREFIX = "aspig-"  # site tournament ids of Aspig's tournaments: "aspig-<their id>"


class AspigAuthError(RuntimeError):
    """The cookies are missing or no longer refresh: someone has to sign in on aspig.gg and give them again."""


def parse_cookie_header(header: str) -> dict[str, str]:
    """{name: value} from a browser's Cookie header ("a=1; b=2"), with or without the leading "Cookie:"."""
    header = header.strip()
    if header.lower().startswith("cookie:"):
        header = header[len("cookie:") :]
    out = {}
    for part in header.split(";"):
        name, sep, value = part.strip().partition("=")
        if sep and name:
            out[name.strip()] = value.strip()
    return out


def cookie_path() -> Path:
    return Path(settings.aspig_cookie_file)


def save_cookies(cookies: dict[str, str], path: Path | None = None) -> None:
    """Write the cookies, readable by the file's owner only."""
    path = path or cookie_path()
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cookies, f)
    os.replace(tmp, path)


def load_cookies(path: Path | None = None) -> dict[str, str]:
    path = path or cookie_path()
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


class AspigClient:
    """GETs on api.aspig.gg as the member whose cookies are stored, refreshing them when they run out."""

    def __init__(self, path: Path | None = None, transport: httpx.BaseTransport | None = None):
        self.path = path or cookie_path()
        cookies = load_cookies(self.path)
        if not cookies:
            raise AspigAuthError(f"No aspig.gg cookies in {self.path}: run app.cli aspig-login first.")
        self.client = httpx.Client(
            base_url=API, cookies=cookies, timeout=30, follow_redirects=False, transport=transport
        )

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "AspigClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _current_cookies(self) -> dict[str, str]:
        """{name: value} of the jar, a cookie the API set winning over the one given at sign-in under that name."""
        given, set_by_api = {}, {}
        for c in self.client.cookies.jar:
            (set_by_api if c.domain else given)[c.name] = c.value
        return given | set_by_api

    def _keep(self) -> None:
        """Store the cookies and keep one of each name in the jar, so the new ones are the ones sent."""
        cookies = self._current_cookies()
        self.client.cookies.clear()
        for name, value in cookies.items():
            self.client.cookies.set(name, value)
        save_cookies(cookies, self.path)

    def refresh(self) -> None:
        r = self.client.post("token/refresh")
        if r.status_code in (400, 401, 403):
            raise AspigAuthError(
                f"aspig.gg didn't renew the sign-in ({r.status_code}): sign in on aspig.gg and run app.cli aspig-login."
            )
        r.raise_for_status()  # aspig.gg itself failing (5xx) isn't a lapsed sign-in
        self._keep()

    def get(self, path: str) -> object:
        r = self.client.get(path.lstrip("/"))
        if r.status_code == 401:
            self.refresh()
            r = self.client.get(path.lstrip("/"))
            if r.status_code == 401:
                raise AspigAuthError("aspig.gg still answers 401 after renewing the sign-in.")
        r.raise_for_status()
        if r.cookies:
            self._keep()
        return r.json()

    def tournament(self, tid: str | int) -> dict:
        return self.get(f"tournament/{tid}")

    def standings(self, stage_id: str | int) -> object:
        return self.get(f"tournament/stage/{stage_id}/standings")

    def match_drafts(self, match_id: str | int) -> object:
        return self.get(f"tournament/match/{match_id}/drafts")


def ids_under(data: object, key: str) -> list:
    """The ids of the objects listed under key anywhere in data (e.g. every stage's or match's id), in order."""
    out: list = []

    def walk(x: object) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k == key and isinstance(v, list):
                    out.extend(i["id"] for i in v if isinstance(i, dict) and "id" in i)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(data)
    return list(dict.fromkeys(out))


def dump_tournament(client: AspigClient, tid: str | int, out_dir: Path) -> dict[str, int]:
    """Save the tournament, each stage's standings and each match's drafts as JSON files under out_dir, as the API
    returns them, so the importer can be written (and run again) against them."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def write(name: str, data: object) -> None:
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=1))

    t = client.tournament(tid)
    write("tournament.json", t)
    stages = ids_under(t, "stages")
    for sid in stages:
        write(f"standings-{sid}.json", client.standings(sid))
    matches = ids_under(t, "matches")
    for mid in matches:
        write(f"drafts-{mid}.json", client.match_drafts(mid))
    return {"stages": len(stages), "matches": len(matches)}
