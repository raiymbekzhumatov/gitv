import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { Navbar } from "../components/Navbar";
import { Brand } from "../components/Brand";
import { useAuth } from "../auth/useCurrentUser";
import { useLang, type Lang } from "../i18n";
import {
  deleteEntry, EMPTY_ENTRY, listPlayers, publish, readList, saveEntry, saveList, schedule, setVisibility, TOGETHER, untilText, medal, inLang, TEXT_KEYS, type TextKey,
  type Entry, type EntryText, type ListText, type TopList,
} from "./api";
import { TrophyIcon } from "./TrophyIcon";
import { TopBadge } from "./TopBadge";
import { PicksBoard, PicksNext, usePicks } from "./Picks";
import "./top.css";

// A year's best players (/top/:year), HLTV style: a countdown from the last place to the first, each with what was
// written about them. A super admin writes and reveals it here (the editor under the page's header).

function Frame({ children }: { children: ReactNode }) {
  return (
    <main className="gitv-page">
      <div className="gitv-frame player-frame news-frame">
        <Navbar />
        <div className="gitv-content">
          <Brand />
          <div className="player-content match-content">{children}</div>
        </div>
      </div>
    </main>
  );
}

// Plain text: a blank line starts a new paragraph, a single line break stays one.
function Paragraphs({ text, className }: { text: string; className?: string }) {
  const parts = text.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  return <>{parts.map((p, i) => <p key={i} className={className}>{p}</p>)}</>;
}

function useWhen() {
  const { locale, timeZone } = useLang();
  return (iso: string) => new Date(iso).toLocaleString(locale, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone });
}

// Renders the page again every so often, for the countdown and for places coming out while it's open. The time
// itself is read at each render: a place published a second ago is out at once.
function useTicker(ms = 30_000) {
  const [, setTick] = useState(0);
  useEffect(() => { const id = window.setInterval(() => setTick((n) => n + 1), ms); return () => window.clearInterval(id); }, [ms]);
}

function EntryView({ entry, editable, now, year, onEdit }: { entry: Entry; editable: boolean; now: number; year: number; onEdit?: () => void }) {
  const { t, lang } = useLang();
  const tx = (key: TextKey) => inLang(entry[key], entry[`${key}_en`], lang);
  // A box's title in English: its own, else none when its text is in English (the default English title then), else
  // the Russian beside the Russian text
  const title = (key: "up_title" | "down_title" | "note_title", text: "up_text" | "down_text" | "note") =>
    lang === "en" ? entry[`${key}_en`] || (entry[`${text}_en`] ? "" : entry[key]) : tx(key);
  const when = useWhen();
  const at = entry.publish_at ? new Date(entry.publish_at).getTime() : null;
  const out = at != null && at <= now;
  const fresh = out && now - at! < 24 * 3600 * 1000;
  return (
    <article className={`top-entry${entry.place <= TOGETHER ? " is-top" : ""}${medal(entry.place)}${out ? "" : " is-draft"}`} id={`place-${entry.place}`}>
      <div className="top-entry-head">
        <TopBadge className="top-entry-num" year={year} place={entry.place} label={t(`Place ${entry.place}`, `${entry.place}-е место`)} />
        <div className="top-entry-who">
          <h2 className="top-entry-name">
            {entry.player_id ? <Link to={`/player/${encodeURIComponent(entry.player_id)}`}>{entry.player_name}</Link> : entry.player_name}
            {fresh && <span className="top-new">{t("new", "новое")}</span>}
          </h2>
          {tx("verdict") && <div className="top-entry-verdict">{tx("verdict")}</div>}
          <div className="top-entry-status">
            {out && <span className="top-entry-date">{t("Out", "Открыто")} {when(entry.publish_at!)}</span>}
            {editable && !out && (
              <span className={`top-badge${entry.publish_at ? " is-planned" : ""}`}>
                {entry.publish_at ? `${t("Comes out", "Выйдет")} ${when(entry.publish_at)}` : t("Draft", "Черновик")}
              </span>
            )}
            {editable && onEdit && <button type="button" className="top-link" onClick={onEdit}>{t("Edit", "Изменить")}</button>}
          </div>
        </div>
      </div>
      {entry.stats.length > 0 && (
        <div className="top-stats">
          {entry.stats.map((s, i) => <div key={i}><b>{s.value}</b><span>{inLang(s.label, s.label_en, lang)}</span></div>)}
        </div>
      )}
      <div className="top-entry-body"><Paragraphs text={tx("body")} /></div>
      {(tx("up_text") || tx("down_text")) && (
        <div className="top-why">
          {tx("up_text") && <div><b>{title("up_title", "up_text") || t("Why not higher", "Почему не выше")}</b>{tx("up_text")}</div>}
          {tx("down_text") && <div className="is-down"><b>{title("down_title", "down_text") || t("Why not lower", "Почему не ниже")}</b>{tx("down_text")}</div>}
        </div>
      )}
      {tx("note") && <div className="top-note">{title("note_title", "note") && <b>{title("note_title", "note")} </b>}{tx("note")}</div>}
    </article>
  );
}

