import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { getJson } from "../api";
import { authRequest } from "../auth/client";
import { useLang } from "../i18n";
import { medal, TOGETHER, untilText, type Entry } from "./api";
import "./picks.css";

// The predictions game on a year's top players page (api/app/routers/top_picks.py): members pick who takes each place
// that isn't out yet right on the board; a place that is out shows whether they were right. Under the board: who
// everyone picked for the next place.

type Outcome = "exact" | "near" | "miss";
// out_place: where the player came out, if they have
type MyPick = { place: number; player_id: string; player_name: string; outcome: Outcome | null; out_place: number | null };
type Score = { exact: number; near: number; miss: number; points: number; rank: number; members: number };
type Choice = { player_id: string; player_name: string; votes: number; voters: string[]; mine: boolean; out_place: number | null };
type NextPlace = { place: number; votes: number; choices: Choice[] };
export type Picks = { open: number[]; next: NextPlace[]; mine: MyPick[]; score: Score | null; candidates: string[] | null; can_play: boolean }; // candidates: who can be picked, null: anyone

type Candidate = { id: string; name: string; other_names?: string[]; elo?: { rating: number; rank: number | null } | null };

const LISTED = 40; // players in the picker at a time; the search reaches the rest
const VOTERS = 8; // nicknames beside a player before "and N more"

// year: null while there is no game to show; who: the member's nickname, "" for a guest, null until that is known
export function usePicks(year: number | null, outCount: number, who: string | null) {
  const [picks, setPicks] = useState<Picks | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (year == null || who == null) { setPicks(null); return; }
    const ctrl = new AbortController();
    // Without it the page stays as it is, just the list
    getJson<Picks>(`/api/v1/top-players/${year}/picks`, { signal: ctrl.signal }).then(setPicks).catch(() => {});
    return () => ctrl.abort();
  }, [year, outCount, who]);
  // player: null takes the pick back
  const pick = useCallback(async (place: number, player: string | null) => {
    setBusy(true); setError("");
    try {
      const path = `/top-players/${year}/picks/${place}`;
      setPicks(player ? await authRequest<Picks>("PUT", path, { player_id: player }) : await authRequest<Picks>("DELETE", path));
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      return false;
    } finally {
      setBusy(false);
    }
  }, [year]);
  return { picks, error, busy, pick };
}
type Game = ReturnType<typeof usePicks>;

function Mark({ kind }: { kind: Outcome }) {
  return <i className={`picks-mark is-${kind}`} aria-hidden="true">{kind === "exact" ? "✓" : kind === "near" ? "≈" : "✕"}</i>;
}

// Everyone on the site, the strongest by Elo first; asked for once, when the first place is being picked
let candidates: Promise<Candidate[]> | null = null;
function loadCandidates() {
  candidates ??= getJson<Candidate[]>("/api/v1/players")
    .then((rows) => [...rows].sort((a, b) => Number(b.elo?.rank != null) - Number(a.elo?.rank != null) || (b.elo?.rating ?? 0) - (a.elo?.rating ?? 0)))
    .catch((err) => { candidates = null; throw err; });
  return candidates;
}

