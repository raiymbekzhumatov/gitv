import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { STAFF_ROLES } from "../auth/client";
import { useCurrentUser } from "../auth/useCurrentUser";
import { isNewsWriter } from "../articles/api";
import { useLang, type Lang } from "../i18n";
import { addNewsItem, deleteNewsItem, editNewsItem, listNewsItems, NEWS_MAX, newsText, type NewsItem, type NewsText } from "./api";
import "./news-column.css";

const PAGE = 5;
const LINK = /(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g;
// The lines a registration item ends with (api/app/services/registrations.py): shown as buttons, not text
const ACTION = /^(Заявка|Подробнее|Sign up|Post):\s*(https?:\/\/\S+)$/;

// A link's label in a narrow column: no scheme, at most 24 characters ("forms.gle/Zw5Z8BUTYW7uU…").
function short(url: string) {
  const bare = url.replace(/^https?:\/\/(www\.)?/, "");
  return bare.length > 24 ? `${bare.slice(0, 23)}…` : bare;
}

// The text with its web addresses as links (the text itself is plain: React escapes it).
function withLinks(text: string): ReactNode[] {
  return text.split(LINK).map((part, i) =>
    i % 2 ? <a key={i} href={part} target="_blank" rel="noopener noreferrer nofollow" className="news-inline-link" title={part}>{short(part)}</a> : part);
}

// An item as title, details and actions: its first line is the title, "Заявка: …" / "Подробнее: …" lines (in
// English "Sign up: …" / "Post: …") are buttons, everything else is detail.
function parts(text: string) {
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean);
  const actions: { kind: string; url: string }[] = [];
  const rest: string[] = [];
  for (const line of lines) {
    const m = ACTION.exec(line);
    if (m) actions.push({ kind: m[1] === "Заявка" || m[1] === "Sign up" ? "form" : "post", url: m[2] });
    else rest.push(line);
  }
  return { title: rest[0] ?? "", details: rest.slice(1), actions };
}

function useAgo() {
  const { lang, t, timeZone } = useLang();
  const locale = lang === "ru" ? "ru-RU" : "en-GB";
  return (iso: string) => {
    const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    const rel = new Intl.RelativeTimeFormat(locale, { numeric: "auto", style: "short" });
    if (minutes < 1) return t("just now", "только что");
    if (minutes < 60) return rel.format(-minutes, "minute");
    if (minutes < 24 * 60) return rel.format(-Math.round(minutes / 60), "hour");
    if (minutes < 7 * 24 * 60) return rel.format(-Math.round(minutes / 1440), "day");
    return new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short", timeZone });
  };
}

// The text in both languages: the box shows one at a time, the site's own first, and both are saved together.
function TextBox({ value, onChange, rows, onEscape }: { value: NewsText; onChange: (value: NewsText) => void; rows: number; onEscape: () => void }) {
  const { t, lang } = useLang();
  const [tab, setTab] = useState<Lang>(lang);
  const box = useRef<HTMLTextAreaElement>(null);
  const key = tab === "en" ? "text_en" : "text";
  const other = tab === "en" ? "text" : "text_en";
  useEffect(() => { const b = box.current; if (b) { b.focus(); b.setSelectionRange(b.value.length, b.value.length); } }, [tab]);
  return (
    <>
      <div className="news-column-langs" role="group" aria-label={t("Language of the text", "Язык текста")}>
        {(["ru", "en"] as const).map((l) => (
          <button key={l} type="button" aria-pressed={tab === l} onClick={() => setTab(l)}>{l === "ru" ? "Русский" : "English"}</button>
        ))}
        <small className={value[key].length > NEWS_MAX - 50 ? "is-near" : undefined}>{value[key].length}/{NEWS_MAX}</small>
      </div>
      <textarea ref={box} lang={tab} value={value[key]} onChange={(e) => onChange({ ...value, [key]: e.target.value })} maxLength={NEWS_MAX} rows={rows}
        placeholder={tab === "en" ? "First line is the title…" : "Первая строка — заголовок…"}
        aria-label={tab === "en" ? t("News text in English", "Текст новости на английском") : t("News text in Russian", "Текст новости на русском")}
        onKeyDown={(e) => { if (e.key === "Escape") onEscape(); }} />
      {value[other].trim() && !value[key].trim() && (
        <small className="news-column-hint">{tab === "en" ? t("Empty: the site in English will show the Russian text.", "Пусто: на английском сайте будет русский текст.")
          : t("Empty: the site in Russian will show the English text.", "Пусто: на русском сайте будет английский текст.")}</small>
      )}
    </>
  );
}

