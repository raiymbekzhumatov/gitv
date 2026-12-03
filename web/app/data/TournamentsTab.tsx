// Tournaments: rename one for good, count it as a major or not, set its winner when the final has no result, link its
// Challonge bracket, group stages into one event, delete it (and bring a deleted one back); add a Challonge-only one.

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useLang } from "../i18n";
import {
  addChallongeTournament, deleteTournament, leaveEvent, listIgnored, listTournaments, removeWinner, renameTournament,
  resetTournamentTitle, restoreTournament, setChallonge, setEvent, setMajor, setTeam, setWinner,
  type IgnoredRow, type TournamentRow,
} from "./api";
import { Box, Status, useAction } from "./shared";

function TournamentEditor({ row, all, onChanged }: { row: TournamentRow; all: TournamentRow[]; onChanged: () => void }) {
  const { t } = useLang();
  const [title, setTitle] = useState(row.title);
  const [winner, setWinnerName] = useState(row.winner_by_hand ?? "");
  const [source, setSource] = useState(row.winner_source ?? "");
  const [url, setUrl] = useState(row.challonge_url ?? "");
  const [event, setEventName] = useState(row.event ?? "");
  const [stage, setStage] = useState(row.stage ?? "");
  const { busy, outcome, run } = useAction();
  const events = useMemo(() => [...new Set(all.map((r) => r.event).filter(Boolean) as string[])].sort(), [all]);

  const submit = (e: FormEvent, action: () => Promise<unknown>) => { e.preventDefault(); run(action, onChanged); };

  // The event's stages in the order they were played: its tournaments already in it, and this one.
  const saveEvent = () => {
    const name = event.trim();
    const members = all.filter((r) => r.event === name && r.id !== row.id).concat([{ ...row, stage: stage.trim() || null }]);
    members.sort((a, b) => (a.first_match ?? "").localeCompare(b.first_match ?? ""));
    return setEvent(name, members.map((m) => ({ tournament: m.id, stage: m.id === row.id ? stage.trim() || null : m.stage })));
  };

  const majorValue = row.major_by_hand === null ? "rule" : row.major_by_hand ? "yes" : "no";

  return (
    <div className="data-editor">
      <div className="data-row">
        <Link to={`/tournament/${row.id}`} target="_blank" rel="noopener" className="names-player">{t("Open the tournament's page", "Открыть страницу турнира")} ↗</Link>
        <span className="names-meta">id {row.id}{row.system ? ` · ${row.system}` : ""}</span>
      </div>

      <form className="data-field" onSubmit={(e) => submit(e, () => renameTournament(row.id, title.trim()))}>
        <span className="data-field-label">{t("Title", "Название")}</span>
        <div className="data-row">
          <input className="names-input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} aria-label={t("Title", "Название")} />
          <button className="names-btn names-btn--yes" disabled={busy || !title.trim() || title.trim() === row.title}>{t("Rename", "Переименовать")}</button>
          {row.original_title && <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => resetTournamentTitle(row.id), onChanged)}>
            {t("Back to", "Вернуть")} «{row.original_title}»</button>}
        </div>
        <span className="data-hint">{t("Stays when the sync reads the tournament again.", "Сохранится, даже когда синхронизация перечитает турнир.")}</span>
      </form>

      <div className="data-row">
        <label htmlFor={`major-${row.id}`}>{t("Major tournament", "Мейджор")}</label>
        <select id={`major-${row.id}`} className="data-select" value={majorValue} disabled={busy}
          onChange={(e) => run(() => setMajor(row.id, e.target.value === "rule" ? null : e.target.value === "yes"), onChanged)}>
          <option value="rule">{t("By the rule", "По правилу")}{row.major_by_hand === null ? ` (${row.major ? t("yes", "да") : t("no", "нет")})` : ""}</option>
          <option value="yes">{t("Yes", "Да")}</option>
          <option value="no">{t("No", "Нет")}</option>
        </select>
        {row.bracket_only && (
          <label className="data-check">
            <input type="checkbox" checked={row.team} disabled={busy} onChange={(e) => run(() => setTeam(row.id, e.target.checked), onChanged)} />
            {t("Team event", "Командный турнир")}
          </label>
        )}
      </div>

      <form className="data-field" onSubmit={(e) => submit(e, () => setWinner(row.id, winner.trim(), source.trim()))}>
        <span className="data-field-label">{t("Winner set by hand (used when the final has no result)", "Победитель вручную (если у финала нет результата)")}</span>
        <div className="data-row">
          <input className="names-input" value={winner} onChange={(e) => setWinnerName(e.target.value)} maxLength={64} placeholder={t("Nickname or id", "Ник или id")} aria-label={t("Winner", "Победитель")} />
          <input className="names-input" value={source} onChange={(e) => setSource(e.target.value)} maxLength={300} placeholder={t("Source (a link), optional", "Источник (ссылка), необязательно")} aria-label={t("Source", "Источник")} />
          <button className="names-btn" disabled={busy || !winner.trim()}>{t("Save", "Сохранить")}</button>
          {row.winner_by_hand && <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => removeWinner(row.id), () => { setWinnerName(""); setSource(""); onChanged(); })}>{t("Remove", "Убрать")}</button>}
        </div>
      </form>

      {!row.bracket_only && (
        <form className="data-field" onSubmit={(e) => submit(e, () => setChallonge(row.id, url.trim()))}>
          <span className="data-field-label">{t("Challonge bracket", "Сетка Challonge")}</span>
          <div className="data-row">
            <input className="names-input" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={300} placeholder="https://challonge.com/…" aria-label={t("Challonge link", "Ссылка на Challonge")} />
            <button className="names-btn" disabled={busy || url.trim() === (row.challonge_url ?? "")}>{url.trim() ? t("Link and read", "Привязать и прочитать") : t("Unlink", "Отвязать")}</button>
          </div>
        </form>
      )}

      <form className="data-field" onSubmit={(e) => submit(e, saveEvent)}>
        <span className="data-field-label">{t("Stage of an event (groups, Swiss, main stage: one row in the list)", "Этап события (группы, швейцарка, плей-офф: одна строка в списке)")}</span>
        <div className="data-row">
          <input className="names-input" list={`events-${row.id}`} value={event} onChange={(e) => setEventName(e.target.value)} maxLength={100} placeholder={t("Event", "Событие")} aria-label={t("Event", "Событие")} />
          <datalist id={`events-${row.id}`}>{events.map((e) => <option key={e} value={e} />)}</datalist>
          <input className="names-input" value={stage} onChange={(e) => setStage(e.target.value)} maxLength={100} placeholder={t("Stage name (else the title)", "Название этапа (иначе название турнира)")} aria-label={t("Stage", "Этап")} />
          <button className="names-btn" disabled={busy || !event.trim()}>{t("Save", "Сохранить")}</button>
          {row.event && <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => leaveEvent(row.id), () => { setEventName(""); setStage(""); onChanged(); })}>{t("Leave the event", "Убрать из события")}</button>}
        </div>
        <span className="data-hint">{t("Stages go in the order they were played.", "Этапы идут в порядке, в котором их играли.")}</span>
      </form>

      <div className="data-row">
        <button type="button" className="names-btn data-danger" disabled={busy}
          onClick={() => window.confirm(t(`Delete «${row.title}» with all its matches? The sync won't bring it back; it can be restored below.`,
            `Удалить «${row.title}» со всеми матчами? Синхронизация его не вернёт; восстановить можно ниже.`)) && run(() => deleteTournament(row.id), onChanged)}>
          {t("Delete the tournament", "Удалить турнир")}
        </button>
      </div>
      <Status outcome={outcome} />
    </div>
  );
}

