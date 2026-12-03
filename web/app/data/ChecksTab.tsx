// The Challonge check (where brackets and the site's matches disagree), with a name nobody is found for tied right
// there; and the log of changes made on the data page.

import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { useLang } from "../i18n";
import { challongeIssues, changeLog, tieBracketName, type CheckIssue, type LogRow } from "./api";
import { Box, Status, useAction } from "./shared";

function TieInline({ name, onTied }: { name: string; onTied: () => void }) {
  const { t } = useLang();
  const [player, setPlayer] = useState("");
  const { busy, outcome, run } = useAction();
  const submit = (e: FormEvent) => { e.preventDefault(); run(() => tieBracketName(name, player.trim()), onTied, t("Tied.", "Привязан.")); };
  return (
    <form className="data-row" onSubmit={submit}>
      <input className="names-input" value={player} onChange={(e) => setPlayer(e.target.value)} maxLength={64} placeholder={t("Player: nickname or id", "Игрок: ник или id")} aria-label={t("Player", "Игрок")} />
      <button className="names-btn" disabled={busy || !player.trim()}>{t("Tie", "Привязать")}</button>
      <Status outcome={outcome} />
    </form>
  );
}

export function ChecksTab() {
  const { t } = useLang();
  const [issues, setIssues] = useState<CheckIssue[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const check = () => {
    setLoading(true);
    setError("");
    challongeIssues().then(setIssues).catch((err) => setError(err instanceof Error ? err.message : "")).finally(() => setLoading(false));
  };
  const groups = new Map<string, CheckIssue[]>();
  for (const i of issues ?? []) groups.set(i.tournament, [...(groups.get(i.tournament) ?? []), i]);
  return (
    <Box title={t("Challonge check", "Проверка Challonge")} meta={issues ? issues.length : undefined}
      hint={t("Where a tournament's Challonge bracket and its matches on the site disagree. The site already follows Challonge, so each is something to look at. Names nobody is found for can be tied here.",
        "Где сетка Challonge и матчи на сайте расходятся. Сайт уже следует Challonge, так что это повод посмотреть. Ники, для которых не нашёлся игрок, можно привязать прямо здесь.")}>
      <div className="data-body">
        <div><button type="button" className="names-btn names-btn--yes" disabled={loading} onClick={check}>{loading ? t("Checking…", "Проверяю…") : issues ? t("Check again", "Проверить снова") : t("Check", "Проверить")}</button></div>
        {error && <div className="data-status data-status--error">{error}</div>}
        {issues?.length === 0 && <p className="data-hint">{t("No disagreements.", "Расхождений нет.")}</p>}
      </div>
      {[...groups].map(([title, items]) => (
        <div key={title}>
          <div className="data-group-title"><Link className="names-player" to={`/tournament/${items[0].tournament_id}`} target="_blank" rel="noopener">{title}</Link></div>
          {items.map((i, n) => (
            <div className="data-issue" key={n}>
              <span className="data-issue-kind">{i.label}:</span>
              <span>{i.details}</span>
              {i.match_id && <Link className="names-player" to={`/match/${i.match_id}`} target="_blank" rel="noopener">{t("match", "матч")} ↗</Link>}
              {i.kind === "unmatched" && <TieInline name={i.details} onTied={() => {}} />}
            </div>
          ))}
        </div>
      ))}
    </Box>
  );
}

export function LogTab() {
  const { t, locale } = useLang();
  const [rows, setRows] = useState<LogRow[] | null>(null);
  useEffect(() => { changeLog().then(setRows).catch(() => setRows([])); }, []);
  return (
    <Box title={t("Changes", "Журнал изменений")} meta={rows ? rows.length : undefined}
      hint={t("The latest 100 changes made on this page, by whom.", "Последние 100 изменений на этой странице и кто их сделал.")}>
      {rows?.length === 0 && <p className="match-empty">{t("Nothing yet.", "Пока пусто.")}</p>}
      {rows?.map((r) => (
        <div className="data-log-row" key={r.id}>
          <span className="gitv-date">{new Date(r.created_at.endsWith("Z") ? r.created_at : `${r.created_at}Z`).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" })}</span>
          <span className="data-log-actor">{r.actor}</span>
          <span>{r.summary}</span>
        </div>
      ))}
    </Box>
  );
}