function Picker({ place, game, picks, byPlace, onClose }: { place: number; game: Game; picks: Picks; byPlace: Map<number, Entry>; onClose: () => void }) {
  const { t } = useLang();
  const [rows, setRows] = useState<Candidate[] | null>(null);
  const [failed, setFailed] = useState("");
  const [query, setQuery] = useState("");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live = true;
    loadCandidates().then((r) => { if (live) setRows(r); }).catch((err) => { if (live) setFailed(err.message); });
    return () => { live = false; };
  }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    // The cell's own button closes it by itself
    const press = (e: PointerEvent) => { if (!box.current?.parentElement?.contains(e.target as Node)) onClose(); };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", press);
    return () => { document.removeEventListener("keydown", key); document.removeEventListener("pointerdown", press); };
  }, [onClose]);
  const q = query.trim().toLowerCase();
  const found = (rows ?? []).filter((p) => picks.candidates == null || picks.candidates.includes(p.id)).filter((p) => !q || [p.name, ...(p.other_names ?? [])].some((n) => n.toLowerCase().includes(q))).slice(0, LISTED);
  const outAt = new Map([...byPlace.values()].map((e) => [e.player_id, e.place]));
  const mineAt = new Map(picks.mine.filter((m) => m.outcome == null).map((m) => [m.player_id, m.place]));
  const choose = async (id: string | null) => { if (await game.pick(place, id)) onClose(); };
  return (
    <div className="picks-pop" ref={box}>
      <input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t(`Who takes place ${place}?`, `Кто займёт ${place}-е место?`)} aria-label={t("Find a player", "Найти игрока")} />
      {(game.error || failed) && <p className="top-error">{game.error || failed}</p>}
      {!rows && !failed && <p className="top-hint">{t("Loading…", "Загрузка…")}</p>}
      {rows && found.length === 0 && <p className="top-hint">{t("Nobody found.", "Никого не нашлось.")}</p>}
      <ul>
        {found.map((p) => {
          const out = outAt.get(p.id), at = mineAt.get(p.id);
          return (
            <li key={p.id}>
              <button type="button" disabled={game.busy || out != null} aria-current={at === place || undefined} onClick={() => choose(p.id)}>
                <span>{p.name}</span>
                <em>{out != null ? t(`already ${out}`, `уже ${out}-й`) : at != null ? t(`yours at ${at}`, `у вас ${at}-й`) : p.elo?.rating ?? ""}</em>
              </button>
            </li>
          );
        })}
      </ul>
      {picks.mine.some((m) => m.place === place) && <button type="button" className="picks-clear" disabled={game.busy} onClick={() => choose(null)}>{t("Take the pick back", "Убрать предикт")}</button>}
    </div>
  );
}

function Head({ picks, signedIn }: { picks: Picks; signedIn: boolean }) {
  const { t } = useLang();
  const { score, open } = picks;
  const closed = picks.mine.filter((m) => m.outcome == null).length;
  return (
    <div className="picks-head">
      {score && (
        <div className="picks-score">
          <div className="picks-score-main"><b>{score.exact}</b><span>{t(`of ${score.exact + score.near + score.miss}`, `из ${score.exact + score.near + score.miss}`)}<br />{t("exactly right", "угадано точно")}</span></div>
          <dl>
            <div><dt><Mark kind="near" />{t("one off", "рядом")}</dt><dd>{score.near}</dd></div>
            <div><dt><Mark kind="miss" />{t("missed", "мимо")}</dt><dd>{score.miss}</dd></div>
            <div><dt>{t("points", "очки")}</dt><dd>{score.points}</dd></div>
            <div><dt>{t("rank", "место среди всех")}</dt><dd>{t(`${score.rank} of ${score.members}`, `${score.rank} из ${score.members}`)}</dd></div>
          </dl>
        </div>
      )}
      {open.length > 0 && picks.can_play && (signedIn
        ? <p><b>{t(`Your picks: ${closed} of ${open.length}.`, `Ваши предикты: ${closed} из ${open.length}.`)}</b> {t("Press a place to pick a player. You can change it until the place comes out. 3 points for the exact place, 1 for one place off.", "Нажмите на место, чтобы выбрать игрока. Менять можно, пока место не открыто. 3 очка за точное место, 1 за соседнее.")}</p>
        : <p><b>{t("Who makes the top?", "Кто попадёт в топ?")}</b> <Link to="/login">{t("Sign in with Discord", "Войдите через Discord")}</Link> {t("and pick a player for each place.", "и поставьте игрока на каждое место.")}</p>)}
    </div>
  );
}