function AddChallonge({ onAdded }: { onAdded: () => void }) {
  const { t } = useLang();
  const empty = { url: "", title: "", organizer: "", started: "", ended: "", team: false, major: false };
  const [form, setForm] = useState(empty);
  const { busy, outcome, run } = useAction();
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(() => addChallongeTournament({
      url: form.url.trim(), title: form.title.trim(), organizer: form.organizer.trim() || null,
      started: form.started || null, ended: form.ended || null, team: form.team, major: form.major,
    }), () => { setForm(empty); onAdded(); }, t("Added; its bracket was read.", "Добавлен, сетка прочитана."));
  };
  return (
    <Box title={t("Add a tournament played only on Challonge", "Добавить турнир, сыгранный только на Challonge")}
      hint={t("Its bracket is read now and counts for matches, places and Elo. Without a date it's estimated from other brackets.",
        "Сетка читается сразу и учитывается в матчах, местах и Эло. Без даты она оценивается по другим сеткам.")}>
      <form className="data-body" onSubmit={submit}>
        <div className="data-row">
          <input className="names-input" value={form.url} onChange={set("url")} maxLength={300} placeholder="https://challonge.com/…" aria-label={t("Challonge link", "Ссылка на Challonge")} />
          <input className="names-input" value={form.title} onChange={set("title")} maxLength={200} placeholder={t("Title", "Название")} aria-label={t("Title", "Название")} />
          <input className="names-input" value={form.organizer} onChange={set("organizer")} maxLength={100} placeholder={t("Organizer, optional", "Организатор, необязательно")} aria-label={t("Organizer", "Организатор")} />
        </div>
        <div className="data-row">
          <label className="data-check">{t("Started", "Начало")} <input className="names-input" type="date" value={form.started} onChange={set("started")} /></label>
          <label className="data-check">{t("Ended", "Конец")} <input className="names-input" type="date" value={form.ended} onChange={set("ended")} /></label>
          <label className="data-check"><input type="checkbox" checked={form.team} onChange={set("team")} /> {t("Team event", "Командный")}</label>
          <label className="data-check"><input type="checkbox" checked={form.major} onChange={set("major")} /> {t("Major", "Мейджор")}</label>
          <button className="names-btn names-btn--yes" disabled={busy || !form.url.trim() || !form.title.trim()}>{busy ? t("Reading…", "Читаю…") : t("Add", "Добавить")}</button>
        </div>
        <Status outcome={outcome} />
      </form>
    </Box>
  );
}