const EMPTY: NewsText = { text: "", text_en: "" };
const trimmed = (v: NewsText): NewsText => ({ text: v.text.trim(), text_en: v.text_en.trim() });
const written = (v: NewsText) => Boolean(v.text.trim() || v.text_en.trim());

// Editing an item in place: its texts in a box like the writing form's; Esc or Отмена leaves it as it was.
function EditForm({ item, onSaved, onCancel }: { item: NewsItem; onSaved: (item: NewsItem) => void; onCancel: () => void }) {
  const { t } = useLang();
  const [value, setValue] = useState<NewsText>({ text: item.text, text_en: item.text_en });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!written(value)) return;
    const texts = trimmed(value);
    if (texts.text === item.text && texts.text_en === item.text_en) return onCancel();
    setSaving(true);
    setError("");
    try {
      onSaved(await editNewsItem(item.id, texts));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Couldn't save it.", "Не удалось сохранить."));
      setSaving(false);
    }
  }

  return (
    <form className="news-column-form news-item-edit" onSubmit={save}>
      <TextBox value={value} onChange={setValue} rows={5} onEscape={onCancel} />
      <div className="news-column-actions">
        <button type="button" className="news-column-cancel" onClick={onCancel}>{t("Cancel", "Отмена")}</button>
        <button type="submit" className="suggest-button" disabled={saving || !written(value)}>
          {saving ? t("Saving…", "Сохранение…") : t("Save", "Сохранить")}
        </button>
      </div>
      {error && <p className="suggest-error" role="alert">{error}</p>}
    </form>
  );
}

function Item({ item, canRemove, onRemove, onEdit }: { item: NewsItem; canRemove: boolean; onRemove: () => void; onEdit: () => void }) {
  const { t, lang, timeZone } = useLang();
  const ago = useAgo();
  const { title, details, actions } = parts(newsText(item, lang));
  const full = new Date(item.created_at).toLocaleString(lang === "ru" ? "ru-RU" : "en-GB", { dateStyle: "medium", timeStyle: "short", timeZone });
  return (
    <article className={`news-item${item.source_url ? " is-channel" : ""}`}>
      <header className="news-item-head">
        <span className="news-item-source">
          <span className="news-item-dot" aria-hidden />
          {item.author}
        </span>
        <time dateTime={item.created_at} title={full}>{ago(item.created_at)}</time>
        {canRemove && (
          <button type="button" className="news-item-remove news-item-edit-button" onClick={onEdit} aria-label={t("Edit", "Редактировать")} title={t("Edit", "Редактировать")}>✎</button>
        )}
        {canRemove && (
          <button type="button" className="news-item-remove" onClick={onRemove} aria-label={t("Remove", "Удалить")} title={t("Remove", "Удалить")}>×</button>
        )}
      </header>
      <p className="news-item-title">{withLinks(title)}</p>
      {details.length > 0 && <ul className="news-item-details">{details.map((d, i) => <li key={i}>{withLinks(d)}</li>)}</ul>}
      {actions.length > 0 && (
        <div className="news-item-actions">
          {actions.map((a) => (
            <a key={a.url} href={a.url} target="_blank" rel="noopener noreferrer nofollow" title={a.url}
              className={`news-item-action${a.kind === "form" ? " is-primary" : ""}`}>
              {a.kind === "form" ? t("Sign up", "Подать заявку") : t("Post", "Пост")} <span aria-hidden>↗</span>
            </a>
          ))}
        </div>
      )}
    </article>
  );
}

