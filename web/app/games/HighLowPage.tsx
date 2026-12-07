import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Navbar } from "../components/Navbar";
import { Brand } from "../components/Brand";
import { useAuth } from "../auth/useCurrentUser";
import { useLang } from "../i18n";
import {
  fetchLeaderboard, fetchState, sendPick, startGame, STATS,
  type Game, type Leaderboard, type Outcome, type Period, type Player, type Side, type State,
} from "./highLow";
import "./games.css";

function useFormatValue() {
  const { t, locale } = useLang();
  return useCallback((kind: "int" | "percent" | "seconds", v: number | null) => {
    if (v == null) return "—";
    if (kind === "percent") return `${v.toLocaleString(locale, { maximumFractionDigits: 1 })}%`;
    if (kind === "seconds") return `${v.toLocaleString(locale, { maximumFractionDigits: 1 })} ${t("s", "с")}`;
    return v.toLocaleString(locale);
  }, [t, locale]);
}

function Rules({ top, seconds, lives, games }: { top: number; seconds: number; lives: number; games: number }) {
  const { t, count } = useLang();
  return (
    <>
      <ol className="hl-rules">
        <li>{t("Two players, one statistic. Pick the one with the better number.", "Два игрока, один показатель. Выберите того, у кого он лучше.")}</li>
        <li>{t("Then the right player moves to the left and a new one comes in on the right.", "Затем правый игрок переходит налево, а справа появляется новый.")}</li>
        <li>{t(`${seconds} seconds per pick and ${lives} lives: a wrong or missed pick costs one.`, `На выбор ${seconds} секунд, жизней ${lives}: ошибка или пропуск отнимают одну.`)}</li>
      </ol>
      <p className="hl-note">
        {t(`The top ${top} active players by Elo, statistics from every tournament, as on the `, `Топ-${top} активных игроков по Эло, статистика по всем турнирам, как на странице `)}
        <Link to="/players">{t("players page", "игроков")}</Link>.{" "}
        {t(`${count(games, ["game", "games"], ["игра", "игры", "игр"])} a day, Moscow time; the leaderboard keeps your best. Keys ← and → pick too.`,
          `${count(games, ["game", "games"], ["игра", "игры", "игр"])} в день по московскому времени, в таблицу идёт лучшая. Выбирать можно и клавишами ← и →.`)}
      </p>
    </>
  );
}

function LeaderboardBox({ refresh }: { refresh: number }) {
  const { t } = useLang();
  const [period, setPeriod] = useState<Period>("today");
  const [board, setBoard] = useState<Leaderboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setError(null);
    fetchLeaderboard(period).then((b) => { if (live) setBoard(b); }).catch((err) => { if (live) setError(err.message); });
    return () => { live = false; };
  }, [period, refresh]);
  const row = (r: Leaderboard["rows"][number]) => (
    <li key={`${r.place}-${r.nickname}`} className={`hl-leader${r.me ? " is-me" : ""}`}>
      <span className="hl-place">{r.place}</span><span className="hl-nick">{r.nickname}</span><b>{r.score}</b>
    </li>
  );
  return (
    <section className="hl-board-box">
      <div className="hl-board-head">
        <h2>{t("Leaderboard", "Таблица лидеров")}</h2>
        <div className="hl-tabs" role="tablist">
          {(["today", "all"] as Period[]).map((p) => (
            <button key={p} type="button" role="tab" aria-selected={period === p} className={period === p ? "is-active" : ""} onClick={() => setPeriod(p)}>
              {p === "today" ? t("Today", "Сегодня") : t("All time", "За всё время")}
            </button>
          ))}
        </div>
      </div>
      {error ? <p className="hl-error">{error}</p>
        : !board ? <p className="hl-empty">{t("Loading…", "Загрузка…")}</p>
        : !board.rows.length ? <p className="hl-empty">{period === "today" ? t("Nobody has played today yet.", "Сегодня ещё никто не играл.") : t("Nobody has played yet.", "Ещё никто не играл.")}</p>
        : (
          <ol className="hl-leaders">
            {board.rows.map(row)}
            {board.mine && <><li className="hl-gap" aria-hidden="true">…</li>{row(board.mine)}</>}
          </ol>
        )}
    </section>
  );
}