function Ignored({ version, onChanged }: { version: number; onChanged: () => void }) {
  const { t, date } = useLang();
  const [rows, setRows] = useState<IgnoredRow[]>([]);
  const { busy, outcome, run } = useAction();
  const load = () => listIgnored().then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, [version]);
  return (
    <Box title={t("Deleted and ignored tournaments", "Удалённые и игнорируемые турниры")} meta={rows.length}
      hint={t("The sync never imports these. Bring one back and it's imported again within the hour.", "Синхронизация их не загружает. Верните турнир — он загрузится снова в течение часа.")}>
      <div className="data-list">
        {rows.length === 0 && <p className="match-empty">{t("None.", "Нет.")}</p>}
        {rows.map((r) => (
          <div className="data-item" key={r.id} style={{ cursor: "default" }}>
            <span className="data-item-title">{r.title ?? r.id}</span>
            <span className="data-item-meta">{date(r.created_at)} · {r.id}</span>
            <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => restoreTournament(r.id), async () => { await load(); onChanged(); })}>{t("Bring back", "Вернуть")}</button>
          </div>
        ))}
        <div className="data-body"><Status outcome={outcome} /></div>
      </div>
    </Box>
  );
}

export function TournamentsTab() {
  const { t, date, count } = useLang();
  const [rows, setRows] = useState<TournamentRow[] | null>(null);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const load = () => listTournaments().then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, [version]);
  const changed = () => setVersion((v) => v + 1);
  const f = filter.trim().toLowerCase();
  const shown = (rows ?? []).filter((r) => !f || r.title.toLowerCase().includes(f) || r.id.toLowerCase().includes(f)
    || (r.organizer ?? "").toLowerCase().includes(f) || (r.event ?? "").toLowerCase().includes(f));

  return (
    <div className="data-stack">
      <Box title={t("Tournaments", "Турниры")} meta={rows ? rows.length : undefined}
        hint={t("The latest first. Open one to rename it, mark it major, set its winner, link Challonge, group it into an event or delete it.",
          "Сначала новые. Откройте турнир: переименовать, отметить мейджором, задать победителя, привязать Challonge, объединить в событие, удалить.")}>
        <div className="data-body">
          <input className="names-input" value={filter} onChange={(e) => setFilter(e.target.value)} maxLength={100}
            placeholder={t("Title, id, organizer or event", "Название, id, организатор или событие")} aria-label={t("Filter tournaments", "Фильтр турниров")} />
        </div>
        <div className="data-list">
          {rows === null && <p className="match-empty">{t("Loading…", "Загрузка…")}</p>}
          {shown.slice(0, f ? 200 : 60).map((r) => (
            <div key={r.id}>
              <button type="button" className={`data-item${open === r.id ? " is-open" : ""}`} onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
                <span className="data-item-title">{r.title}</span>
                <span className="data-item-meta">{date(r.last_match)} · {count(r.matches, ["match", "matches"], ["матч", "матча", "матчей"])}{r.organizer ? ` · ${r.organizer}` : ""}</span>
                <span className="data-badges">
                  {r.major && <span className={`data-badge${r.major_by_hand !== null ? " data-badge--accent" : ""}`}>{t("major", "мейджор")}</span>}
                  {r.original_title && <span className="data-badge data-badge--accent">{t("renamed", "переименован")}</span>}
                  {r.event && <span className="data-badge">{r.event}</span>}
                  {r.bracket_only && <span className="data-badge data-badge--warn">{t("bracket only", "только сетка")}</span>}
                  {r.team && <span className="data-badge">{t("team", "командный")}</span>}
                  {r.winner_by_hand && <span className="data-badge data-badge--accent">{t("winner by hand", "победитель вручную")}</span>}
                </span>
              </button>
              {open === r.id && rows && <TournamentEditor row={r} all={rows} onChanged={changed} />}
            </div>
          ))}
          {!f && shown.length > 60 && <p className="match-empty">{t(`${shown.length - 60} older: use the filter.`, `Ещё ${shown.length - 60} старых: воспользуйтесь фильтром.`)}</p>}
        </div>
      </Box>
      <AddChallonge onAdded={changed} />
      <Ignored version={version} onChanged={changed} />
    </div>
  );
}