// ——— The super admin's editor ———

// Writing in both languages: the form shows one at a time, both are saved together
function LangTabs({ tab, onTab }: { tab: Lang; onTab: (l: Lang) => void }) {
  return (
    <div className="top-tabs" role="tablist">
      {(["ru", "en"] as const).map((l) => (
        <button key={l} type="button" role="tab" aria-selected={tab === l} className={`top-tab${tab === l ? " is-on" : ""}`} onClick={() => onTab(l)}>
          {l === "ru" ? "Русский" : "English"}
        </button>
      ))}
    </div>
  );
}

function ListForm({ list, year, onSaved }: { list: TopList | null; year: number; onSaved: (l: TopList) => void }) {
  const { t } = useLang();
  const [tab, setTab] = useState<Lang>("ru");
  const [form, setForm] = useState<ListText>({
    title: list?.title ?? `Топ-15 игроков ${year} года`, lead: list?.lead ?? "", intro: list?.intro ?? "", outro: list?.outro ?? "", size: list?.size ?? 15,
    title_en: list?.title_en ?? `Top 15 players of ${year}`, lead_en: list?.lead_en ?? "", intro_en: list?.intro_en ?? "", outro_en: list?.outro_en ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const k = (key: "title" | "lead" | "intro" | "outro") => (tab === "en" ? (`${key}_en` as const) : key);
  const field = (key: "title" | "lead" | "intro" | "outro") => ({ value: form[k(key)], onChange: (e: { target: { value: string } }) => setForm({ ...form, [k(key)]: e.target.value }) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    saveList(year, form).then(onSaved).catch((err) => setError(err.message)).finally(() => setBusy(false));
  };
  return (
    <form className="top-form" onSubmit={submit}>
      <LangTabs tab={tab} onTab={setTab} />
      <label>{t("Title", "Заголовок")}<input maxLength={120} required={tab === "ru"} {...field("title")} /></label>
      <label>{t("Line under the title", "Подводка под заголовком")}<textarea rows={2} maxLength={600} {...field("lead")} /></label>
      <label>{t("Introduction (a blank line starts a paragraph)", "Вступление (пустая строка — новый абзац)")}<textarea rows={6} {...field("intro")} /></label>
      <label>{t("Ending, after the 1st place (optional)", "Заключение после 1-го места (необязательно)")}<textarea rows={3} {...field("outro")} /></label>
      {tab === "en" && <small className="top-hint">{t("An empty field shows the Russian on the English site.", "Пустое поле: на английской версии сайта покажется русский текст.")}</small>}
      <label className="top-narrow">{t("Places", "Мест")}<input type="number" min={TOGETHER} max={50} value={form.size} onChange={(e) => setForm({ ...form, size: Number(e.target.value) })} /></label>
      <div className="top-actions"><button className="top-btn" disabled={busy}>{list ? t("Save both languages", "Сохранить оба языка") : t("Create the list", "Создать рейтинг")}</button>{error && <span className="top-error">{error}</span>}</div>
    </form>
  );
}

function EntryForm({ year, place, initial, players, onSaved, onClose }: {
  year: number; place: number; initial: EntryText; players: Map<string, string>; onSaved: (l: TopList) => void; onClose: () => void;
}) {
  const { t } = useLang();
  const [tab, setTab] = useState<Lang>("ru");
  const [form, setForm] = useState<EntryText>({ ...EMPTY_ENTRY, ...initial });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (patch: Partial<EntryText>) => setForm((f) => ({ ...f, ...patch }));
  const k = (key: TextKey) => (tab === "en" ? (`${key}_en` as const) : key);
  const field = (key: TextKey) => ({ value: form[k(key)], onChange: (e: { target: { value: string } }) => set({ [k(key)]: e.target.value } as Partial<EntryText>) });
  const stats = [0, 1, 2, 3].map((i) => form.stats[i] ?? { value: "", label: "", label_en: "" });
  const labelKey = tab === "en" ? "label_en" : "label";
  const setStat = (i: number, key: "value" | "label" | "label_en", v: string) => set({ stats: stats.map((s, n) => (n === i ? { ...s, [key]: v } : s)) });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    // The player's page by the name typed; the one it had when the name is unchanged and the site's players didn't load
    const name = form.player_name.trim();
    const id = players.get(name.toLowerCase()) ?? (name === initial.player_name ? initial.player_id : null);
    saveEntry(year, place, { ...form, player_id: id, stats: stats.filter((s) => s.value.trim()) })
      .then((l) => { onSaved(l); onClose(); }).catch((err) => setError(err.message)).finally(() => setBusy(false));
  };
  const remove = () => {
    if (!window.confirm(t(`Delete place ${place}?`, `Удалить ${place}-е место?`))) return;
    deleteEntry(year, place).then((l) => { onSaved(l); onClose(); }).catch((err) => setError(err.message));
  };
  const linked = players.has(form.player_name.trim().toLowerCase()) || (form.player_name.trim() === initial.player_name && initial.player_id != null);
  const missing = TEXT_KEYS.filter((key) => form[key].trim() && !form[`${key}_en`].trim()).length;
  return (
    <form className="top-form top-entry-form" onSubmit={submit} id="top-entry-form">
      <h3>{t(`Place ${place}`, `${place}-е место`)}</h3>
      <label>{t("Player (the same in both languages)", "Игрок (одинаково на обоих языках)")}
        <input list="top-players" value={form.player_name} required maxLength={60} onChange={(e) => set({ player_name: e.target.value })} />
        <small>{form.player_name.trim() ? (linked ? t("Linked to the player's page", "Ссылка на страницу игрока будет") : t("No such player on the site: shown without a link", "Такого игрока на сайте нет: будет без ссылки")) : ""}</small>
      </label>
      <LangTabs tab={tab} onTab={setTab} />
      {tab === "en" && missing > 0 && <small className="top-hint">{t(`${missing} field(s) have no English yet: the English site shows the Russian there.`, `Без перевода полей: ${missing}. На английской версии сайта там покажется русский текст.`)}</small>}
      <label>{t("Verdict (one line under the name)", "Вердикт (строка под ником)")}<input maxLength={300} {...field("verdict")} /></label>
      <fieldset><legend>{t("Four figures (the number is the same in both languages)", "Четыре цифры (число одно на оба языка)")}</legend>
        <div className="top-stat-inputs">
          {stats.map((s, i) => (
            <div key={i}>
              <input placeholder="10" value={s.value} maxLength={40} aria-label={t(`Figure ${i + 1}`, `Цифра ${i + 1}`)} onChange={(e) => setStat(i, "value", e.target.value)} />
              <input placeholder={tab === "en" ? "titles" : "титулов"} value={s[labelKey] ?? ""} maxLength={80} aria-label={t(`Caption ${i + 1}`, `Подпись ${i + 1}`)} onChange={(e) => setStat(i, labelKey, e.target.value)} />
            </div>
          ))}
        </div>
      </fieldset>
      <label>{t("Text (a blank line starts a paragraph)", "Текст (пустая строка — новый абзац)")}<textarea rows={8} {...field("body")} /></label>
      <div className="top-two">
        <label>{t("Box 1 title", "Заголовок блока 1")}<input placeholder={tab === "en" ? "Why not higher" : "Почему не выше"} maxLength={80} {...field("up_title")} />
          <textarea rows={3} {...field("up_text")} /></label>
        <label>{t("Box 2 title", "Заголовок блока 2")}<input placeholder={tab === "en" ? "Why not lower" : "Почему не ниже"} maxLength={80} {...field("down_title")} />
          <textarea rows={3} {...field("down_text")} /></label>
      </div>
      <label>{t("Aside (optional)", "Врезка (необязательно)")}<input placeholder={tab === "en" ? "A close call." : "Спорный момент."} maxLength={120} {...field("note_title")} />
        <textarea rows={3} {...field("note")} /></label>
      <div className="top-actions">
        <button className="top-btn" disabled={busy}>{t("Save both languages", "Сохранить оба языка")}</button>
        <button type="button" className="top-btn is-quiet" onClick={onClose}>{t("Cancel", "Отмена")}</button>
        {initial.player_name && <button type="button" className="top-link is-danger" onClick={remove}>{t("Delete the place", "Удалить место")}</button>}
        {error && <span className="top-error">{error}</span>}
      </div>
    </form>
  );
}

// "2026-12-20T18:00" in the browser's time zone, for <input type="datetime-local">
function localInput(d: Date) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function PublishPanel({ list, onChange, onEdit }: { list: TopList; onChange: (l: TopList) => void; onEdit: (place: number) => void }) {
  const { t } = useLang();
  const when = useWhen();
  const [error, setError] = useState("");
  const tomorrow = new Date(); tomorrow.setDate(tomorrow.getDate() + 1); tomorrow.setHours(18, 0, 0, 0);
  const [start, setStart] = useState(localInput(tomorrow));
  const [at, setAt] = useState<Record<string, string>>({});
  const byPlace = new Map(list.entries.map((e) => [e.place, e]));
  const run = (p: Promise<TopList>) => { setError(""); p.then(onChange).catch((err) => setError(err.message)); };
  const top = Array.from({ length: Math.min(TOGETHER, list.size) }, (_, i) => i + 1);
  const rows: { key: string; label: string; places: number[] }[] = [
    ...Array.from({ length: list.size - top.length }, (_, i) => list.size - i).map((p) => ({ key: String(p), label: `${p}`, places: [p] })),
    { key: "top", label: t(`Top ${top.length}`, `Топ-${top.length}`), places: top },
  ];
  const status = (places: number[]) => {
    const es = places.map((p) => byPlace.get(p));
    if (es.some((e) => !e)) return { text: t("Not written", "Не написано"), cls: "is-missing" };
    const dates = es.map((e) => e!.publish_at);
    if (dates.every((d) => d == null)) return { text: t("Draft", "Черновик"), cls: "" };
    if (dates.some((d) => d == null)) return { text: t("Partly planned", "Частично запланировано"), cls: "is-planned" };
    const d = dates[0]!;
    return new Date(d) <= new Date() ? { text: `${t("Out", "Опубликовано")} ${when(d)}`, cls: "is-out" } : { text: `${t("Comes out", "Выйдет")} ${when(d)}`, cls: "is-planned" };
  };
  return (
    <div className="top-publish">
      <div className="top-schedule">
        <label>{t("Reveal schedule from", "Расписание: первое место")}
          <input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <button type="button" className="top-btn" onClick={() => {
          if (window.confirm(t("Set every place's date: one place a day from the last, the top five together on the last day?", "Расставить даты всем местам: по одному в день с последнего, топ-5 вместе в последний день?")))
            run(schedule(list.year, new Date(start).toISOString()));
        }}>{t("Plan every day", "Расставить по дням")}</button>
        <small>{t(`Place ${list.size} on that day, then one a day up to the 6th, and the top five together the day after.`, `${list.size}-е место в этот день, затем по одному в день до 6-го, а на следующий день сразу топ-5.`)}</small>
      </div>
      <table className="top-table">
        <thead><tr><th>{t("Place", "Место")}</th><th>{t("Player", "Игрок")}</th><th>{t("Status", "Статус")}</th><th>{t("Publish", "Публикация")}</th></tr></thead>
        <tbody>
          {rows.map((row) => {
            const s = status(row.places);
            const written = row.places.every((p) => byPlace.has(p));
            return (
              <tr key={row.key} className={row.key === "top" ? "is-top" : ""}>
                <td><b>{row.label}</b></td>
                <td>{row.places.map((p) => (
                  <button key={p} type="button" className="top-link" onClick={() => onEdit(p)}>
                    {row.places.length > 1 ? `${p}. ` : ""}{byPlace.get(p)?.player_name ?? t("write", "написать")}
                  </button>
                ))}</td>
                <td><span className={`top-badge ${s.cls}`}>{s.text}</span></td>
                <td>
                  {written && (
                    <div className="top-row-actions">
                      <button type="button" className="top-btn is-small" onClick={() => {
                        if (window.confirm(t("Publish it now?", "Опубликовать сейчас?"))) run(publish(list.year, row.places, null));
                      }}>{t("Now", "Сейчас")}</button>
                      <input type="datetime-local" aria-label={t("When", "Когда")} value={at[row.key] ?? ""} onChange={(e) => setAt({ ...at, [row.key]: e.target.value })} />
                      <button type="button" className="top-btn is-small is-quiet" disabled={!at[row.key]}
                        onClick={() => run(publish(list.year, row.places, new Date(at[row.key]).toISOString()))}>{t("Plan", "Запланировать")}</button>
                      {row.places.some((p) => byPlace.get(p)?.publish_at) && (
                        <button type="button" className="top-link is-danger" onClick={() => run(publish(list.year, row.places, null, true))}>{t("Unpublish", "Снять")}</button>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {error && <p className="top-error">{error}</p>}
    </div>
  );
}

// Fills the list from JSON (e.g. an article written elsewhere): { "list": {title, lead, intro, size}, "entries": [{place, player_name, …}] }
function ImportPanel({ year, onChange, open }: { year: number; onChange: (l: TopList) => void; open: boolean }) {
  const { t } = useLang();
  const [text, setText] = useState("");
  const [state, setState] = useState("");
  const run = async () => {
    try {
      const data = JSON.parse(text) as { list?: ListText; entries?: (Partial<EntryText> & { place: number })[] };
      let last: TopList | null = null;
      if (data.list) last = await saveList(year, data.list);
      for (const e of data.entries ?? []) {
        setState(t(`Place ${e.place}…`, `Место ${e.place}…`));
        last = await saveEntry(year, e.place, { ...EMPTY_ENTRY, ...e, stats: e.stats ?? [] });
      }
      if (last) onChange(last);
      setText("");
      setState(t("Done: everything came in as drafts.", "Готово: всё загружено черновиками."));
    } catch (err) {
      setState(err instanceof Error ? err.message : String(err));
    }
  };
  return (
    <details className="top-import" open={open}>
      <summary>{t("Import from JSON", "Импорт из JSON")}</summary>
      <p className="top-hint">{t("Places come in as drafts and replace the ones with the same number.", "Места загружаются черновиками и заменяют места с теми же номерами.")} {"{ \"list\": {\"title\", \"lead\", \"intro\", \"outro\", \"size\"}, \"entries\": [{\"place\", \"player_name\", \"verdict\", \"stats\": [{\"value\", \"label\"}], \"body\", \"up_title\", \"up_text\", \"down_title\", \"down_text\", \"note_title\", \"note\"}] }"}</p>
      <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} aria-label="JSON" />
      <div className="top-actions"><button type="button" className="top-btn" disabled={!text.trim()} onClick={run}>{t("Import", "Загрузить")}</button><span className="top-hint">{state}</span></div>
    </details>
  );
}

function Editor({ list, year, onChange, editing, setEditing }: {
  list: TopList | null; year: number; onChange: (l: TopList) => void; editing: number | null; setEditing: (p: number | null) => void;
}) {
  const { t } = useLang();
  const [players, setPlayers] = useState<Map<string, string>>(new Map());
  const [names, setNames] = useState<string[]>([]);
  useEffect(() => {
    const ctrl = new AbortController();
    listPlayers(ctrl.signal).then((rows) => {
      const m = new Map<string, string>();
      for (const p of rows) { m.set(p.name.toLowerCase(), p.id); for (const o of p.other_names ?? []) if (!m.has(o.toLowerCase())) m.set(o.toLowerCase(), p.id); }
      setPlayers(m); setNames(rows.map((p) => p.name));
    }).catch(() => {});
    return () => ctrl.abort();
  }, []);
  const current = editing != null ? list?.entries.find((e) => e.place === editing) : undefined;
  return (
    <section className="top-editor" id="editor">
      <h2>{t("Editor", "Редактор")} <small>{t("only you see this", "видите только вы")}</small></h2>
      <datalist id="top-players">{names.map((n) => <option key={n} value={n} />)}</datalist>
      <details open={!list}><summary>{t("The list", "Рейтинг")}</summary>
        {/* Keyed by what is saved, so the form never holds values older than the list (after an import, say) */}
        <ListForm key={JSON.stringify([list?.title, list?.lead, list?.intro, list?.outro, list?.size, list?.title_en, list?.lead_en, list?.intro_en, list?.outro_en])} list={list} year={year} onSaved={onChange} />
      </details>
      {list && (
        <>
          {editing != null && (
            <EntryForm key={editing} year={year} place={editing} players={players} initial={current ?? EMPTY_ENTRY} onSaved={onChange} onClose={() => setEditing(null)} />
          )}
          <PublishPanel list={list} onChange={onChange} onEdit={setEditing} />
        </>
      )}
      {/* Before the list exists too: an import with a "list" part creates it */}
      <ImportPanel year={year} onChange={onChange} open={!list} />
    </section>
  );
}

// What everyone sees: only the places out (the super admin's "as readers see it")
function asReaders(list: TopList, now: number): TopList {
  // A hidden list shows readers nothing at all
  const entries = list.public ? list.entries.filter((e) => e.publish_at != null && new Date(e.publish_at).getTime() <= now) : [];
  const upcoming = list.entries.map((e) => e.publish_at).filter((d): d is string => d != null && new Date(d).getTime() > now).sort();
  return { ...list, entries, next_at: list.public ? upcoming[0] ?? null : null, editable: false };
}

export function TopPage({ initial }: { initial: TopList | null }) {
  const { year = "" } = useParams();
  const { t, lang } = useLang();
  const when = useWhen();
  useTicker();
  const now = Date.now();
  const { user, ready } = useAuth();
  const boss = user?.role === "super_admin";
  // The server's first render is the public list (or nothing), so readers never see "Loading…"
  const [list, setList] = useState<TopList | null>(initial);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(initial != null);
  const [readerView, setReaderView] = useState(false);
  // The place open in the editor: from its row in the editor's table or the "Edit" on its card
  const [editing, setEditingState] = useState<number | null>(null);
  const setEditing = (p: number | null) => {
    setEditingState(p);
    if (p != null) { setEditorOpen(true); setTimeout(() => document.getElementById("top-entry-form")?.scrollIntoView({ behavior: "smooth", block: "start" }), 0); }
  };
  const [editorOpen, setEditorOpen] = useState(true);
  useEffect(() => {
    if (!ready) return;
    if (initial && !boss) { setLoaded(true); return; }
    const ctrl = new AbortController();
    readList(year, ctrl.signal).then((l) => { setList(l); setError(""); }).catch((err) => { if (!ctrl.signal.aborted) { setList(null); setError(err.message); } })
      .finally(() => { if (!ctrl.signal.aborted) setLoaded(true); });
    return () => ctrl.abort();
  }, [year, ready, boss, initial]);
  // Opened at a place (#place-12, from the home card): scroll to it once the list is there, which on a move inside the
  // site is after the browser has looked for the anchor
  const scrolled = useRef("");
  useEffect(() => {
    const hash = window.location.hash.slice(1);
    if (!list || !hash.startsWith("place-") || scrolled.current === hash) return;
    const el = document.getElementById(hash);
    if (el) { scrolled.current = hash; el.scrollIntoView({ block: "start" }); }
  }, [list, loaded]);
  // The next place came out while the page was open: fetch it, at most once a minute (a clock running ahead of the
  // server's would otherwise ask again at every render until the server agrees)
  const lastAsked = useRef(0);
  useEffect(() => {
    if (!list || list.editable || !list.next_at || new Date(list.next_at).getTime() > Date.now()) return;
    if (Date.now() - lastAsked.current < 60_000) return;
    lastAsked.current = Date.now();
    readList(year).then(setList).catch(() => {});
  }, [now, list, year]);

  const view = list && (readerView || !list.editable) ? (list.editable ? asReaders(list, now) : list) : list;
  // The newest place out first (the lowest number): a reader coming back each day finds it on top, and once all are
  // out the page reads from the first place down.
  const shown = useMemo(() => [...(view?.entries ?? [])].sort((a, b) => a.place - b.place), [view]);
  const byPlace = new Map(shown.map((e) => [e.place, e]));
  const isOut = (e: Entry) => e.publish_at != null && new Date(e.publish_at).getTime() <= now;
  const yearNum = Number(year);
  const outCount = shown.filter(isOut).length;
  // The predictions game, on what readers see: asked again once another place is out
  const game = usePicks(view && !view.editable && view.entries.length > 0 ? view.year : null, outCount, ready ? user?.nickname ?? "" : null);
  const nextPlace = view ? Array.from({ length: view.size }, (_, i) => view.size - i).find((p) => !byPlace.get(p) || !isOut(byPlace.get(p)!)) : undefined;

  if (!loaded) return <Frame><p className="top-hint top-pad">{t("Loading…", "Загрузка…")}</p></Frame>;
  return (
    <Frame>
      {list && view ? (
        <>
          <header className="top-hero">
            <div className="top-hero-bar">
              <p className="top-kicker"><TrophyIcon size={15} />{t(`GITV Awards · ${list.year} season`, `GITV Awards · сезон ${list.year}`)}</p>
              {list.editable && (
                <div className="top-hero-tools">
                  <span className={`top-visibility${list.public ? " is-public" : ""}`}>{list.public ? t("Open to everyone", "Открыто всем") : t("Hidden: only you see it", "Скрыто: видите только вы")}</span>
                  <button type="button" className={`top-chip${list.public ? "" : " is-primary"}`} onClick={() => {
                    const open = !list.public;
                    if (!window.confirm(open ? t("Open the Top 15 to everyone: the page, the home card and the menu?", "Открыть «Топ-15» для всех: страницу, карточку на главной и пункт меню?") : t("Hide the Top 15 from everyone but you?", "Скрыть «Топ-15» от всех, кроме вас?"))) return;
                    setVisibility(list.year, open).then(setList).catch((err) => window.alert(err.message));
                  }}>{list.public ? t("Hide", "Скрыть") : t("Publish", "Опубликовать")}</button>
                  <button type="button" className={`top-chip${readerView ? " is-on" : ""}`} aria-pressed={readerView} onClick={() => setReaderView((v) => !v)}>{t("As readers see it", "Как видят все")}</button>
                  {!readerView && <button type="button" className={`top-chip${editorOpen ? " is-on" : ""}`} aria-pressed={editorOpen} onClick={() => setEditorOpen((v) => !v)}>{t("Editor", "Редактор")}</button>}
                </div>
              )}
            </div>
            <h1>{inLang(view.title, view.title_en, lang)}</h1>
            {inLang(view.lead, view.lead_en, lang) && <p className="top-lead">{inLang(view.lead, view.lead_en, lang)}</p>}
            <div className="top-progress">
              <span>{t(`${outCount} of ${view.size} places out`, `Открыто ${outCount} из ${view.size}`)}</span>
              <div className="top-progress-bar" aria-hidden="true"><i style={{ width: `${(outCount / view.size) * 100}%` }} /></div>
            </div>
            {game.picks && !view.editable ? <PicksBoard game={game} picks={game.picks} size={view.size} byPlace={byPlace} signedIn={user != null} nextAt={view.next_at} now={now} /> : <ol className="top-board">
              {Array.from({ length: view.size }, (_, i) => i + 1).map((p) => {
                const e = byPlace.get(p);
                const out = e != null && isOut(e);
                const next = p === nextPlace || (nextPlace != null && nextPlace <= TOGETHER && p <= TOGETHER);
                return (
                  <li key={p} className={`${p <= TOGETHER ? "is-top" : ""}${medal(p)}${out ? " is-out" : " is-hidden"}${next && view.next_at ? " is-next" : ""}`}>
                    {/* A place out (or any, for the super admin) is a link over the whole cell to its write-up */}
                    {e && (out || view.editable)
                      ? <a className="top-board-link" href={`#place-${p}`}><b>{p}</b><span className="top-board-name">{e.player_name}</span></a>
                      : <><b>{p}</b><span aria-label={t("Not out yet", "Ещё не открыто")}>?</span></>}
                  </li>
                );
              })}
            </ol>}
            {view.next_at && (
              <p className="top-next">
                <span className="top-next-dot" aria-hidden="true" />
                {nextPlace != null && nextPlace <= TOGETHER ? t(`The top ${TOGETHER} come out`, `Топ-${TOGETHER} откроется`) : t(`Place ${nextPlace} comes out`, `${nextPlace}-е место откроется`)}
                {" "}<b>{t("in", "через")} {untilText(view.next_at, now, t)}</b>
                <span className="top-next-date"> · {when(view.next_at)}</span>
              </p>
            )}
            {game.picks && !view.editable && <PicksNext picks={game.picks} />}
          </header>
          {list.editable && readerView && !list.public && <p className="top-hidden-note">{t("The section is hidden: readers see no page, no home card and no menu item. Press \"Publish\" to open it.", "Раздел скрыт: читатели не видят ни страницы, ни карточки на главной, ни пункта меню. Нажмите «Опубликовать», чтобы открыть.")}</p>}
          {list.editable && !readerView && editorOpen && <Editor list={list} year={list.year} onChange={setList} editing={editing} setEditing={setEditing} />}
          {inLang(view.intro, view.intro_en, lang) && <div className="top-intro"><Paragraphs text={inLang(view.intro, view.intro_en, lang)} /></div>}
          <div className="top-entries">
            {shown.map((e) => <EntryView key={e.place} entry={e} editable={view.editable} now={now} year={view.year} onEdit={() => setEditing(e.place)} />)}
            {shown.length === 0 && <p className="top-hint top-pad">{t("No place is written yet.", "Ни одно место ещё не написано.")}</p>}
          </div>
          {inLang(view.outro, view.outro_en, lang) && byPlace.get(1) && (isOut(byPlace.get(1)!) || view.editable) && <div className="top-intro top-outro"><Paragraphs text={inLang(view.outro, view.outro_en, lang)} /></div>}
        </>
      ) : boss && Number.isInteger(yearNum) ? (
        <>
          <header className="top-hero"><h1>{t(`Top players of ${year}`, `Топ игроков ${year} года`)}</h1><p className="top-lead">{t("There is no list for this year yet. Create it below.", "Рейтинга за этот год пока нет. Создайте его ниже.")}</p></header>
          <Editor list={null} year={yearNum} onChange={setList} editing={editing} setEditing={setEditing} />
        </>
      ) : (
        <p className="top-hint top-pad">{error || t("Nothing here yet.", "Здесь пока ничего нет.")}</p>
      )}
    </Frame>
  );
}
