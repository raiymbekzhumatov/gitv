// Settings that used to live in the code: banners, the Elo weights and which tournaments are fast, media or major.
// Each is edited by its kind (pairs, weights, a list of phrases, a text) and can go back to its default.

import { useEffect, useState } from "react";
import { useLang } from "../i18n";
import { listDataOrganizers, listSettings, resetSetting, saveSetting, type OrganizerRow, type Setting } from "./api";
import { Box, Status, useAction } from "./shared";

const CLASSES: Record<string, [string, string]> = {
  major: ["Major", "Мейджор"], series: ["Series", "Серия"], fast: ["Fast cup", "Быстрый кубок"],
  other: ["Other", "Прочие"], aspig: ["aspig.gg", "aspig.gg"],
  nexus: ["genshin.nexus", "genshin.nexus"], media: ["Media", "Медиа"],
};

type Pair = [string, string];

function SettingEditor({ s, organizers, onSaved }: { s: Setting; organizers: OrganizerRow[]; onSaved: () => void }) {
  const { t, lang, date } = useLang();
  const pick = (pair: [string, string]) => (lang === "ru" ? pair[1] : pair[0]);
  const [pairs, setPairs] = useState<Pair[]>(() => Object.entries((s.value as Record<string, string>) ?? {}));
  const [weights, setWeights] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries((s.value as Record<string, number>) ?? {}).map(([k, v]) => [k, String(v)])));
  const [lines, setLines] = useState(() => (Array.isArray(s.value) ? (s.value as string[]).join("\n") : ""));
  const [text, setText] = useState(() => (typeof s.value === "string" ? s.value : ""));
  const { busy, outcome, run } = useAction();

  const value = () => {
    if (s.kind === "map") return Object.fromEntries(pairs.filter(([k, v]) => k.trim() || v.trim()));
    if (s.kind === "weights") return Object.fromEntries(Object.entries(weights).map(([k, v]) => [k, Number(v.replace(",", "."))]));
    if (s.kind === "list") return lines.split("\n").map((l) => l.trim()).filter(Boolean);
    return text;
  };
  const orgKeys = s.key === "banners_organizer";

  return (
    <Box title={pick(s.label)} hint={pick(s.hint)}>
      <div className="data-body">
        {s.kind === "map" && <>
          {pairs.map(([k, v], i) => (
            <div className="data-pair" key={i}>
              {orgKeys ? (
                <select className="data-select" value={k} aria-label={pick(s.key_label)} onChange={(e) => setPairs(pairs.map((p, j) => (j === i ? [e.target.value, p[1]] : p)))}>
                  <option value="">{pick(s.key_label)}…</option>
                  {!organizers.some((o) => o.id === k) && k && <option value={k}>{k}</option>}
                  {organizers.map((o) => <option key={o.id} value={o.id}>{o.shown}</option>)}
                </select>
              ) : (
                <input className="names-input" value={k} placeholder={pick(s.key_label)} aria-label={pick(s.key_label)} maxLength={200}
                  onChange={(e) => setPairs(pairs.map((p, j) => (j === i ? [e.target.value, p[1]] : p)))} />
              )}
              <input className="names-input" value={v} placeholder={pick(s.value_label)} aria-label={pick(s.value_label)} maxLength={500}
                onChange={(e) => setPairs(pairs.map((p, j) => (j === i ? [p[0], e.target.value] : p)))} />
              <button type="button" className="names-btn" title={t("Remove", "Убрать")} onClick={() => setPairs(pairs.filter((_, j) => j !== i))}>×</button>
            </div>
          ))}
          <div><button type="button" className="names-btn" onClick={() => setPairs([...pairs, ["", ""]])}>+ {t("Add", "Добавить")}</button></div>
        </>}
        {s.kind === "weights" && (
          <div className="data-weights">
            {Object.keys(CLASSES).map((c) => (
              <label key={c}>{pick(CLASSES[c])}
                <input className="names-input" inputMode="decimal" value={weights[c] ?? ""} onChange={(e) => setWeights({ ...weights, [c]: e.target.value })} />
              </label>
            ))}
          </div>
        )}
        {s.kind === "list" && (
          <textarea className="data-textarea" value={lines} onChange={(e) => setLines(e.target.value)} aria-label={pick(s.label)}
            placeholder={t("One per line", "По одной на строку")} />
        )}
        {s.kind === "text" && <input className="names-input" value={text} onChange={(e) => setText(e.target.value)} maxLength={100} aria-label={pick(s.label)} />}
        {s.kind === "list" && <span className="data-hint">{s.key === "elo_series_organizers"
          ? t("One per line, exactly as the site shows them.", "По одному на строку, точно как их показывает сайт.")
          : t("One per line; capitals don't matter, words match whole.", "По одной на строку; регистр не важен, слова совпадают целиком.")}</span>}
        <div className="data-row">
          <button type="button" className="names-btn names-btn--yes" disabled={busy} onClick={() => run(() => saveSetting(s.key, value()), onSaved)}>{t("Save", "Сохранить")}</button>
          {s.changed && <button type="button" className="names-btn" disabled={busy}
            onClick={() => window.confirm(t("Put the default back?", "Вернуть значение по умолчанию?")) && run(() => resetSetting(s.key), onSaved)}>{t("Default", "По умолчанию")}</button>}
          {s.changed && s.updated_by && <span className="data-hint">{t("Changed by", "Изменил")} {s.updated_by}, {date(s.updated_at)}</span>}
        </div>
        <Status outcome={outcome} />
      </div>
    </Box>
  );
}

export function SettingsTab() {
  const { t } = useLang();
  const [settings, setSettings] = useState<Setting[] | null>(null);
  const [organizers, setOrganizers] = useState<OrganizerRow[]>([]);
  const [version, setVersion] = useState(0);
  const load = () => listSettings().then((rows) => { setSettings(rows); setVersion((v) => v + 1); });
  useEffect(() => { load(); listDataOrganizers().then(setOrganizers).catch(() => {}); }, []);
  if (!settings) return <p className="player-box player-message">{t("Loading…", "Загрузка…")}</p>;
  return (
    <div className="data-stack">
      <p className="player-box player-message">{t("These used to be in the site's code. A change applies at once: statistics and Elo are recounted by themselves.",
        "Раньше это было в коде сайта. Изменение действует сразу: статистика и Эло пересчитываются сами.")}</p>
      {settings.map((s) => <SettingEditor key={`${s.key}/${version}`} s={s} organizers={organizers} onSaved={load} />)}
    </div>
  );
}