type Reveal = { outcome: Outcome; champion: Player; challenger: Player; picked: Side | null };

export function HighLowPage() {
  const { t } = useLang();
  const format = useFormatValue();
  const { user, ready } = useAuth();
  const [state, setState] = useState<State | null>(null);
  const [game, setGame] = useState<Game | null>(null);
  const [reveal, setReveal] = useState<Reveal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [now, setNow] = useState(0);
  const [refresh, setRefresh] = useState(0);
  // A pick is on its way: no second one for the same round
  const sending = useRef(false);

  const load = useCallback(() => {
    fetchState().then((s) => {
      setState(s);
      setGame(s.game?.status === "playing" ? s.game : null);
      if (s.game?.round) setDeadline(Date.now() + s.game.round.seconds_left * 1000);
    }).catch((err) => setError(err.message));
  }, []);

  useEffect(() => { if (ready && user) load(); }, [ready, user, load]);

  const begin = () => {
    setBusy(true);
    setError(null);
    startGame().then((g) => {
      setGame(g);
      setReveal(null);
      if (g.round) setDeadline(Date.now() + g.round.seconds_left * 1000);
      setState((s) => s && { ...s, games_left: Math.max(0, s.games_left - 1), games_played: s.games_played + 1 });
    }).catch((err) => setError(err.message)).finally(() => setBusy(false));
  };

  const pick = useCallback((side: Side | null) => {
    if (!game?.round || reveal || sending.current) return;
    const round = game.round;
    sending.current = true;
    sendPick(round.no, side).then((outcome) => {
      setReveal({ outcome, champion: round.champion, challenger: round.challenger, picked: side });
      if (outcome.game.round) setDeadline(Date.now() + outcome.game.round.seconds_left * 1000);
    }).catch((err) => { setError(err.message); load(); }).finally(() => { sending.current = false; });
  }, [game, reveal, load]);

  // After the reveal: the next round, or the game's end (then today's count and the leaderboard again)
  useEffect(() => {
    if (!reveal || !state) return;
    const id = window.setTimeout(() => {
      const next = reveal.outcome.game;
      setReveal(null);
      if (next.status === "playing") { setGame(next); return; }
      setGame(null);
      setState((s) => s && { ...s, game: next, best_today: Math.max(s.best_today ?? 0, next.score) });
      setRefresh((n) => n + 1);
    }, state.rules.reveal * 1000);
    return () => window.clearTimeout(id);
  }, [reveal, state]);

  // The clock: when it runs out the server is told, and counts the round as missed
  const picking = Boolean(game?.round && !reveal);
  useEffect(() => {
    if (!picking) return;
    setNow(Date.now());
    const id = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= deadline) pick(null);
    }, 100);
    return () => window.clearInterval(id);
  }, [picking, deadline, pick]);

  useEffect(() => {
    if (!picking) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "ArrowLeft" || event.key === "1") pick("a");
      if (event.key === "ArrowRight" || event.key === "2") pick("b");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [picking, pick]);

  const rules = state?.rules ?? { top: 50, seconds: 10, lives: 3, reveal: 2, games_per_day: 3 };
  const round = reveal ? null : game?.round ?? null;
  const shown = reveal ? { champion: reveal.champion, challenger: reveal.challenger, stat: reveal.outcome.stat } : round;
  const left = Math.min(rules.seconds, Math.max(0, deadline - now) / 1000);
  // Lives and score as they stand: after the pick while it's shown
  const status = reveal ? reveal.outcome.game : game;

  const card = (side: Side, player: Player) => {
    const o = reveal?.outcome;
    const wins = o && (o.best === "tie" || o.best === side);
    const cls = ["hl-card", o ? (wins ? "is-better" : "is-worse") : "", reveal?.picked === side ? "is-chosen" : ""].join(" ");
    const kind = shown ? STATS[shown.stat].kind : "int";
    return (
      <button type="button" className={cls} onClick={() => pick(side)} disabled={!picking} aria-label={t(`Pick ${player.name}`, `Выбрать ${player.name}`)}>
        <span className="hl-key" aria-hidden="true">{side === "a" ? "←" : "→"}</span>
        <span className="hl-name">{player.name}</span>
        <span className="hl-value">{o ? format(kind, o.values[side === "a" ? 0 : 1]) : "?"}</span>
        <span className="hl-stat">{shown ? t(...STATS[shown.stat].label) : ""}</span>
      </button>
    );
  };

  const last = state?.game && state.game.status !== "playing" ? state.game : null;

  return (
    <main className="gitv-page">
      <div className="gitv-frame">
        <Navbar />
        <div className="gitv-content">
          <Brand />
          <div className="hl-content">
            <header className="hl-head">
              <h1 className="hl-title">High Low</h1>
              {status && (
                <div className="hl-status">
                  <span>{t(`Game ${status.attempt} of ${rules.games_per_day}`, `Игра ${status.attempt} из ${rules.games_per_day}`)}</span>
                  <span className="hl-score">{t("Score", "Счёт")}: <b>{status.score}</b></span>
                  <span className="hl-lives" aria-label={t(`${status.lives} lives left`, `Осталось жизней: ${status.lives}`)}>
                    {Array.from({ length: rules.lives }, (_, i) => <i key={i} className={i < status.lives ? "is-on" : ""} />)}
                  </span>
                </div>
              )}
            </header>

            {error && <p className="hl-error">{error}</p>}

            {shown && (game || reveal) ? (
              <section className="hl-board">
                <h2 className="hl-question">{t(...STATS[shown.stat].question)}</h2>
                <div className="hl-timer" aria-hidden="true"><i style={{ width: `${picking ? (left / rules.seconds) * 100 : 0}%` }} /></div>
                <p className="hl-verdict" aria-live="polite">
                  {!reveal ? t(`${Math.ceil(left)} s`, `${Math.ceil(left)} с`)
                    : reveal.outcome.right ? <span className="is-right">{t("Right!", "Верно!")}</span>
                    : reveal.outcome.timed_out ? <span className="is-wrong">{t("Time's up", "Время вышло")}</span>
                    : <span className="is-wrong">{t("Wrong", "Неверно")}</span>}
                </p>
                <div className="hl-cards">
                  {card("a", shown.champion)}
                  <span className="hl-vs">{t("vs", "или")}</span>
                  {card("b", shown.challenger)}
                </div>
              </section>
            ) : (
              <section className="hl-intro">
                {last && (
                  <div className="hl-over">
                    <p className="hl-final">{last.status === "cleared" ? t("You met every player!", "Вы встретили всех игроков!") : t("Game over", "Игра окончена")}</p>
                    <p className="hl-final-score">{t("Score", "Счёт")}: <b>{last.score}</b>
                      {state?.best_today != null && <span className="hl-best"> · {t("best today", "лучший сегодня")}: {state.best_today}</span>}</p>
                  </div>
                )}
                {!last && <Rules top={rules.top} seconds={rules.seconds} lives={rules.lives} games={rules.games_per_day} />}
                <div className="hl-actions">
                  {!ready ? null
                    : !user ? <Link className="hl-button" to="/login">{t("Sign in with Discord to play", "Войдите через Discord, чтобы играть")}</Link>
                    : !state ? <button type="button" className="hl-button" disabled>{t("Loading…", "Загрузка…")}</button>
                    : state.games_left > 0 ? (
                      <button type="button" className="hl-button" disabled={busy} onClick={begin}>
                        {last ? t("Play again", "Сыграть ещё") : t("Play", "Играть")}
                        <span className="hl-left"> · {t(`${state.games_left} of ${rules.games_per_day} left today`, `осталось ${state.games_left} из ${rules.games_per_day} на сегодня`)}</span>
                      </button>
                    ) : <p className="hl-done">{t("That's all of today's games. New ones at midnight Moscow time.", "Игры на сегодня закончились. Новые — в полночь по Москве.")}</p>}
                </div>
                {last && <details className="hl-rules-again"><summary>{t("Rules", "Правила")}</summary><Rules top={rules.top} seconds={rules.seconds} lives={rules.lives} games={rules.games_per_day} /></details>}
              </section>
            )}

            <LeaderboardBox refresh={refresh} />
          </div>
        </div>
      </div>
    </main>
  );
}
