"""genshin.nexus tournaments (a Genshin draft and tournament site built on zzz.nexus's engine), read through the
public reads its own pages make for a visitor who isn't signed in.

A finished draft opens to anyone through its spectator key, which is how the site's bracket lets a visitor watch a
match: GET /api/tournaments/<t>/spectate/<draft> lists the match's games (Bo2 and a decider) with each one's key,
and GET /api/drafts/<game>?DraftKey=<key> answers that game's draft. No sign-in, no cookies.

Reads used: GET /api/tournaments (the list), /api/tournaments/<id>?compact=1&rosters=0&names=0 (what the site's own
tournament page asks for: the bracket without every roster), /api/tournaments/<id>/spectate/<draft id>,
/api/drafts/<id>?DraftKey=<key>, /api/characters and /api/amplifiers (the weapons).

The site is someone else's: requests go one at a time, NexusClient.pause apart, under the User-Agent
"gitv.xyz-sync", and a finished draft is read once (the importer keeps it).
"""

import json
import time
from pathlib import Path

import httpx

SITE = "https://genshin.nexus"
PREFIX = "nexus-"  # site tournament and match ids of genshin.nexus's: "nexus-<their id>"
USER_AGENT = "gitv.xyz-sync (+https://gitv.xyz)"


class NexusClient:
    """GETs on genshin.nexus's API, one at a time, at least pause seconds apart."""

    def __init__(self, transport: httpx.BaseTransport | None = None, pause: float = 0.5):
        self.client = httpx.Client(
            base_url=SITE, timeout=30, headers={"User-Agent": USER_AGENT}, transport=transport, follow_redirects=True
        )
        self.pause = pause
        self._last = 0.0

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "NexusClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def get(self, path: str, **params) -> object:
        wait = self._last + self.pause - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            r = self.client.get(path, params=params or None)
        finally:
            self._last = time.monotonic()
        r.raise_for_status()
        return r.json()

    def tournaments(self) -> list[dict]:
        return self.get("/api/tournaments")

    def tournament(self, tid: str) -> dict:
        return self.get(f"/api/tournaments/{tid}", compact=1, rosters=0, names=0)

    def spectate(self, tid: str, draft_id: str) -> dict:
        return self.get(f"/api/tournaments/{tid}/spectate/{draft_id}")

    def draft(self, draft_id: str, key: str) -> dict:
        return self.get(f"/api/drafts/{draft_id}", DraftKey=key)

    def characters(self) -> list[dict]:
        return self.get("/api/characters")

    def weapons(self) -> list[dict]:
        return self.get("/api/amplifiers")

    def games(self, tid: str, draft_id: str) -> list[dict]:
        """A bracket match's finished games' drafts, in order (its draft id is its first game's)."""
        out = []
        for g in sorted(self.spectate(tid, draft_id).get("games") or [], key=lambda g: g.get("gameNumber") or 0):
            if g.get("status") == "DONE" and g.get("key"):
                out.append(self.draft(g["id"], g["key"]))
        return out


def dump_tournament(client: NexusClient, tid: str, out_dir: Path) -> dict[str, int]:
    """The tournament, each finished match's games' drafts and the character and weapon lists as JSON files under
    out_dir, as the API answers them, so the import can run (again) from them (import_saved)."""
    out_dir.mkdir(parents=True, exist_ok=True)

    def write(name: str, data: object) -> None:
        (out_dir / name).write_text(json.dumps(data, ensure_ascii=False))

    t = client.tournament(tid)
    write("tournament.json", t)
    write("characters.json", client.characters())
    write("weapons.json", client.weapons())
    matches = 0
    for m in t.get("bracket") or []:
        if m.get("status") == "DONE" and m.get("draftId"):
            write(f"games-{m['id']}.json", client.games(tid, m["draftId"]))
            matches += 1
    return {"matches": matches}