export function PicksBoard({ game, picks, size, byPlace, signedIn, nextAt, now }: {
  game: Game; picks: Picks; size: number; byPlace: Map<number, Entry>; signedIn: boolean; nextAt: string | null; now: number;
}) {
  const { t } = useLang();
  const [editing, setEditing] = useState<number | null>(null);
  const close = useCallback(() => setEditing(null), []);
  const mine = new Map(picks.mine.map((m) => [m.place, m]));
  const next = new Set(picks.next.map((n) => n.place));
  const playing = signedIn && picks.can_play;
  return (
    <>
      <Head picks={picks} signedIn={signedIn} />
      <ol className="top-board picks-board">
        {Array.from({ length: size }, (_, i) => i + 1).map((p) => {
          const entry = byPlace.get(p);
          const pick = mine.get(p);
          const color = `${p <= TOGETHER ? "is-top" : ""}${medal(p)}`;
          if (entry) return (
            <li key={p} className={`${color} is-out${pick?.outcome ? ` picks-${pick.outcome}` : ""}`}>
              <a className="top-board-link" href={`#place-${p}`}>
                <b>{p}</b>{pick?.outcome && <Mark kind={pick.outcome} />}
                <span className="top-board-name">{entry.player_name}</span>
                {pick?.outcome && <small>{pick.outcome === "exact" ? t("you got it", "вы угадали")
                  : <>{t("you:", "вы:")} {pick.player_name}{pick.out_place != null && ` (${t(`place ${pick.out_place}`, `${pick.out_place}-е место`)})`}</>}</small>}
              </a>
            </li>
          );
          // Their player has come out at another place since
          const lost = pick?.out_place != null;
          const cls = `${color} is-hidden${next.has(p) && nextAt ? " is-next" : ""}${pick ? " has-pick" : ""}${editing === p ? " is-editing" : ""}`;
          if (!playing) return <li key={p} className={cls}><b>{p}</b><span aria-label={t("Not out yet", "Ещё не открыто")}>?</span></li>;
          return (
            <li key={p} className={cls}>
              <button type="button" className="picks-cell" aria-expanded={editing === p} onClick={() => setEditing(editing === p ? null : p)}>
                <b>{p}</b>{lost && <Mark kind="miss" />}
                <span>{pick?.player_name ?? t("Pick", "Выбрать")}</span>
                <small>{lost ? t(`already ${pick!.out_place}, change it`, `уже ${pick!.out_place}-й, замените`)
                  : next.has(p) && nextAt ? t(`${untilText(nextAt, now, t)} left`, `ещё ${untilText(nextAt, now, t)}`)
                  : pick ? t("your pick", "ваш предикт") : t("empty", "пока пусто")}</small>
              </button>
              {editing === p && <Picker place={p} game={game} picks={picks} byPlace={byPlace} onClose={close} />}
            </li>
          );
        })}
      </ol>
    </>
  );
}

function Voters({ names }: { names: string[] }) {
  const { t } = useLang();
  const [all, setAll] = useState(false);
  const shown = all ? names : names.slice(0, VOTERS);
  return (
    <div className="picks-voters">
      {shown.join(", ")}
      {shown.length < names.length && <> <button type="button" className="top-link" onClick={() => setAll(true)}>{t(`and ${names.length - shown.length} more`, `и ещё ${names.length - shown.length}`)}</button></>}
    </div>
  );
}

// Who everyone picked for the place coming out next (all five when the top five are next). A player already in the top
// stays in the list, crossed: their pick can't come true any more.
export function PicksNext({ picks }: { picks: Picks }) {
  const { t, count } = useLang();
  const [place, setPlace] = useState<number | null>(null);
  if (picks.next.length === 0) return null;
  const at = picks.next.find((n) => n.place === place) ?? picks.next[0];
  return (
    <section className="picks-next">
      <div className="picks-next-head">
        <h2>{t(`Who was picked for place ${at.place}`, `Кого ставят на ${at.place}-е место`)}</h2>
        <span>{count(at.votes, ["pick", "picks"], ["предикт", "предикта", "предиктов"])}</span>
      </div>
      {picks.next.length > 1 && (
        <div className="picks-places" role="group" aria-label={t("Place", "Место")}>
          {picks.next.map((n) => <button key={n.place} type="button" aria-pressed={n.place === at.place} onClick={() => setPlace(n.place)}>{n.place}</button>)}
        </div>
      )}
      {at.choices.length === 0 ? <p className="top-hint">{t("Nobody has picked yet.", "Пока никто никого не поставил.")}</p> : (
        <ol>
          {at.choices.map((c) => {
            const share = Math.round((c.votes / at.votes) * 100);
            return (
              <li key={c.player_id} className={`${c.mine ? "is-mine" : ""}${c.out_place != null ? " is-lost" : ""}`}>
                <div className="picks-choice">
                  <span className="picks-name">{c.out_place != null && <Mark kind="miss" />}<Link to={`/player/${encodeURIComponent(c.player_id)}`}>{c.player_name}</Link>
                    {c.out_place != null && <small>{t(`already place ${c.out_place}`, `уже на ${c.out_place}-м месте`)}</small>}
                    {c.mine && <small className="is-mine">{t("your pick", "ваш предикт")}</small>}</span>
                  <span className="picks-votes"><b>{c.votes}</b> · {share}%</span>
                </div>
                <div className="picks-bar" aria-hidden="true"><i style={{ width: `${share}%` }} /></div>
                <Voters names={c.voters} />
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