// The home page's news column: short items, newest first, more on request. Writers, event organizers and admins
// write one in place (the form opens from the header); its author or an admin removes it.
export function NewsColumn({ initial }: { initial: NewsItem[] | null }) {
  const { t } = useLang();
  const user = useCurrentUser();
  const writer = isNewsWriter(user);
  const [items, setItems] = useState<NewsItem[] | null>(initial);
  const [more, setMore] = useState(initial?.length === PAGE);
  const [writing, setWriting] = useState(false);
  const [value, setValue] = useState<NewsText>(EMPTY);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<number | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listNewsItems(PAGE, undefined, controller.signal)
      .then((rows) => { setItems(rows); setMore(rows.length === PAGE); })
      .catch(() => { if (!controller.signal.aborted) setItems((current) => current ?? []); });
    return () => controller.abort();
  }, []);

  async function loadMore() {
    const last = items?.[items.length - 1];
    if (!last) return;
    const rows = await listNewsItems(PAGE, last.id).catch(() => []);
    setItems((current) => [...(current ?? []), ...rows]);
    setMore(rows.length === PAGE);
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!written(value)) return;
    setSaving(true);
    setError("");
    try {
      const item = await addNewsItem(trimmed(value));
      setItems((current) => [item, ...(current ?? [])]);
      setValue(EMPTY);
      setWriting(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Couldn't publish.", "Не удалось опубликовать."));
    } finally {
      setSaving(false);
    }
  }

  async function remove(item: NewsItem) {
    if (!window.confirm(t("Remove this news?", "Удалить эту новость?"))) return;
    try {
      await deleteNewsItem(item.id);
      setItems((current) => (current ?? []).filter((i) => i.id !== item.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Couldn't remove it.", "Не удалось удалить."));
    }
  }

  return (
    <section className="gitv-card news-column">
      <div className="gitv-card-title tinted news-column-title">
        <span>{t("News", "Новости")}</span>
        {writer && !writing && (
          <button type="button" className="news-column-write" onClick={() => setWriting(true)}>+ {t("Write", "Написать")}</button>
        )}
      </div>
      {writing && (
        <form className="news-column-form" onSubmit={publish}>
          <TextBox value={value} onChange={setValue} rows={4} onEscape={() => setWriting(false)} />
          <div className="news-column-actions">
            <button type="button" className="news-column-cancel" onClick={() => { setWriting(false); setError(""); }}>{t("Cancel", "Отмена")}</button>
            <button type="submit" className="suggest-button" disabled={saving || !written(value)}>
              {saving ? t("Publishing…", "Публикую…") : t("Publish", "Опубликовать")}
            </button>
          </div>
          {error && <p className="suggest-error" role="alert">{error}</p>}
        </form>
      )}
      {!items ? <div className="news-column-empty">…</div>
        : !items.length ? <div className="news-column-empty">{t("No news yet.", "Новостей пока нет.")}</div>
        : items.map((item) => editing === item.id ? (
            <EditForm key={item.id} item={item} onCancel={() => setEditing(null)}
              onSaved={(saved) => { setItems((current) => (current ?? []).map((i) => (i.id === saved.id ? saved : i))); setEditing(null); }} />
          ) : (
            <Item key={item.id} item={item} onRemove={() => remove(item)} onEdit={() => setEditing(item.id)}
              canRemove={Boolean(user && (item.author_id === user.id || STAFF_ROLES.includes(user.role)))} />
          ))}
      {more && (
        <button type="button" className="news-column-more" onClick={loadMore}>{t("Show more", "Показать ещё")}</button>
      )}
    </section>
  );
}
