// Players: find one by any nickname, then set the name shown, merge two accounts, tie bracket names; add a person who
// never played on the site; see every bracket name tied by hand and the names said not to be someone.

import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useLang } from "../i18n";
import {
  addOffsitePlayer, listBracketNames, listRejections, mergePlayer, playerDetail, removeOffsitePlayer, removeRejection,
  resetPlayerName, searchPlayers, setPlayerName, tieBracketName, unmergePlayer, untieBracketName,
  type BracketName, type PlayerDetail, type PlayerRow, type Rejection,
} from "./api";
import { Box, Status, useAction } from "./shared";

function PlayerEditor({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { t, date } = useLang();
  const [p, setP] = useState<PlayerDetail | null>(null);
  const [name, setName] = useState("");
  const [into, setInto] = useState("");
  const [bracket, setBracket] = useState("");
  const { busy, outcome, run } = useAction();

  const load = () => playerDetail(id).then((d) => { setP(d); setName(d.shown_by_hand ?? d.name); });
  useEffect(() => { load(); }, [id]);
  const after = async () => { await load(); onChanged(); };

  if (!p) return <div className="data-editor">{t("Loading…", "Загрузка…")}</div>;
  const submit = (event: FormEvent, action: () => Promise<unknown>) => { event.preventDefault(); run(action, after); };

  return (
    <div className="data-editor">
      <div className="data-row">
        <Link to={`/player/${p.id}`} target="_blank" rel="noopener" className="names-player">{t("Open the player's page", "Открыть страницу игрока")} ↗</Link>
        <span className="names-meta">id {p.id}</span>
      </div>

      <form className="data-field" onSubmit={(e) => submit(e, () => setPlayerName(p.id, name.trim()))}>
        <span className="data-field-label">{t("Name shown everywhere", "Ник, который показывается везде")}</span>
        <div className="data-row">
          <input className="names-input" value={name} onChange={(e) => setName(e.target.value)} maxLength={64} aria-label={t("Name shown", "Показываемый ник")} />
          <button className="names-btn names-btn--yes" disabled={busy || !name.trim()}>{t("Save", "Сохранить")}</button>
          {p.shown_by_hand && <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => resetPlayerName(p.id), after)}>{t("Back to the nickname from games", "Вернуть ник из игр")}</button>}
        </div>
        {p.nicknames.length > 0 && <span className="data-hint">{t("Played as", "Играл под никами")}: {p.nicknames.join(", ")}</span>}
      </form>

      <div className="data-field">
        <span className="data-field-label">{t("Another account of the same person", "Другой аккаунт того же человека")}</span>
        {p.merged_into ? (
          <div className="data-row">
            <span>{t("Counts as", "Считается как")} <Link className="names-player" to={`/player/${p.merged_into}`} target="_blank" rel="noopener">{p.merged_into_name ?? p.merged_into}</Link></span>
            <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => unmergePlayer(p.id), after)}>{t("Separate", "Разъединить")}</button>
          </div>
        ) : (
          <form className="data-row" onSubmit={(e) => submit(e, () => mergePlayer(p.id, into.trim()))}>
            <input className="names-input" value={into} onChange={(e) => setInto(e.target.value)} maxLength={64}
              placeholder={t("Count this account as: nickname or id", "Считать этот аккаунт как: ник или id")} aria-label={t("Merge into", "Объединить с")} />
            <button className="names-btn" disabled={busy || !into.trim()}>{t("Merge", "Объединить")}</button>
          </form>
        )}
        {p.merged_from.length > 0 && (
          <div className="data-chips">
            <span className="data-hint">{t("Merged into this one:", "Объединены с этим:")}</span>
            {p.merged_from.map((m) => (
              <span className="data-chip" key={m.id}>{m.name}
                <button type="button" title={t("Separate", "Разъединить")} disabled={busy} onClick={() => run(() => unmergePlayer(m.id), after)}>×</button>
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="data-field">
        <span className="data-field-label">{t("Bracket and stream names tied to them", "Ники из сеток и стримов, привязанные к нему")}</span>
        <div className="data-chips">
          {p.bracket_names.length === 0 && <span className="data-hint">{t("None.", "Нет.")}</span>}
          {p.bracket_names.map((b) => (
            <span className="data-chip" key={b.key}>{b.key}
              <button type="button" title={t("Untie", "Отвязать")} disabled={busy} onClick={() => run(() => untieBracketName(b.key), after)}>×</button>
            </span>
          ))}
        </div>
        <form className="data-row" onSubmit={(e) => submit(e, async () => { await tieBracketName(bracket.trim(), p.id); setBracket(""); })}>
          <input className="names-input" value={bracket} onChange={(e) => setBracket(e.target.value)} maxLength={64}
            placeholder={t("A name from Challonge or a stream", "Ник из Challonge или со стрима")} aria-label={t("Bracket name", "Ник из сетки")} />
          <button className="names-btn" disabled={busy || !bracket.trim()}>{t("Tie", "Привязать")}</button>
        </form>
      </div>

      {p.rejections.length > 0 && (
        <div className="data-field">
          <span className="data-field-label">{t("Said not to be them", "Отмечены как «не он»")}</span>
          <div className="data-chips">
            {p.rejections.map((r) => (
              <span className="data-chip" key={r.name}>{r.name} · {date(r.created_at)}
                <button type="button" title={t("Remove", "Убрать")} disabled={busy} onClick={() => run(() => removeRejection(r.name, r.user_id), after)}>×</button>
              </span>
            ))}
          </div>
        </div>
      )}

      {p.offsite && (
        <div className="data-row">
          <button type="button" className="names-btn data-danger" disabled={busy}
            onClick={() => window.confirm(t(`Remove ${p.name}?`, `Удалить ${p.name}?`)) && run(() => removeOffsitePlayer(p.id), onChanged)}>
            {t("Remove this off-site player", "Удалить игрока вне сайта")}
          </button>
        </div>
      )}
      <Status outcome={outcome} />
    </div>
  );
}

function AddOffsite({ onAdded }: { onAdded: () => void }) {
  const { t } = useLang();
  const [name, setName] = useState("");
  const [names, setNames] = useState("");
  const { busy, outcome, run } = useAction();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    run(() => addOffsitePlayer(name.trim(), names.split(",").map((n) => n.trim()).filter(Boolean)), () => { setName(""); setNames(""); onAdded(); },
      t("Added.", "Добавлен."));
  };
  return (
    <Box title={t("Add a player who never played on the site", "Добавить игрока, которого нет на сайте")}
      hint={t("For someone known only from brackets (Challonge, pictures): they get a page, and their bracket names count as them.",
        "Для тех, кто известен только по сеткам (Challonge, картинки): у них появится страница, а их ники из сеток будут считаться ими.")}>
      <form className="data-body" onSubmit={submit}>
        <div className="data-row">
          <input className="names-input" value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder={t("Name", "Ник")} aria-label={t("Name", "Ник")} />
          <input className="names-input" value={names} onChange={(e) => setNames(e.target.value)} maxLength={600}
            placeholder={t("Bracket names, comma-separated", "Ники в сетках через запятую")} aria-label={t("Bracket names", "Ники в сетках")} />
          <button className="names-btn names-btn--yes" disabled={busy || !name.trim()}>{t("Add", "Добавить")}</button>
        </div>
        <Status outcome={outcome} />
      </form>
    </Box>
  );
}

function TiedNames({ version, onChanged }: { version: number; onChanged: () => void }) {
  const { t, date } = useLang();
  const [names, setNames] = useState<BracketName[] | null>(null);
  const [rejections, setRejections] = useState<Rejection[]>([]);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState(false);
  const { busy, outcome, run } = useAction();
  const load = () => Promise.all([listBracketNames().then(setNames), listRejections().then(setRejections)]);
  useEffect(() => { if (open) load(); }, [open, version]);
  const f = filter.trim().toLowerCase();
  const shown = (names ?? []).filter((n) => !f || n.key.includes(f) || n.player.toLowerCase().includes(f));
  const hidden = rejections.filter((r) => !f || r.name.includes(f) || (r.player ?? "").toLowerCase().includes(f));
  return (
    <Box title={t("Every name tied by hand", "Все привязки ников")} meta={names ? names.length : undefined}>
      <div className="data-body">
        {!open ? <div><button type="button" className="names-btn" onClick={() => setOpen(true)}>{t("Show", "Показать")}</button></div> : <>
          <input className="names-input" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t("Filter", "Фильтр")} aria-label={t("Filter", "Фильтр")} />
          <div className="data-chips">
            {shown.slice(0, 300).map((n) => (
              <span className="data-chip" key={n.key}>{n.key} → {n.player}
                <button type="button" title={t("Untie", "Отвязать")} disabled={busy} onClick={() => run(() => untieBracketName(n.key), async () => { await load(); onChanged(); })}>×</button>
              </span>
            ))}
          </div>
          {hidden.length > 0 && <>
            <span className="data-field-label">{t("Names said not to be someone, or hidden", "Ники с пометкой «не он» или скрытые")}</span>
            <div className="data-chips">
              {hidden.slice(0, 300).map((r) => (
                <span className="data-chip" key={`${r.name}/${r.user_id}`}>{r.name} {r.user_id ? `≠ ${r.player ?? r.user_id}` : t("(hidden)", "(скрыт)")} · {date(r.created_at)}
                  <button type="button" title={t("Remove", "Убрать")} disabled={busy} onClick={() => run(() => removeRejection(r.name, r.user_id), load)}>×</button>
                </span>
              ))}
            </div>
          </>}
          <Status outcome={outcome} />
        </>}
      </div>
    </Box>
  );
}

export function PlayersTab() {
  const { t, date, count } = useLang();
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<PlayerRow[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => searchPlayers(q).then(setRows).catch(() => setRows([])), q ? 250 : 0);
    return () => clearTimeout(timer);
  }, [q, version]);
  const changed = () => setVersion((v) => v + 1);

  return (
    <div className="data-stack">
      <Box title={t("Players", "Игроки")} hint={t("Find a player by any nickname, id or bracket name, then open them to change the name shown, merge accounts or tie names.",
        "Найдите игрока по любому нику, id или нику из сетки и откройте его: смените показываемый ник, объедините аккаунты, привяжите ники.")}>
        <div className="data-body">
          <input className="names-input" value={q} onChange={(e) => setQ(e.target.value)} maxLength={64} autoFocus
            placeholder={t("Nickname, id or bracket name", "Ник, id или ник из сетки")} aria-label={t("Search players", "Поиск игроков")} />
        </div>
        <div className="data-list">
          {rows?.length === 0 && <p className="match-empty">{t("Nobody found.", "Никого не нашлось.")}</p>}
          {rows?.map((r) => (
            <div key={r.id}>
              <button type="button" className={`data-item${open === r.id ? " is-open" : ""}`} onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
                <span className="data-item-title">{r.name}</span>
                <span className="data-item-meta">{count(r.matches, ["game", "games"], ["игра", "игры", "игр"])}{r.last_played ? ` · ${date(r.last_played)}` : ""}{r.nicknames.length > 1 ? ` · ${r.nicknames.slice(0, 4).join(", ")}` : ""}</span>
                <span className="data-badges">
                  {r.renamed && <span className="data-badge data-badge--accent">{t("name by hand", "ник вручную")}</span>}
                  {r.merged_into && <span className="data-badge">{t("merged", "объединён")}</span>}
                  {r.offsite && <span className="data-badge data-badge--warn">{t("off the site", "вне сайта")}</span>}
                </span>
              </button>
              {open === r.id && <PlayerEditor id={r.id} onChanged={changed} />}
            </div>
          ))}
        </div>
      </Box>
      <AddOffsite onAdded={changed} />
      <TiedNames version={version} onChanged={changed} />
    </div>
  );
}
