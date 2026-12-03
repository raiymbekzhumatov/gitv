// What every tab of the data page shares: running a change with its outcome shown in words, and that outcome's line.

import { useCallback, useState } from "react";
import { useLang } from "../i18n";

export type Outcome = { ok: boolean; text: string } | null;

// run(request, then): sends a change, shows the API's error if it fails, and calls then() once it's done.
export function useAction() {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const run = useCallback(async (request: () => Promise<unknown>, then?: () => unknown, done?: string) => {
    setBusy(true);
    setOutcome(null);
    try {
      await request();
      setOutcome({ ok: true, text: done ?? t("Saved.", "Сохранено.") });
      await then?.();
      return true;
    } catch (err) {
      setOutcome({ ok: false, text: err instanceof Error ? err.message : t("Couldn't save the change. Try again.", "Не удалось сохранить изменение. Попробуйте ещё раз.") });
      return false;
    } finally {
      setBusy(false);
    }
  }, [t]);
  return { busy, outcome, run, setOutcome };
}

export function Status({ outcome }: { outcome: Outcome }) {
  if (!outcome) return null;
  return <div className={`data-status data-status--${outcome.ok ? "ok" : "error"}`} role={outcome.ok ? "status" : "alert"}>{outcome.text}</div>;
}

export function Box({ title, meta, hint, children }: { title: string; meta?: string | number; hint?: string; children: React.ReactNode }) {
  return (
    <section className="player-box">
      <h2 className="player-box-title match-game-title"><span>{title}</span>{meta !== undefined && <span className="match-game-meta">{meta}</span>}</h2>
      {hint && <p className="player-label unresolved-hint">{hint}</p>}
      {children}
    </section>
  );
}
