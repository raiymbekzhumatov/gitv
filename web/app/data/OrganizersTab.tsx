// Organizers: show one under a name of their own (a league or brand) and count two site accounts as one organizer.

import { useEffect, useState, type FormEvent } from "react";
import { useLang } from "../i18n";
import { listDataOrganizers, resetOrganizer, setOrganizer, type OrganizerRow } from "./api";
import { Box, Status, useAction } from "./shared";

function OrganizerEditor({ row, all, onChanged }: { row: OrganizerRow; all: OrganizerRow[]; onChanged: () => void }) {
  const { t } = useLang();
  const [name, setName] = useState(row.name_by_hand ?? "");
  const [into, setInto] = useState(row.into_id ?? "");
  const { busy, outcome, run } = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(() => setOrganizer(row.id, name.trim(), into), onChanged);
  };
  return (
    <form className="data-editor" onSubmit={submit}>
      <span className="names-meta">id {row.id}{row.site_name ? ` · ${t("on the site", "на сайте")}: ${row.site_name}` : ""}</span>
      <div className="data-row">
        <label htmlFor={`org-name-${row.id}`}>{t("Name shown", "Показывать как")}</label>
        <input id={`org-name-${row.id}`} className="names-input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100}
          placeholder={row.site_name ?? t("As on the site", "Как на сайте")} />
      </div>
      <div className="data-row">
        <label htmlFor={`org-into-${row.id}`}>{t("Counts as organizer", "Считать организатором")}</label>
        <select id={`org-into-${row.id}`} className="data-select" value={into} onChange={(e) => setInto(e.target.value)}>
          <option value="">{t("Themselves", "Самим собой")}</option>
          {all.filter((o) => o.id !== row.id).map((o) => <option key={o.id} value={o.id}>{o.shown}{o.site_name && o.site_name !== o.shown ? ` (${o.site_name})` : ""}</option>)}
        </select>
      </div>
      <div className="data-row">
        <button className="names-btn names-btn--yes" disabled={busy}>{t("Save", "Сохранить")}</button>
        {(row.name_by_hand || row.into_id) && <button type="button" className="names-btn" disabled={busy} onClick={() => run(() => resetOrganizer(row.id), onChanged)}>{t("As on the site again", "Вернуть как на сайте")}</button>}
      </div>
      <Status outcome={outcome} />
    </form>
  );
}

export function OrganizersTab() {
  const { t, count } = useLang();
  const [rows, setRows] = useState<OrganizerRow[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const load = () => listDataOrganizers().then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  return (
    <Box title={t("Organizers", "Организаторы")} meta={rows ? rows.length : undefined}
      hint={t("Give an organizer a name of their own (e.g. House of the Hearth), or count a second account as the same organizer: both show and filter as one.",
        "Дайте организатору своё имя (например, House of the Hearth) или считайте второй аккаунт тем же организатором: оба будут показываться и фильтроваться как один.")}>
      <div className="data-list">
        {rows === null && <p className="match-empty">{t("Loading…", "Загрузка…")}</p>}
        {rows?.map((r) => (
          <div key={r.id}>
            <button type="button" className={`data-item${open === r.id ? " is-open" : ""}`} onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
              <span className="data-item-title">{r.shown}</span>
              <span className="data-item-meta">{count(r.tournaments, ["tournament", "tournaments"], ["турнир", "турнира", "турниров"])}{r.site_name && r.site_name !== r.shown ? ` · ${r.site_name}` : ""}</span>
              <span className="data-badges">
                {r.name_by_hand && <span className="data-badge data-badge--accent">{t("name by hand", "имя вручную")}</span>}
                {r.into_id && <span className="data-badge">{t("as", "как")} {r.into_name ?? r.into_id}</span>}
              </span>
            </button>
            {open === r.id && rows && <OrganizerEditor row={r} all={rows} onChanged={load} />}
          </div>
        ))}
      </div>
    </Box>
  );
}
